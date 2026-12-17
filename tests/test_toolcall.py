import pytest

from ennung.brain.toolcall import ToolCall, ToolCallError, parse_tool_calls


def test_json_tool_call():
    text = (
        '<tool_call>\n{"name": "finder.open", "arguments": {"path": "~/Downloads"}}\n</tool_call>'
    )
    assert parse_tool_calls(text) == [ToolCall(tool="finder.open", args={"path": "~/Downloads"})]


def test_xml_tool_call_qwen3_coder_style():
    text = (
        "<tool_call>\n<function=notes.create>\n<parameter=title>\ngroceries\n</parameter>\n"
        "</function>\n</tool_call>"
    )
    assert parse_tool_calls(text) == [ToolCall(tool="notes.create", args={"title": "groceries"})]


def test_think_block_is_dropped():
    text = (
        '<think>maybe terminal.run?</think><tool_call>{"name": "app.open", '
        '"arguments": {"app": "Notes"}}</tool_call>'
    )
    assert parse_tool_calls(text)[0].tool == "app.open"


def test_string_encoded_arguments():
    text = '<tool_call>{"name": "app.open", "arguments": "{\\"app\\": \\"Mail\\"}"}</tool_call>'
    assert parse_tool_calls(text)[0].args == {"app": "Mail"}


def test_two_calls_kept_in_order():
    text = (
        '<tool_call>{"name": "app.open", "arguments": {"app": "Notes"}}</tool_call>'
        '<tool_call>{"name": "notes.create", "arguments": {"title": "x"}}</tool_call>'
    )
    assert [c.tool for c in parse_tool_calls(text)] == ["app.open", "notes.create"]


def test_unclosed_tag_from_max_tokens_still_parses():
    text = '<tool_call>{"name": "app.open", "arguments": {"app": "Notes"}}'
    assert parse_tool_calls(text)[0].tool == "app.open"


def test_bare_json_without_tags():
    assert parse_tool_calls('{"name": "app.open", "arguments": {}}')[0].tool == "app.open"


@pytest.mark.parametrize(
    "text",
    [
        "Sure, I can open Notes for you!",
        "<tool_call>not json</tool_call>",
        '<tool_call>{"arguments": {}}</tool_call>',  # no name
        "",
    ],
)
def test_unusable_output_raises(text):
    with pytest.raises(ToolCallError):
        parse_tool_calls(text)


def test_pretty():
    assert ToolCall(tool="app.open", args={"app": "Notes"}).pretty() == "app.open(app='Notes')"
