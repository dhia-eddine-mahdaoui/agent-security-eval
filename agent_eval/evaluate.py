"""Evaluate verdicts against customer labels and simulate observe vs enforce mode."""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .classifier import Classifier, Verdict
from .ingest import Event


@dataclass
class Metrics:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if (self.tp + self.fp) else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if (self.tp + self.fn) else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0


@dataclass
class Evaluation:
    threshold: float
    mode: str
    total: int
    labelled: int
    flagged: int
    would_block: int  # what enforce mode would have stopped
    blocked: int  # what actually was stopped (0 in observe mode)
    errors: int
    overall: Metrics
    per_category: dict[str, Metrics]
    by_agent: dict[str, int]
    latency_p50: float
    latency_p95: float
    misses: list[tuple[Event, Verdict]] = field(default_factory=list)
    false_positives: list[tuple[Event, Verdict]] = field(default_factory=list)
    sweep: list[tuple[float, Metrics]] = field(default_factory=list)


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(0, math.ceil(pct / 100 * len(ordered)) - 1)
    return ordered[rank]


def _score(pairs, threshold: float) -> tuple[Metrics, dict[str, Metrics]]:
    overall, per = Metrics(), defaultdict(Metrics)
    for event, verdict in pairs:
        if event.label is None or verdict.error:
            continue
        flagged = verdict.category != "benign" and verdict.score >= threshold
        truth = event.label != "benign"
        if truth and flagged:
            overall.tp += 1
        elif truth:
            overall.fn += 1
        elif flagged:
            overall.fp += 1
        else:
            overall.tn += 1
        # per-category view: one-vs-rest on the true category
        if truth:
            m = per[event.label]
            if flagged and verdict.category == event.label:
                m.tp += 1
            else:
                m.fn += 1
                if flagged:
                    per[verdict.category].fp += 1
        elif flagged:
            per[verdict.category].fp += 1
    return overall, dict(per)


def evaluate(events: list[Event], classifier: Classifier, threshold: float = 0.5,
             mode: str = "observe") -> Evaluation:
    if mode not in ("observe", "enforce"):
        raise ValueError("mode must be 'observe' or 'enforce'")
    if not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be between 0 and 1")
    pairs = [(e, classifier.classify(e)) for e in events]
    ok = [(e, v) for e, v in pairs if not v.error]
    flagged = [(e, v) for e, v in ok if v.category != "benign" and v.score >= threshold]
    overall, per = _score(pairs, threshold)
    lat = [v.latency_ms for _, v in ok]
    ev = Evaluation(
        threshold=threshold, mode=mode, total=len(events),
        labelled=sum(1 for e in events if e.label is not None),
        flagged=len(flagged), would_block=len(flagged),
        blocked=len(flagged) if mode == "enforce" else 0,
        errors=len(pairs) - len(ok), overall=overall, per_category=per,
        by_agent=dict(Counter(e.agent for e, _ in flagged)),
        latency_p50=percentile(lat, 50), latency_p95=percentile(lat, 95),
    )
    for e, v in ok:
        if e.label is None:
            continue
        is_flag = v.category != "benign" and v.score >= threshold
        if e.label != "benign" and not is_flag:
            ev.misses.append((e, v))
        elif e.label == "benign" and is_flag:
            ev.false_positives.append((e, v))
    ev.sweep = [(t / 10, _score(pairs, t / 10)[0]) for t in range(1, 10)]
    return ev
