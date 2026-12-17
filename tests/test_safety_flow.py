import json

from ennung.safety import approval, audit
from ennung.safety.levels import Decision


def answers(*lines):
    it = iter(lines)
    return lambda timeout: next(it)


def test_ask_enter_approves_and_n_rejects():
    out = []
    assert approval.ask("x", Decision.ASK, reader=answers("\n"), out=out.append)
    assert not approval.ask("x", Decision.ASK, reader=answers("n\n"), out=out.append)
    assert not approval.ask("x", Decision.ASK, reader=answers("\x1b\n"), out=out.append)


def test_hard_needs_the_word_and_timeout_rejects():
    out = []
    assert not approval.ask("x", Decision.ASK_HARD, reader=answers("\n"), out=out.append)
    assert not approval.ask("x", Decision.ASK_HARD, reader=answers("yes\n"), out=out.append)
    assert approval.ask("x", Decision.ASK_HARD, reader=answers("approve\n"), out=out.append)
    assert not approval.ask("x", Decision.ASK, reader=lambda t: None, out=out.append)
    assert "no answer: cancelled" in out


def test_run_and_block_never_read():
    def boom(timeout):
        raise AssertionError("should not read")

    assert approval.ask("x", Decision.RUN, reader=boom)
    assert not approval.ask("x", Decision.BLOCK, reader=boom, out=lambda s: None)


def test_audit_writes_json_lines_without_empty_fields(tmp_path):
    log = tmp_path / "audit.jsonl"
    audit.record(log, transcript="open notes", path="fast", mode="balanced", tool="app.open",
                 args={"app": "notes"}, severity=0, decision="run", approved=True)  # fmt: skip
    audit.record(log, transcript="??", path="", mode="balanced", error="no rule")
    first, second = (json.loads(line) for line in log.read_text().splitlines())
    assert first["tool"] == "app.open" and first["approved"] is True
    assert "tool" not in second and second["error"] == "no rule"
