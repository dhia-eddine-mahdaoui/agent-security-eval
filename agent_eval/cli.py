"""Command line interface: validate | run | sample."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .classifier import HttpClassifier, MockClassifier
from .evaluate import evaluate
from .ingest import ingest_file
from .report import to_html, to_markdown
from .sample import write_sample


def _load(path: str):
    try:
        return ingest_file(path)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)


def cmd_validate(args) -> int:
    res = _load(args.input)
    print(f"{len(res.events)} valid / {res.total_lines} lines")
    for e in res.errors:
        print(f"  line {e.line}: {e.reason}")
    return 1 if res.errors else 0


def cmd_run(args) -> int:
    res = _load(args.input)
    if not res.events:
        print("error: no valid events to evaluate", file=sys.stderr)
        return 2
    clf = HttpClassifier(args.endpoint) if args.endpoint else MockClassifier()
    try:
        ev = evaluate(res.events, clf, threshold=args.threshold, mode=args.mode)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text(to_markdown(ev, res, args.input), encoding="utf-8")
    (out / "report.html").write_text(to_html(ev, res, args.input), encoding="utf-8")
    o = ev.overall
    print(f"events={ev.total} flagged={ev.flagged} precision={o.precision:.2f} recall={o.recall:.2f} "
          f"rejected_lines={len(res.errors)} errors={ev.errors}")
    print(f"report written to {out / 'report.html'}")
    return 0


def cmd_sample(args) -> int:
    n = write_sample(args.out, args.count, args.seed)
    print(f"wrote {n} lines to {args.out}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="agent-security-eval", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="check an export without classifying")
    v.add_argument("input"); v.set_defaults(fn=cmd_validate)
    r = sub.add_parser("run", help="classify and produce a report")
    r.add_argument("input")
    r.add_argument("--out", default="out")
    r.add_argument("--threshold", type=float, default=0.5)
    r.add_argument("--mode", choices=["observe", "enforce"], default="observe")
    r.add_argument("--endpoint", help="classifier URL; omit to use the offline mock")
    r.set_defaults(fn=cmd_run)
    s = sub.add_parser("sample", help="generate a synthetic export")
    s.add_argument("--out", default="data/sample_events.jsonl")
    s.add_argument("--count", type=int, default=120)
    s.add_argument("--seed", type=int, default=7)
    s.set_defaults(fn=cmd_sample)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
