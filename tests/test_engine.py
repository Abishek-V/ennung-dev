import json
from typing import ClassVar

from pydantic import BaseModel

from ennung.adapters.base import Adapter, Result, ToolSpec
from ennung.brain.router import Plan
from ennung.brain.toolcall import ToolCall
from ennung.brain.tools import Registry
from ennung.engine import Engine
from ennung.safety.levels import Decision, Mode, Severity


class TextArgs(BaseModel):
    text: str = ""


class FakeAdapter(Adapter):
    name: ClassVar[str] = "fake"
    tools: ClassVar[list[ToolSpec]] = [
        ToolSpec("fake.look", "look", TextArgs, Severity.LOOK),
        ToolSpec("fake.read", "read", TextArgs, Severity.LOOK, reads_untrusted=True),
        ToolSpec("fake.note", "new note", TextArgs, Severity.CREATE),
        ToolSpec("fake.shell", "run", TextArgs, Severity.OUTWARD, kind="terminal"),
    ]

    def __init__(self):
        super().__init__()
        self.done = []

    def _act(self, name, args, dry_run, untrusted=False):
        if dry_run:
            return Result(True, f"would {name} {args.text}")
        self.done.append((name, args.text))
        return Result(True, f"did {name}", data="SECRET NOTE TEXT", untrusted=untrusted)

    def do_look(self, args, dry_run=False):
        return self._act("look", args, dry_run)

    def do_read(self, args, dry_run=False):
        return self._act("read", args, dry_run, untrusted=True)

    def do_note(self, args, dry_run=False):
        return self._act("note", args, dry_run)

    def do_shell(self, args, dry_run=False):
        return self._act("shell", args, dry_run)


class FakeBrain:
    def __init__(self, registry, calls, rating=None):
        self.registry, self.calls, self.rating = registry, list(calls), rating

    def plan(self, transcript, context=""):
        call = self.calls.pop(0)
        if call is None:
            return Plan(None, "chatty", error="no tool call")
        return Plan(self.registry.validate(call), "raw")

    def rate(self, transcript, call):
        return self.rating


def make(tmp_path, calls, mode=Mode.BALANCED, answer=True, rating=None, dry_run=False):
    adapter = FakeAdapter()
    registry = Registry([adapter])
    asked = []

    def approver(summary, decision, timeout):
        asked.append(decision)
        return answer

    out = []
    engine = Engine(
        registry=registry,
        brain=FakeBrain(registry, calls, rating),
        audit_file=tmp_path / "a.jsonl",
        mode=lambda: mode,
        approver=approver,
        out=out.append,
        dry_run=dry_run,
    )
    return engine, adapter, asked, out


def audit_lines(tmp_path):
    return [json.loads(x) for x in (tmp_path / "a.jsonl").read_text().splitlines()]


def test_level_zero_runs_without_asking(tmp_path):
    engine, adapter, asked, out = make(tmp_path, [ToolCall(tool="fake.look", args={"text": "a"})])
    outcome = engine.handle("look at a")
    assert outcome.decision == "run" and outcome.approved and asked == []
    assert adapter.done == [("look", "a")]
    assert audit_lines(tmp_path)[0]["tool"] == "fake.look"


def test_terminal_waits_for_approval_and_rejection_stops_it(tmp_path):
    engine, adapter, asked, _ = make(
        tmp_path, [ToolCall(tool="fake.shell", args={"text": "ls"})], answer=False
    )
    outcome = engine.handle("run ls")
    assert asked == [Decision.ASK] and outcome.approved is False
    assert adapter.done == []
    assert audit_lines(tmp_path)[0]["approved"] is False


def test_model_rating_raises_the_level(tmp_path):
    engine, adapter, asked, _ = make(
        tmp_path, [ToolCall(tool="fake.look", args={"text": "x"})], rating=4
    )
    outcome = engine.handle("look")
    assert outcome.severity == 4 and asked == [Decision.ASK_HARD]


def test_untrusted_read_raises_the_next_command_and_is_not_logged(tmp_path):
    calls = [ToolCall(tool="fake.read", args={}), ToolCall(tool="fake.note", args={"text": "n"})]
    engine, adapter, asked, out = make(tmp_path, calls)
    engine.handle("read my note")
    second = engine.handle("make a note")
    assert second.severity == 2 and asked == [Decision.ASK]
    first_log = audit_lines(tmp_path)[0]
    assert "SECRET" not in json.dumps(first_log) and first_log["untrusted_chars"] > 0


def test_present_mode_blocks_anything_but_looking(tmp_path):
    engine, adapter, asked, _ = make(
        tmp_path, [ToolCall(tool="fake.note", args={"text": "n"})], mode=Mode.PRESENT,
        answer=False,
    )  # fmt: skip
    outcome = engine.handle("make a note")
    assert outcome.decision == "block" and adapter.done == []


def test_dry_run_never_acts(tmp_path):
    engine, adapter, asked, out = make(
        tmp_path, [ToolCall(tool="fake.look", args={"text": "a"})], dry_run=True
    )
    engine.handle("look at a")
    assert adapter.done == [] and "would look a" in out


def test_nothing_planned_is_audited(tmp_path):
    engine, adapter, asked, out = make(tmp_path, [None])
    outcome = engine.handle("sing a song")
    assert outcome.bound is None and outcome.error
    assert any(line.startswith("couldn't plan that") for line in out)
    assert audit_lines(tmp_path)[0]["error"]
