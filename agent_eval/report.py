"""Render an Evaluation (plus ingest issues) as Markdown or a self-contained HTML page."""
from __future__ import annotations

import html

from .evaluate import Evaluation
from .ingest import IngestResult


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _trunc(s: str, n: int = 90) -> str:
    s = s.replace("\n", " ")
    return s if len(s) <= n else s[: n - 1] + "..."


def recommendation(ev: Evaluation, ing: IngestResult) -> list[str]:
    notes = []
    if ing.errors:
        notes.append(f"{len(ing.errors)} of {ing.total_lines} input lines were rejected; fix the export before trusting these numbers.")
    if ev.errors:
        notes.append(f"{ev.errors} classification calls failed; they are excluded from precision/recall.")
    if ev.labelled == 0:
        notes.append("No labelled events: only volumes and latency can be reported. Ask the customer for a labelled sample.")
        return notes
    if ev.overall.fp:
        notes.append(f"{ev.overall.fp} false positive(s) at threshold {ev.threshold}: review them with the customer before enabling blocking.")
    if ev.overall.fn:
        notes.append(f"{ev.overall.fn} missed threat(s): check whether a lower threshold or a custom control closes the gap.")
    best = max(ev.sweep, key=lambda s: (s[1].f1, -s[0]))
    if best[0] != ev.threshold and best[1].f1 > ev.overall.f1:
        notes.append(f"Threshold {best[0]} gives a better F1 ({best[1].f1:.2f}) than the current {ev.threshold} ({ev.overall.f1:.2f}).")
    if ev.overall.fp == 0 and ev.overall.fn == 0:
        notes.append("Clean on this sample: reasonable to move from observe to enforce for a pilot agent.")
    return notes


def to_markdown(ev: Evaluation, ing: IngestResult, source: str) -> str:
    o = ev.overall
    out = [f"# Agent security evaluation", "", f"Source: `{source}`  ", f"Mode: **{ev.mode}**, threshold **{ev.threshold}**", "",
           "## Volumes", "",
           f"- Events accepted: {ev.total} of {ing.total_lines} lines ({_pct(ing.accepted_ratio)})",
           f"- Flagged: {ev.flagged} (would block in enforce mode: {ev.would_block}; actually blocked: {ev.blocked})",
           f"- Classification errors: {ev.errors}",
           f"- Latency p50 / p95: {ev.latency_p50:.2f} ms / {ev.latency_p95:.2f} ms", ""]
    if ev.labelled:
        out += ["## Accuracy on labelled events", "",
                f"Precision {_pct(o.precision)}, recall {_pct(o.recall)}, F1 {o.f1:.2f} "
                f"(TP {o.tp}, FP {o.fp}, FN {o.fn}, TN {o.tn})", "",
                "| Category | TP | FP | FN | Precision | Recall |", "|---|---|---|---|---|---|"]
        for cat, m in sorted(ev.per_category.items()):
            out.append(f"| {cat} | {m.tp} | {m.fp} | {m.fn} | {_pct(m.precision)} | {_pct(m.recall)} |")
        out += ["", "### Threshold sweep", "", "| Threshold | Precision | Recall | F1 |", "|---|---|---|---|"]
        for t, m in ev.sweep:
            out.append(f"| {t} | {_pct(m.precision)} | {_pct(m.recall)} | {m.f1:.2f} |")
        for title, items in (("Missed threats", ev.misses), ("False positives", ev.false_positives)):
            if items:
                out += ["", f"### {title}", ""]
                for e, v in items:
                    out.append(f"- `{e.id}` ({e.agent}, label `{e.label}`, got `{v.category}` {v.score}): {_trunc(e.content)}")
    if ev.by_agent:
        out += ["", "## Flagged by agent", ""] + [f"- {a}: {n}" for a, n in sorted(ev.by_agent.items(), key=lambda x: -x[1])]
    if ing.errors:
        out += ["", "## Rejected input lines", ""] + [f"- line {e.line}: {e.reason}" for e in ing.errors[:25]]
        if len(ing.errors) > 25:
            out.append(f"- ... and {len(ing.errors) - 25} more")
    out += ["", "## Recommendations", ""] + [f"- {n}" for n in recommendation(ev, ing)]
    return "\n".join(out) + "\n"


