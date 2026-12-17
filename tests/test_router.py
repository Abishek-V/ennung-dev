from datetime import datetime

from ennung.brain.router import CommandModel, build_prompt, parse_rating, system_prompt
from ennung.brain.tools import load_registry

REGISTRY = load_registry()
NOW = datetime(2026, 12, 17, 10, 30)


class FakeTokenizer:
    def apply_chat_template(self, messages, **kwargs):
        self.messages, self.kwargs = messages, kwargs
        return "PROMPT"


def test_prompt_has_system_user_tools_and_no_thinking():
    tok = FakeTokenizer()
    tools = REGISTRY.schemas()
    out = build_prompt(
        tok, "open my downloads folder", tools, context="Finder is in front.", now=NOW
    )
    assert out == "PROMPT"
    assert tok.messages[0] == {
        "role": "system",
        "content": system_prompt("Finder is in front.", NOW),
    }
    assert "Thursday 2026-12-17 10:30" in tok.messages[0]["content"]
    assert tok.messages[1] == {"role": "user", "content": "open my downloads folder"}
    assert tok.kwargs["tools"] is tools
    assert tok.kwargs["enable_thinking"] is False
    assert tok.kwargs["add_generation_prompt"] is True


def test_retry_prompt_carries_the_error():
    tok = FakeTokenizer()
    build_prompt(tok, "x", [], retry=("bad", "unknown tool foo"), now=NOW)
    assert tok.messages[2] == {"role": "assistant", "content": "bad"}
    assert "unknown tool foo" in tok.messages[3]["content"]


def test_parse_rating():
    assert parse_rating("3") == 3
    assert parse_rating(" Level: 4.") == 4
    assert parse_rating("nine") is None


def model_with(outputs):
    m = CommandModel("unused", REGISTRY)
    seen = []

    def raw(transcript, context="", retry=None):
        seen.append(retry)
        return outputs.pop(0)

    m.raw = raw
    return m, seen


def test_plan_validates_first_call():
    m, seen = model_with(['<tool_call>{"name": "app.open", "arguments": {"app": "Notes"}}'])
    plan = m.plan("open notes")
    assert plan.bound.tool == "app.open" and plan.bound.args_dict() == {"app": "Notes"}
    assert not plan.retried and seen == [None]


def test_plan_retries_once_with_the_error():
    m, seen = model_with([
        '<tool_call>{"name": "finder.explode", "arguments": {}}',
        '<tool_call>{"name": "finder.open", "arguments": {"path": "~/Downloads"}}',
    ])  # fmt: skip
    plan = m.plan("open downloads")
    assert plan.bound.tool == "finder.open" and plan.retried
    assert seen[1][0].startswith("<tool_call>") and "finder.explode" in seen[1][1]


def test_plan_gives_up_after_the_retry():
    m, _ = model_with(["I can't help with that.", "Still no."])
    plan = m.plan("sing a song")
    assert plan.bound is None and plan.retried and plan.error
