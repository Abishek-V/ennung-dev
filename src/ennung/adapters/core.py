"""Tools that belong to no single app: open an app, or say nothing fits."""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, Field

from ennung.adapters.base import Adapter, Result, ToolSpec
from ennung.control import apps
from ennung.safety.levels import Severity


class AppArgs(BaseModel):
    app: str = Field(min_length=1, description="App name, e.g. Notes or Google Chrome")


class NoneArgs(BaseModel):
    reason: str = Field(default="", description="Why no tool fits")


class CoreAdapter(Adapter):
    name: ClassVar[str] = "core"
    tools: ClassVar[list[ToolSpec]] = [
        ToolSpec("app.open", "Open or switch to a Mac app.", AppArgs, Severity.LOOK),
        ToolSpec("none", "No tool fits the request.", NoneArgs, Severity.LOOK),
    ]

    def do_open(self, args: AppArgs, dry_run: bool = False) -> Result:
        name = apps.real_name(args.app)
        if dry_run:
            return Result(True, f"would open {name}")
        apps.open_app(name)
        return Result(True, f"opened {name}")

    def do_none(self, args: NoneArgs, dry_run: bool = False) -> Result:
        return Result(True, f"nothing to do: {args.reason}" if args.reason else "nothing to do")
