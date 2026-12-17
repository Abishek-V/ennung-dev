"""Generic menu-bar adapter: drive any app through its menus, even one EnNunG has never seen.

Every Mac app lists its menus through accessibility. `menu.list` reads the front app's menu
items; `menu.click` chooses one by path, such as "Format > Font > Bold". Goes through System
Events, so the terminal needs Accessibility and permission to control System Events.
Menu items with risky words (Delete, Send, Empty Trash…) are raised by the classifier.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, Field

from ennung.adapters.base import Adapter, Result, ToolSpec
from ennung.control import osascript
from ennung.safety.levels import Severity


class ListArgs(BaseModel):
    app: str = Field(default="", description="App name; empty means the app in front")


class ClickArgs(BaseModel):
    path: str = Field(min_length=1, description='Menu path, e.g. "Format > Font > Bold"')
    app: str = Field(default="", description="App name; empty means the app in front")


_LIST = """
on run argv
    tell application "System Events"
        if (item 1 of argv) is "" then
            set p to first application process whose frontmost is true
        else
            set p to application process (item 1 of argv)
        end if
        set out to {name of p}
        repeat with m in menu bar items of menu bar 1 of p
            set mName to name of m
            if mName is not missing value and mName is not "Apple" then
                try
                    repeat with i in menu items of menu 1 of m
                        set iName to name of i
                        if iName is not missing value then
                            set end of out to mName & " > " & iName
                        end if
                    end repeat
                end try
            end if
        end repeat
    end tell
    set AppleScript's text item delimiters to linefeed
    return out as text
end run
"""

_CLICK = """
on run argv
    set appName to item 1 of argv
    set parts to items 2 thru -1 of argv
    tell application "System Events"
        if appName is "" then
            set p to first application process whose frontmost is true
        else
            set p to application process appName
        end if
        set target to menu bar item (item 1 of parts) of menu bar 1 of p
        repeat with i from 2 to count of parts
            set target to menu item (item i of parts) of menu 1 of target
        end repeat
        click target
    end tell
    return "ok"
end run
"""


def split_path(path: str) -> list[str]:
    parts = [p.strip() for p in path.replace("→", ">").split(">")]
    if len(parts) < 2 or not all(parts):
        raise ValueError(f'menu path needs a menu and an item, like "File > New Window": {path!r}')
    return parts


class MenuAdapter(Adapter):
    name: ClassVar[str] = "menu"
    tools: ClassVar[list[ToolSpec]] = [
        ToolSpec("menu.list", "List the menu items of an app.", ListArgs, Severity.LOOK),
        ToolSpec(
            "menu.click",
            "Choose a menu item by its path in an app's menu bar.",
            ClickArgs,
            Severity.EDIT,
            kind="menu",
        ),
    ]

    def do_list(self, args: ListArgs, dry_run: bool = False) -> Result:
        lines = osascript.run(_LIST, args.app).splitlines()
        app, items = (lines[0], lines[1:]) if lines else ("", [])
        return Result(True, f"{app}: {len(items)} menu items", items)

    def do_click(self, args: ClickArgs, dry_run: bool = False) -> Result:
        parts = split_path(args.path)
        where = f" in {args.app}" if args.app else ""
        if dry_run:
            return Result(True, f"would choose {' > '.join(parts)}{where}")
        osascript.run(_CLICK, args.app, *parts)
        return Result(True, f"chose {' > '.join(parts)}{where}")
