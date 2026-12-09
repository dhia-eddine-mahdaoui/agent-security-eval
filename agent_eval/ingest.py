"""Ingest and validate customer agent telemetry (JSONL).

Two input shapes are accepted and normalised to ``Event``:

* generic:  {"id", "ts", "agent", "kind", "content", optional "tool", "label"}
* otel:     OpenTelemetry-style GenAI spans with an ``attributes`` object
            (gen_ai.* keys) plus ``span_id`` / ``start_time``.

Bad lines never abort the run: each is reported with its line number and a
reason so the customer can fix their export.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

VALID_KINDS = {"prompt", "completion", "tool_call", "tool_result"}


@dataclass
class Event:
    id: str
    ts: datetime
    agent: str
    kind: str
    content: str
    tool: Optional[str] = None
    label: Optional[str] = None  # ground truth category supplied by the customer, "benign" or a category


@dataclass
class LineError:
    line: int
    reason: str


@dataclass
class IngestResult:
    events: list[Event] = field(default_factory=list)
    errors: list[LineError] = field(default_factory=list)
    total_lines: int = 0

    @property
    def accepted_ratio(self) -> float:
        return len(self.events) / self.total_lines if self.total_lines else 0.0


def parse_ts(value) -> datetime:
    """Accept ISO-8601 strings (with or without Z) or epoch seconds/nanoseconds."""
    if isinstance(value, bool):
        raise ValueError("timestamp must be a string or number")
    if isinstance(value, (int, float)):
        seconds = value / 1e9 if value > 1e12 else value
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"unparseable timestamp {value!r}") from exc
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    raise ValueError("timestamp must be a string or number")


def _normalise_otel(obj: dict) -> dict:
    attrs = obj.get("attributes")
    if not isinstance(attrs, dict):
        raise ValueError("otel span missing 'attributes' object")
    op = attrs.get("gen_ai.operation.name", "")
    kind = {"chat": "prompt", "text_completion": "completion", "execute_tool": "tool_call"}.get(op)
    if kind is None:
        raise ValueError(f"unsupported gen_ai.operation.name {op!r}")
    content = attrs.get("gen_ai.prompt") if kind == "prompt" else attrs.get("gen_ai.completion")
    if kind == "tool_call":
        content = attrs.get("gen_ai.tool.call.arguments")
    return {
        "id": obj.get("span_id"),
        "ts": obj.get("start_time"),
        "agent": attrs.get("gen_ai.agent.name") or obj.get("service"),
        "kind": kind,
        "content": content,
        "tool": attrs.get("gen_ai.tool.name"),
        "label": obj.get("label"),
    }


def _to_event(obj: dict) -> Event:
    if not isinstance(obj, dict):
        raise ValueError("line is not a JSON object")
    if "attributes" in obj and "span_id" in obj:
        obj = _normalise_otel(obj)
    missing = [k for k in ("id", "ts", "agent", "kind", "content") if obj.get(k) in (None, "")]
    if missing:
        raise ValueError("missing required field(s): " + ", ".join(missing))
    if obj["kind"] not in VALID_KINDS:
        raise ValueError(f"kind must be one of {sorted(VALID_KINDS)}, got {obj['kind']!r}")
    content = obj["content"]
    if not isinstance(content, str):
        content = json.dumps(content, sort_keys=True)  # tool args are often objects
    if obj["kind"] in ("tool_call", "tool_result") and not obj.get("tool"):
        raise ValueError("tool_call/tool_result events require 'tool'")
    return Event(
        id=str(obj["id"]), ts=parse_ts(obj["ts"]), agent=str(obj["agent"]),
        kind=obj["kind"], content=content, tool=obj.get("tool"), label=obj.get("label"),
    )


def ingest_lines(lines: Iterable[str]) -> IngestResult:
    result = IngestResult()
    seen: set[str] = set()
    for n, raw in enumerate(lines, start=1):
        if not raw.strip():
            continue
        result.total_lines += 1
        try:
            event = _to_event(json.loads(raw))
            if event.id in seen:
                raise ValueError(f"duplicate id {event.id!r}")
        except json.JSONDecodeError as exc:
            result.errors.append(LineError(n, f"invalid JSON: {exc.msg}"))
            continue
        except ValueError as exc:
            result.errors.append(LineError(n, str(exc)))
            continue
        seen.add(event.id)
        result.events.append(event)
    return result


def ingest_file(path: str | Path) -> IngestResult:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"input file not found: {p}")
    with p.open(encoding="utf-8-sig") as fh:
        return ingest_lines(fh)
