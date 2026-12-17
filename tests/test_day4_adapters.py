import json
from pathlib import Path

import pytest

from ennung.adapters import chrome, claude_code, google, mail, vscode
from ennung.brain.fastpath import match
from ennung.control.keys import parse_combo


# --- Chrome -------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "said, url",
    [
        ("github.com", "https://github.com"),
        ("news dot ycombinator dot com", "https://news.ycombinator.com"),
        ("http://localhost:8000", "http://localhost:8000"),
        ("https://example.com/a?b=1", "https://example.com/a?b=1"),
    ],
)
def test_normalise_url(said, url):
    assert chrome.normalise_url(said) == url


@pytest.mark.parametrize(
    "bad", ["javascript:alert(1)", "data:text/html,hi", "chrome://settings", "file:///etc/passwd"]
)
def test_normalise_url_refuses_non_web(bad):
    with pytest.raises(ValueError):
        chrome.normalise_url(bad)


def test_sandbox_files_are_allowed(tmp_path, monkeypatch):
    monkeypatch.setattr(chrome, "SANDBOX", tmp_path)
    page = tmp_path / "web" / "fake-gmail.html"
    assert chrome.normalise_url(str(page)) == page.resolve().as_uri()
    with pytest.raises(ValueError):
        chrome.normalise_url(str(tmp_path.parent / "elsewhere.html"))


def test_tabs_parse_and_match():
    tabs = chrome.parse_tabs(
        "1\t1\tGitHub\thttps://github.com\n1\t2\tInbox (3)\thttps://mail.google.com/\n"
    )
    assert chrome.find_tab(tabs, "inbox")[:2] == (1, 2)
    assert chrome.find_tab(tabs, "gitlab") is None
    assert chrome.find_tab(tabs, "github.com")[2] == "GitHub"


def test_click_js_embeds_the_label_as_a_string_literal():
    js = chrome.CLICK_JS % json.dumps('Send"); alert("x')
    assert '"Send\\"); alert(\\"x"' in js


# --- Gmail and Docs -----------------------------------------------------------------------
def test_compose_url_encodes_everything():
    url = google.compose_url("a@x.com, b@x.com", "Lunch & plans", "See you at 1?\nP")
    assert url.startswith("https://mail.google.com/mail/?view=cm&fs=1&to=a%40x.com%2C%20b%40x.com")
    assert "su=Lunch%20%26%20plans" in url and "body=See%20you%20at%201%3F%0AP" in url
    assert "cc=" not in url


def test_split_addresses():
    assert google.split_addresses("a@x.com; b@x.com, ,c@x.com") == ["a@x.com", "b@x.com", "c@x.com"]


def test_describe_draft():
    raw = json.dumps({"to": ["sam@example.com"], "subject": "Hi", "body": "Hello"})
    text = google.describe_draft(raw)
    assert "to: sam@example.com" in text and "subject: Hi" in text
    assert google.describe_draft("<<ENNUNG_MISSING>>") == "no open Gmail draft"


def test_gmail_dry_runs_need_no_mac():
    g = google.GmailAdapter()
    assert (
        "would open Gmail (sent)"
        in g.execute("gmail.open", google.ViewArgs(view="sent"), True).message
    )
    out = g.execute("gmail.compose", google.ComposeArgs(to="a@x.com", subject="Hi"), True).message
    assert out == 'would start a Gmail draft to a@x.com: "Hi"'
    assert not g.execute("gmail.open", google.ViewArgs(view="secret"), True).ok


def test_gmail_send_refuses_when_gmail_is_not_in_front(monkeypatch):
    monkeypatch.setattr(
        google.osascript, "run", lambda script, *a, **k: "GitHub\thttps://github.com"
    )
    result = google.GmailAdapter().execute("gmail.send", google.NoArgs())
    assert not result.ok and "nothing was sent" in result.message


def test_gmail_send_clicks_only_after_reading_the_draft(monkeypatch):
    calls = []

    def fake_run(script, *args, **kw):
        if script == google._FRONT:
            return "Inbox\thttps://mail.google.com/mail/u/0/#inbox"
        js = args[0]
        calls.append("send" if "Send" in js and "click" in js else "draft")
        return (
            json.dumps({"to": ["a@x.com"], "subject": "s", "body": "b"})
            if calls[-1] == "draft"
            else "ok"
        )

    monkeypatch.setattr(google.osascript, "run", fake_run)
    monkeypatch.setattr(chrome.osascript, "run", fake_run)
    preview = google.GmailAdapter().execute("gmail.send", google.NoArgs(), dry_run=True)
    assert "to: a@x.com" in preview.message and calls == ["draft"]
    google.GmailAdapter().execute("gmail.send", google.NoArgs())
    assert calls == ["draft", "draft", "send"]


