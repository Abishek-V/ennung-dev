"""Terminal: run a command in a visible Terminal window, and read what it printed.

Every command is at least level 3 and waits for approval (the Easy-mode read-only exception
aside); the classifier raises `sudo`, `rm -rf`, `curl … | sh` and the like to level 4.
Commands run in Terminal where you can see them, never in a hidden shell.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, Field

from ennung.adapters.base import Adapter, NoArgs, Result, ToolSpec
from ennung.control import osascript
from ennung.safety.levels import Severity


class CommandArgs(BaseModel):
    command: str = Field(min_length=1, description="The exact shell command")


_RUN = """
on run argv
    set c to item 1 of argv
    tell application "Terminal"
        activate
        if (count of windows) is 0 then
            do script c
        else if busy of selected tab of front window then
            do script c -- something is running there (maybe Claude Code): use a new window
        else
            do script c in selected tab of front window
        end if
    end tell
    return "ok"
end run
"""

_READ = """
tell application "Terminal"
    if (count of windows) is 0 then return ""
    return contents of selected tab of front window
end tell
"""


def last_lines(text: str, n: int = 30) -> str:
    lines = [line.rstrip() for line in text.rstrip().splitlines()]
    return "\n".join(lines[-n:])


class TerminalAdapter(Adapter):
    name: ClassVar[str] = "terminal"
    bundle_id: ClassVar[str] = "com.apple.Terminal"
    tools: ClassVar[list[ToolSpec]] = [
        ToolSpec(
            "terminal.run",
            "Run a shell command in Terminal.",
            CommandArgs,
            Severity.OUTWARD,
            kind="terminal",
        ),
        ToolSpec(
            "terminal.read",
            "Read the last lines in the front Terminal window.",
            NoArgs,
            Severity.LOOK,
            reads_untrusted=True,
        ),
    ]

    def do_run(self, args: CommandArgs, dry_run: bool = False) -> Result:
        if dry_run:
            return Result(True, f"would run in Terminal: {args.command}")
        osascript.run(_RUN, args.command)
        return Result(True, f"running in Terminal: {args.command}")

    def do_read(self, args: NoArgs, dry_run: bool = False) -> Result:
        text = last_lines(osascript.run(_READ))
        return Result(True, text or "(Terminal is empty)", text, untrusted=True)
