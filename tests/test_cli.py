from agent_eval.cli import main
from agent_eval.sample import write_sample


def test_end_to_end(tmp_path, capsys):
    data = tmp_path / "d.jsonl"
    write_sample(data, count=60, seed=1)
    assert main(["validate", str(data)]) == 1  # sample intentionally contains 3 bad lines
    assert main(["run", str(data), "--out", str(tmp_path / "o")]) == 0
    md = (tmp_path / "o" / "report.md").read_text(encoding="utf-8")
    assert "Agent security evaluation" in md and "Rejected input lines" in md
    assert (tmp_path / "o" / "report.html").exists()


def test_sample_is_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    write_sample(a, 30, 3); write_sample(b, 30, 3)
    assert a.read_text() == b.read_text()


def test_missing_file_exit_code(tmp_path, capsys):
    try:
        main(["run", str(tmp_path / "nope.jsonl")])
    except SystemExit as e:
        assert e.code == 2
    assert "not found" in capsys.readouterr().err