# --- Apple Mail ---------------------------------------------------------------------------
def test_mail_drafts_parse():
    assert mail.parse_drafts("sam@x.com, \tHello\n\n") == [("sam@x.com", "Hello")]


def test_mail_send_preview_shows_every_field():
    args = mail.SendArgs(to=["a@x.com"], cc=["b@x.com"], subject="Report", body="Attached.")
    text = mail.MailAdapter().execute("mail.send", args, dry_run=True).message
    assert "to: a@x.com" in text and "cc: b@x.com" in text and "subject: Report" in text


def test_mail_send_draft_refuses_several_drafts(monkeypatch):
    monkeypatch.setattr(mail.osascript, "run", lambda s, *a, **k: "a@x.com\tOne\nb@x.com\tTwo\n")
    result = mail.MailAdapter().execute("mail.send_draft", mail.NoArgs())
    assert not result.ok and "2 Mail drafts" in result.message


def test_mail_send_needs_a_recipient():
    with pytest.raises(ValueError):
        mail.SendArgs(to=[], subject="x")


# --- VS Code ------------------------------------------------------------------------------
def test_vscode_open_command():
    home = str(Path.home())
    assert vscode.open_command("~/a.py", 12, "/usr/local/bin/code") == [
        "/usr/local/bin/code", "-g", f"{home}/a.py:12"]  # fmt: skip
    assert vscode.open_command("~/proj", 0, "code") == ["code", f"{home}/proj"]
    assert vscode.open_command("~/a.py", 3, None) == ["open", "-b", vscode.BUNDLE, f"{home}/a.py"]


# --- Claude Code --------------------------------------------------------------------------
PROMPT_SCREEN = """
╭──────────────────────────────────────────╮
│ Edit file                                 │
│ src/app.py                                │
│ Do you want to make this edit to app.py?  │
│ ❯ 1. Yes                                  │
│   2. Yes, allow all edits during this session │
│   3. No, and tell Claude what to do differently │
╰──────────────────────────────────────────╯
"""


def test_permission_prompt_is_detected():
    assert (
        claude_code.permission_prompt(PROMPT_SCREEN) == "Do you want to make this edit to app.py?"
    )
    assert claude_code.permission_prompt("> add a test\n\n● Done. Added test_add.") is None


@pytest.mark.parametrize(
    "text", ["1", "yes", "Yes.", "allow", "Yes, and don't ask again", "go ahead"]
)
def test_answers_are_refused(text):
    result = claude_code.ClaudeCodeAdapter().execute("claude.send", claude_code.SendArgs(text=text))
    assert not result.ok and "never answers" in result.message


def test_send_refuses_while_a_prompt_is_showing(monkeypatch):
    typed = []
    monkeypatch.setattr(claude_code, "find_session", lambda: ("12", "1", PROMPT_SCREEN))
    monkeypatch.setattr(claude_code.osascript, "run", lambda *a, **k: typed.append(a))
    result = claude_code.ClaudeCodeAdapter().execute(
        "claude.send", claude_code.SendArgs(text="also update the README")
    )
    assert not result.ok and "Answer it yourself" in result.message and typed == []


def test_read_reports_the_prompt(monkeypatch):
    monkeypatch.setattr(claude_code, "find_session", lambda: ("12", "1", PROMPT_SCREEN))
    result = claude_code.ClaudeCodeAdapter().execute("claude.read", claude_code.NoArgs())
    assert result.message.startswith("Claude Code is asking: Do you want to make this edit")
    assert result.untrusted


def test_shell_line_quotes_the_prompt():
    line = claude_code.shell_line("~/p q", "claude", "-p", "explain $(rm -rf ~)")
    assert line.endswith("&& claude -p 'explain $(rm -rf ~)'")
    assert "'" in line.split("&&")[0]


# --- keys and fast path -------------------------------------------------------------------
def test_parse_combo():
    assert parse_combo("cmd+shift+p") == ("p", False, ["command down", "shift down"])
    assert parse_combo("return") == ("36", True, [])
    with pytest.raises(ValueError):
        parse_combo("hyper+p")


@pytest.mark.parametrize(
    "said, tool",
    [
        ("open gmail", "gmail.open"),
        ("new google doc", "docs.new"),
        ("open github.com", "chrome.open_url"),
        ("search the web for mlx", "chrome.search"),
        ("open the fake gmail page", "chrome.open_url"),
    ],
)
def test_day4_fast_path(said, tool):
    assert match(said).tool == tool


def test_dotted_names_are_not_apps():
    assert match("open docs.new") is None or match("open docs.new").tool != "app.open"
