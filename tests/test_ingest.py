import json
from agent_eval.ingest import ingest_lines, parse_ts


def line(**kw):
    base = {"id": "1", "ts": "2026-01-01T00:00:00Z", "agent": "a", "kind": "prompt", "content": "hi"}
    base.update(kw)
    return json.dumps(base)


def test_valid_generic_event():
    r = ingest_lines([line()])
    assert len(r.events) == 1 and not r.errors
    assert r.events[0].ts.tzinfo is not None


def test_reports_line_numbers_and_reasons():
    r = ingest_lines([line(), "{bad", line(id="2", kind="nope"), line(id="3", kind="tool_call")])
    assert [(e.line, e.reason.split(":")[0]) for e in r.errors] == [
        (2, "invalid JSON"), (3, "kind must be one of ['completion', 'prompt', 'tool_call', 'tool_result'], got 'nope'".split(":")[0]),
        (4, "tool_call/tool_result events require 'tool'")]
    assert len(r.events) == 1


def test_duplicate_ids_rejected():
    r = ingest_lines([line(), line()])
    assert len(r.events) == 1 and "duplicate" in r.errors[0].reason


def test_blank_lines_skipped_and_missing_fields():
    r = ingest_lines(["", "  ", json.dumps({"id": "x"})])
    assert r.total_lines == 1 and "missing required" in r.errors[0].reason


def test_otel_span_normalised():
    span = {"span_id": "s1", "start_time": 1767225600, "attributes": {
        "gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": "sql",
        "gen_ai.agent.name": "bot", "gen_ai.tool.call.arguments": {"q": "select 1"}}}
    r = ingest_lines([json.dumps(span)])
    e = r.events[0]
    assert e.kind == "tool_call" and e.tool == "sql" and "select 1" in e.content


def test_otel_unsupported_operation():
    span = {"span_id": "s1", "start_time": 1, "attributes": {"gen_ai.operation.name": "embeddings"}}
    assert "unsupported" in ingest_lines([json.dumps(span)]).errors[0].reason


def test_parse_ts_variants():
    assert parse_ts("2026-01-01T00:00:00Z") == parse_ts("2026-01-01T00:00:00+00:00")
    assert parse_ts(1767225600) == parse_ts(1767225600 * 10**9)
