"""VS Code: open files at a line with the `code` command, run commands through the palette.

The `code` command comes from VS Code's "Shell Command: Install 'code' command in PATH"; if it
is missing, EnNunG uses the copy inside the app, then `open -b`. Palette commands are typed
with Cmd+Shift+P and rated by their words, so "Delete File" waits like any delete.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel, Field

from ennung.adapters.base import Adapter, Result, ToolSpec
from ennung.adapters.files import expand
from ennung.control import keys
from ennung.safety.levels import Severity

BUNDLE = "com.microsoft.VSCode"
APP = "Visual Studio Code"
BUNDLED_CLI = Path("/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code")


class OpenArgs(BaseModel):
    path: str = Field(min_length=1, description="File or folder, such as ~/Projects/app/main.py")
    line: int = Field(default=0, ge=0, description="Line to jump to; 0 means the top")


class CommandArgs(BaseModel):
    command: str = Field(min_length=1, description="Command palette entry, such as Format Document")


def code_cli() -> str | None:
    found = shutil.which("code")
    if found:
        return found
    return str(BUNDLED_CLI) if BUNDLED_CLI.exists() else None


def open_command(path: str, line: int = 0, cli: str | None = None) -> list[str]:
    target = str(expand(path))
    if cli:
        return [cli, "-g", f"{target}:{line}"] if line else [cli, target]
    return ["open", "-b", BUNDLE, target]


class VSCodeAdapter(Adapter):
    name: ClassVar[str] = "vscode"
    bundle_id: ClassVar[str] = BUNDLE
    tools: ClassVar[list[ToolSpec]] = [
        ToolSpec(
            "vscode.open",
            "Open a file (at a line) or a folder in VS Code.",
            OpenArgs,
            Severity.CREATE,
        ),
        ToolSpec(
            "vscode.command",
            "Run a VS Code command palette command.",
            CommandArgs,
            Severity.EDIT,
            kind="click",
        ),
    ]

    def do_open(self, args: OpenArgs, dry_run: bool = False) -> Result:
        where = f"{args.path}:{args.line}" if args.line else args.path
        if dry_run:
            return Result(True, f"would open {where} in VS Code")
        subprocess.run(open_command(args.path, args.line, code_cli()), check=True)
        return Result(True, f"opened {where} in VS Code")

    def do_command(self, args: CommandArgs, dry_run: bool = False) -> Result:
        if dry_run:
            return Result(True, f'would run "{args.command}" from the VS Code command palette')
        keys.press("cmd+shift+p", app=APP)
        time.sleep(0.3)
        keys.type_text(args.command)
        time.sleep(0.3)
        keys.press("return")
        return Result(True, f'ran "{args.command}" in VS Code')
