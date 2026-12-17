from ennung.brain.router import STARTER_TOOLS, SYSTEM_PROMPT, CommandModel, build_prompt


class FakeTokenizer:
    def apply_chat_template(self, messages, **kwargs):
        self.messages, self.kwargs = messages, kwargs
        return "PROMPT"


def test_prompt_has_system_user_tools_and_no_thinking():
    tok = FakeTokenizer()
    assert build_prompt(tok, "open my downloads folder") == "PROMPT"
    assert tok.messages == [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "open my downloads folder"},
    ]
    assert tok.kwargs["tools"] is STARTER_TOOLS
    assert tok.kwargs["enable_thinking"] is False
    assert tok.kwargs["add_generation_prompt"] is True


def test_starter_tools_cover_the_eval_examples():
    names = {t["function"]["name"] for t in STARTER_TOOLS}
    assert {"finder.open", "notes.create", "finder.trash", "terminal.run"} <= names


def test_plan_returns_none_on_chatty_output(monkeypatch):
    m = CommandModel("unused")
    monkeypatch.setattr(m, "raw", lambda transcript: "I can't help with that.")
    call, raw = m.plan("sing a song")
    assert call is None and raw == "I can't help with that."


def test_plan_parses_first_call(monkeypatch):
    m = CommandModel("unused")
    monkeypatch.setattr(
        m, "raw", lambda t: '<tool_call>{"name": "app.open", "arguments": {"app": "Notes"}}'
    )
    call, _ = m.plan("open notes")
    assert call.tool == "app.open" and call.args == {"app": "Notes"}
