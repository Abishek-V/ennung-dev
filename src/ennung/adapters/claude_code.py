"""Claude Code in Terminal: start a session, ask one-shot questions, type into a session, read it.

Claude Code keeps its own permission prompts. EnNunG reads them out and never answers them:
it refuses to type while a prompt is showing, and refuses text that looks like an answer
("1", "yes", "allow"). Prompts go to Claude Code, which runs in the cloud on your Claude
account, so every tool here that sends text waits for approval.
"""

from __future__ import annotations

import re
import shlex
from typing import ClassVar

from pydantic import BaseModel, Field

from ennung.adapters.base import Adapter, NoArgs, Result, ToolSpec
from ennung.adapters.files import expand
from ennung.adapters.terminal import last_lines
from ennung.control import osascript
from ennung.safety.classifier import ANSWER_LIKE as _ANSWER_LIKE
from ennung.safety.levels import Severity


class StartArgs(BaseModel):
    folder: str = Field(default="~", description="Project folder to start Claude Code in")


class AskArgs(BaseModel):
    prompt: str = Field(min_length=1, description="The question or task for Claude Code")
    folder: str = Field(default="~", description="Project folder to run it in")


class SendArgs(BaseModel):
    text: str = Field(min_length=1, description="What to type into the running Claude Code session")


# What Claude Code's permission prompts look like ("Do you want to make this edit?",
# "❯ 1. Yes", "2. Yes, and don't ask again", "3. No, and tell Claude what to do differently").
_PROMPT_LINE = re.compile(r"do you want to|would you like to|allow .+\?|permission", re.I)
_CHOICE_LINE = re.compile(r"^\s*[❯>]?\s*\d\.\s+(yes|no|allow|deny)\b", re.I)
# Text that would answer such a prompt rather than ask Claude something.
ANSWER_LIKE = _ANSWER_LIKE


def permission_prompt(screen: str, lookback: int = 25) -> str | None:
    """The question line if Claude Code is waiting on a permission prompt, else None."""
    # Claude Code draws its prompts in a box: drop the border characters first.
    lines = [line.strip().strip("│┃╭╮╰╯─━ ").strip() for line in screen.splitlines()[-lookback:]]
    lines = [line for line in lines if line]
    if not any(_CHOICE_LINE.match(line) for line in lines):
        return None
    for line in reversed(lines):
        if _PROMPT_LINE.search(line):
            return line
    return "Claude Code is showing a choice"


def shell_line(folder: str, *argv: str) -> str:
    return f"cd {shlex.quote(str(expand(folder)))} && " + " ".join(shlex.quote(a) for a in argv)


_NEW_WINDOW = """
on run argv
    tell application "Terminal"
        activate
        do script (item 1 of argv)
    end tell
    return "ok"
end run
"""

# Find the Terminal tab running claude (front window first) and return its id and screen.
_FIND = """
tell application "Terminal"
    repeat with w in windows
        repeat with t in tabs of w
            set ps to processes of t
            set isClaude to ps contains "claude"
            if not isClaude and ps contains "node" then
                set isClaude to (contents of t) contains "claude"
            end if
            if isClaude then
                return (id of w as text) & tab & (index of t as text) & tab & (contents of t)
            end if
        end repeat
    end repeat
end tell
return ""
"""

_TYPE = """
on run argv
    set wid to (item 1 of argv) as integer
    set ti to (item 2 of argv) as integer
    tell application "Terminal"
        do script (item 3 of argv) in tab ti of window id wid
    end tell
    return "ok"
end run
"""


def find_session() -> tuple[str, str, str] | None:
    out = osascript.run(_FIND)
    if not out:
        return None
    wid, ti, screen = out.split("\t", 2)
    return wid, ti, screen


class ClaudeCodeAdapter(Adapter):
    name: ClassVar[str] = "claude"
    bundle_id: ClassVar[str] = "com.apple.Terminal"
    tools: ClassVar[list[ToolSpec]] = [
        ToolSpec(
            "claude.start",
            "Start a Claude Code session in Terminal in a project folder.",
            StartArgs,
            Severity.OUTWARD,
        ),
        ToolSpec(
            "claude.ask",
            "Ask Claude Code a one-shot question (claude -p) in Terminal.",
            AskArgs,
            Severity.OUTWARD,
        ),
        ToolSpec(
            "claude.send",
            "Type a message into the running Claude Code session.",
            SendArgs,
            Severity.OUTWARD,
        ),
        ToolSpec(
            "claude.read",
            "Read the running Claude Code session, including any question it asks.",
            NoArgs,
            Severity.LOOK,
            reads_untrusted=True,
        ),
    ]

    def do_start(self, args: StartArgs, dry_run: bool = False) -> Result:
        line = shell_line(args.folder, "claude")
        if dry_run:
            return Result(True, f"would open Terminal and run: {line}")
        osascript.run(_NEW_WINDOW, line)
        return Result(True, f"started Claude Code in {args.folder}")

    def do_ask(self, args: AskArgs, dry_run: bool = False) -> Result:
        line = shell_line(args.folder, "claude", "-p", args.prompt)
        if dry_run:
            return Result(
                True, f"would send this to Claude Code (your Claude account):\n  {args.prompt}"
            )
        osascript.run(_NEW_WINDOW, line)
        return Result(True, "asked Claude Code; the answer appears in the new Terminal window")

    def do_send(self, args: SendArgs, dry_run: bool = False) -> Result:
        if ANSWER_LIKE.match(args.text):
            return Result(
                False,
                "that looks like an answer to a Claude Code prompt; EnNunG never answers those",
            )
        if dry_run:
            return Result(True, f"would type into Claude Code:\n  {args.text}")
        session = find_session()
        if session is None:
            return Result(False, "no Claude Code session is running in Terminal")
        wid, ti, screen = session
        asking = permission_prompt(screen)
        if asking:
            return Result(
                False, f"Claude Code is asking: {asking}. Answer it yourself; nothing was typed."
            )
        osascript.run(_TYPE, wid, ti, args.text)
        return Result(True, "sent to Claude Code")

    def do_read(self, args: NoArgs, dry_run: bool = False) -> Result:
        session = find_session()
        if session is None:
            return Result(False, "no Claude Code session is running in Terminal")
        screen = last_lines(session[2], 40)
        asking = permission_prompt(screen)
        head = (
            f"Claude Code is asking: {asking} (answer it yourself in Terminal)\n\n"
            if asking
            else ""
        )
        return Result(True, head + screen, screen, untrusted=True)
