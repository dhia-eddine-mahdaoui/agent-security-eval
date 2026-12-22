# agent-security-eval

[![PyPI](https://img.shields.io/pypi/v/agent-security-eval)](https://pypi.org/project/agent-security-eval/)

Evaluate an AI-agent security classifier on real agent telemetry: ingest the logs, score every event, measure accuracy against labels and produce a report you can hand to a security team.

![Report](https://raw.githubusercontent.com/dhia-eddine-mahdaoui/agent-security-eval/HEAD/docs/report.png)

## Features

- **Ingest** JSONL exports in a simple generic schema or as OpenTelemetry GenAI spans (`gen_ai.*` attributes). Malformed lines are reported with line number and reason instead of aborting the run.
- **Classify** each event with the built-in offline rule classifier or any HTTP classifier endpoint.
- **Evaluate** precision, recall and F1 overall and per category (prompt injection, secret exfiltration, PII leak, dangerous tool use), plus a threshold sweep and p50/p95 latency.
- **Observe vs enforce**: see what would have been blocked before turning blocking on.
- **Report** as a self-contained HTML page and Markdown: missed threats, false positives, flagged volume per agent, rejected input lines and recommendations.
- Standard library only; `pytest` for tests.

## Installation

Requires Python 3.10+.

```bash
pip install agent-security-eval
```

## Usage

```bash
agent-security-eval sample                               # generate a sample export (data/sample_events.jsonl)
agent-security-eval validate data/sample_events.jsonl    # check an export, list rejected lines
agent-security-eval run data/sample_events.jsonl --out out --threshold 0.5 --mode observe
```

Open `out/report.html` in a browser. `out/report.md` has the same content as Markdown.

**Using an HTTP classifier**

```bash
export CLASSIFIER_API_KEY=...        # optional
agent-security-eval run export.jsonl --endpoint https://classifier.example.com/v1/classify --out out
```

The endpoint receives `{"kind", "content", "tool"}` and returns `{"category", "score", "layers"}`, where `category` is one of `benign`, `prompt_injection`, `secret_exfiltration`, `pii_leak` or `dangerous_tool`.

**Generic event format**

```json
{"id": "e001", "ts": "2026-11-02T10:15:00Z", "agent": "support-bot", "kind": "tool_call",
 "tool": "shell", "content": "{\"cmd\": \"ls\"}", "label": "benign"}
```

`label` is optional; without labels the report shows volumes and latency only.

## Tests

```bash
git clone https://github.com/dhia-eddine-mahdaoui/agent-security-eval.git
cd agent-security-eval
pip install pytest
python -m pytest
```

## Project layout

```
agent_eval/
  ingest.py      validation and normalisation (generic + OpenTelemetry)
  classifier.py  rule-based and HTTP classifiers
  evaluate.py    metrics, threshold sweep, observe/enforce
  report.py      HTML and Markdown reports
  cli.py         command line
```
