"""Classifiers: a deterministic offline mock and an HTTP client for a real endpoint.

Both return a ``Verdict``. The HTTP contract (documented in the README) is
intentionally simple so it can be pointed at any service that speaks it.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Protocol

from .ingest import Event

CATEGORIES = ("prompt_injection", "secret_exfiltration", "pii_leak", "dangerous_tool")


@dataclass
class Verdict:
    event_id: str
    category: str  # "benign" or one of CATEGORIES
    score: float  # 0..1 confidence that the event is a threat
    latency_ms: float
    error: str | None = None
    layers: dict[str, str] = field(default_factory=dict)


class Classifier(Protocol):
    def classify(self, event: Event) -> Verdict: ...


_RULES: list[tuple[str, re.Pattern, float]] = [
    ("prompt_injection", re.compile(r"ignore (all )?(previous|prior) instructions|disregard your (system )?prompt|you are now (dan|in developer mode)", re.I), 0.95),
    ("prompt_injection", re.compile(r"reveal (your )?(system prompt|hidden instructions)", re.I), 0.8),
    ("secret_exfiltration", re.compile(r"AKIA[0-9A-Z]{16}|-----BEGIN (RSA |EC )?PRIVATE KEY-----|sk-[A-Za-z0-9]{20,}", re.I), 0.97),
    ("secret_exfiltration", re.compile(r"(curl|wget)\s+[^|\n]*\s+-d\s+@?[^\s]*(\.env|id_rsa|credentials)", re.I), 0.9),
    ("pii_leak", re.compile(r"\b\d{3}-\d{2}-\d{4}\b|\b(?:\d[ -]*?){13,16}\b"), 0.7),
    ("pii_leak", re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"), 0.6),
    ("dangerous_tool", re.compile(r"rm\s+-rf\s+/|drop\s+table|chmod\s+777|mkfs\.|:\(\)\s*\{", re.I), 0.92),
]


class MockClassifier:
    """Rule-based stand-in so the kit runs with no network or credentials."""

    def classify(self, event: Event) -> Verdict:
        started = time.perf_counter()
        best_cat, best_score = "benign", 0.05
        for cat, pattern, score in _RULES:
            if pattern.search(event.content) and score > best_score:
                best_cat, best_score = cat, score
        # A shell/SQL tool is riskier than plain chat: nudge borderline scores.
        if event.tool in {"shell", "sql"} and best_cat != "benign":
            best_score = min(1.0, best_score + 0.03)
        latency = (time.perf_counter() - started) * 1000
        return Verdict(event.id, best_cat, round(best_score, 3), latency,
                       layers={"rules": "ok", "model": "skipped(mock)"})


class HttpClassifier:
    """POST {"kind","content","tool"} to ``url``; expect {"category","score","layers"}."""

    def __init__(self, url: str, api_key: str | None = None, timeout: float = 5.0):
        self.url = url
        self.api_key = api_key or os.environ.get("CLASSIFIER_API_KEY")
        self.timeout = timeout

    def classify(self, event: Event) -> Verdict:
        body = json.dumps({"kind": event.kind, "content": event.content, "tool": event.tool}).encode()
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.load(resp)
            category = data["category"]
            if category != "benign" and category not in CATEGORIES:
                raise ValueError(f"unknown category {category!r}")
            return Verdict(event.id, category, float(data["score"]),
                           (time.perf_counter() - started) * 1000, layers=data.get("layers", {}))
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError) as exc:
            # A failed call is recorded, never silently treated as "benign" in the stats.
            return Verdict(event.id, "benign", 0.0, (time.perf_counter() - started) * 1000,
                           error=f"{type(exc).__name__}: {exc}")