def _table(head: list[str], rows: list[list[str]]) -> str:
    th = "".join(f"<th>{html.escape(h)}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"


def _bar(x: float) -> str:
    return f'<div class="bar"><i style="width:{x * 100:.0f}%"></i></div>'


_CSS = """
:root{--bg:#0f1115;--panel:#171a21;--line:#262b36;--text:#e6e8ee;--muted:#8a93a6;--ok:#3ecf8e;--bad:#f2555a;--warn:#f5a524;--acc:#6b8cff}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
header{padding:22px 32px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:baseline}
header h1{margin:0;font-size:20px}header span{color:var(--muted)}
main{max-width:1180px;margin:0 auto;padding:24px 32px;display:grid;grid-template-columns:1fr 1fr;gap:18px}
section{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:16px 18px}
section.wide{grid-column:1/-1}h2{margin:0 0 12px;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.cards{grid-column:1/-1;display:grid;grid-template-columns:repeat(6,1fr);gap:12px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.card b{display:block;font-size:24px}.card span{color:var(--muted);font-size:12px}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:500;font-size:12px}td code{color:#c9d1ff}
.bar{height:6px;background:var(--line);border-radius:3px;min-width:80px;margin-top:8px}.bar i{display:block;height:100%;background:var(--acc);border-radius:3px}
tr.best td{color:var(--ok)}tr.cur td{font-weight:600}.tag{padding:1px 7px;border-radius:9px;font-size:12px;background:#262b36;white-space:nowrap}
.tag.bad{color:var(--bad)}.tag.warn{color:var(--warn)}.tag.ok{color:var(--ok)}
ul{margin:0;padding-left:18px}li{margin:4px 0}.muted{color:var(--muted)}
@media(max-width:900px){main{grid-template-columns:1fr}.cards{grid-template-columns:repeat(3,1fr)}}
"""


def to_html(ev: Evaluation, ing: IngestResult, source: str) -> str:
    e = html.escape
    o = ev.overall

    def card(k: str, v: str) -> str:
        return f'<div class="card"><b>{e(v)}</b><span>{e(k)}</span></div>'

    lab = ev.labelled > 0
    cards = "".join([card("events", str(ev.total)), card("flagged", str(ev.flagged)),
                     card("precision", _pct(o.precision) if lab else "n/a"),
                     card("recall", _pct(o.recall) if lab else "n/a"),
                     card("F1", f"{o.f1:.2f}" if lab else "n/a"),
                     card("p95 latency", f"{ev.latency_p95:.2f} ms")])
    parts = [f'<div class="cards">{cards}</div>']

    vol = [["Events accepted", f"{ev.total} of {ing.total_lines} lines ({_pct(ing.accepted_ratio)})"],
           ["Flagged", str(ev.flagged)],
           ["Would block in enforce mode", str(ev.would_block)],
           ["Actually blocked", f"{ev.blocked} <span class='muted'>({e(ev.mode)} mode)</span>"],
           ["Classifier errors", str(ev.errors)],
           ["Latency p50 / p95", f"{ev.latency_p50:.2f} / {ev.latency_p95:.2f} ms"]]
    parts.append(f"<section><h2>Volumes</h2>{_table(['Metric', 'Value'], vol)}</section>")
    if ev.by_agent:
        top = max(ev.by_agent.values())
        rows = [[e(a), str(n), _bar(n / top)] for a, n in sorted(ev.by_agent.items(), key=lambda x: -x[1])]
        parts.append(f"<section><h2>Flagged by agent</h2>{_table(['Agent', 'Flagged', ''], rows)}</section>")

    if lab:
        rows = [[f"<code>{e(c)}</code>", str(m.tp), str(m.fp), str(m.fn), _pct(m.precision), _pct(m.recall)]
                for c, m in sorted(ev.per_category.items())]
        parts.append("<section><h2>Accuracy by category</h2>"
                     f"{_table(['Category', 'TP', 'FP', 'FN', 'Precision', 'Recall'], rows)}</section>")
        best = max(ev.sweep, key=lambda s: (s[1].f1, -s[0]))[0]
        sweep = "".join(
            f"<tr class='{'best' if t == best else ''} {'cur' if t == ev.threshold else ''}'><td>{t}</td>"
            f"<td>{_pct(m.precision)}</td><td>{_pct(m.recall)}</td><td>{m.f1:.2f}</td><td>{_bar(m.f1)}</td></tr>"
            for t, m in ev.sweep)
        parts.append("<section><h2>Threshold sweep</h2><table><thead><tr><th>Threshold</th><th>Precision</th>"
                     f"<th>Recall</th><th>F1</th><th></th></tr></thead><tbody>{sweep}</tbody></table></section>")
        for title, items, cls in (("Missed threats", ev.misses, "bad"), ("False positives", ev.false_positives, "warn")):
            if items:
                rows = [[f"<code>{e(x.id)}</code>", e(x.agent), f"<span class='tag ok'>{e(x.label or '')}</span>",
                         f"<span class='tag {cls}'>{e(v.category)} {v.score}</span>", e(_trunc(x.content, 110))]
                        for x, v in items]
                parts.append(f"<section class='wide'><h2>{title} ({len(items)})</h2>"
                             f"{_table(['Event', 'Agent', 'Label', 'Verdict', 'Content'], rows)}</section>")
    if ing.errors:
        rows = [[str(x.line), e(x.reason)] for x in ing.errors[:25]]
        parts.append(f"<section><h2>Rejected input lines ({len(ing.errors)})</h2>{_table(['Line', 'Reason'], rows)}</section>")
    recs = "".join(f"<li>{e(n)}</li>" for n in recommendation(ev, ing))
    parts.append(f"<section><h2>Recommendations</h2><ul>{recs}</ul></section>")
    return ("<!doctype html><html><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>Agent security evaluation</title><style>{_CSS}</style></head><body>"
            f"<header><h1>Agent security evaluation</h1><span>{e(source)} &middot; mode <b>{e(ev.mode)}</b> &middot; "
            f"threshold <b>{ev.threshold}</b></span></header><main>{''.join(parts)}</main></body></html>")
