"""Finder: open, list, new folder, rename, move, tidy by type, and move to Trash.

Moves and tidying show a dry run first and write an undo file (`ennung undo` reverses the
last one). Deletes go to the Trash through Finder, never `rm`, so they can be put back.
"""

from __future__ import annotations

import subprocess
from typing import ClassVar

from pydantic import BaseModel, Field

from ennung.adapters import files
from ennung.adapters.base import Adapter, Result, ToolSpec
from ennung.control import osascript
from ennung.safety.levels import Severity


class PathArgs(BaseModel):
    path: str = Field(min_length=1, description="Folder or file path, e.g. ~/Downloads")


class FolderArgs(BaseModel):
    folder: str = Field(min_length=1, description="Folder path, e.g. ~/Downloads")


class MatchArgs(BaseModel):
    folder: str = Field(min_length=1, description="Folder path")
    match: str = Field(default="*", description="Filename pattern, e.g. Screenshot* or *.pdf")


class MoveArgs(MatchArgs):
    destination: str = Field(min_length=1, description="Folder to move the files into")


class NewFolderArgs(BaseModel):
    parent: str = Field(min_length=1, description="Where to create it, e.g. ~/Desktop")
    name: str = Field(min_length=1, description="New folder name")


class RenameArgs(BaseModel):
    path: str = Field(min_length=1, description="File or folder to rename")
    new_name: str = Field(min_length=1, description="New name, without a folder path")


_TRASH = """
on run argv
    set n to 0
    tell application "Finder"
        repeat with p in argv
            delete (POSIX file (p as text) as alias)
            set n to n + 1
        end repeat
    end tell
    return n
end run
"""

_FRONT_WINDOW = """
tell application "Finder"
    if (count of Finder windows) is 0 then return ""
    return POSIX path of (target of front Finder window as alias)
end tell
"""


class FinderAdapter(Adapter):
    name: ClassVar[str] = "finder"
    bundle_id: ClassVar[str] = "com.apple.finder"
    tools: ClassVar[list[ToolSpec]] = [
        ToolSpec("finder.open", "Open a folder or file.", PathArgs, Severity.LOOK),
        ToolSpec("finder.reveal", "Show a file selected in Finder.", PathArgs, Severity.LOOK),
        ToolSpec("finder.list", "List the files in a folder.", FolderArgs, Severity.LOOK),
        ToolSpec("finder.new_folder", "Create a folder.", NewFolderArgs, Severity.CREATE),
        ToolSpec("finder.rename", "Rename a file or folder.", RenameArgs, Severity.EDIT),
        ToolSpec(
            "finder.move",
            "Move files matching a pattern into another folder.",
            MoveArgs,
            Severity.EDIT,
            kind="move",
        ),
        ToolSpec(
            "finder.tidy",
            "Sort a folder's loose files into folders by type (Images, Documents, …).",
            FolderArgs,
            Severity.EDIT,
            kind="move",
        ),
        ToolSpec(
            "finder.trash",
            "Move files matching a pattern in a folder to the Trash.",
            MatchArgs,
            Severity.OUTWARD,
            kind="delete",
        ),
    ]

    def do_open(self, args: PathArgs, dry_run: bool = False) -> Result:
        path = files.expand(args.path)
        if not path.exists():
            return Result(False, f"nothing at {args.path}")
        if dry_run:
            return Result(True, f"would open {args.path}")
        subprocess.run(["open", str(path)], check=True)
        return Result(True, f"opened {args.path}")

    def do_reveal(self, args: PathArgs, dry_run: bool = False) -> Result:
        path = files.expand(args.path)
        if not path.exists():
            return Result(False, f"nothing at {args.path}")
        if dry_run:
            return Result(True, f"would show {args.path} in Finder")
        subprocess.run(["open", "-R", str(path)], check=True)
        return Result(True, f"showed {args.path} in Finder")

    def do_list(self, args: FolderArgs, dry_run: bool = False) -> Result:
        folder = files.expand(args.folder)
        if not folder.is_dir():
            return Result(False, f"no folder at {args.folder}")
        names = sorted(p.name for p in folder.iterdir() if not p.name.startswith("."))
        shown = ", ".join(names[:30]) + (
            f" … and {len(names) - 30} more" if len(names) > 30 else ""
        )
        # File names are written by other people (downloads), so they count as untrusted text.
        return Result(True, f"{len(names)} item(s) in {args.folder}: {shown}", names, True)

    def do_new_folder(self, args: NewFolderArgs, dry_run: bool = False) -> Result:
        if "/" in args.name:
            return Result(False, "the folder name can't contain /")
        target = files.expand(args.parent) / args.name
        if target.exists():
            return Result(False, f"{args.name} already exists in {args.parent}")
        if dry_run:
            return Result(True, f"would create {args.parent}/{args.name}")
        target.mkdir(parents=True)
        return Result(True, f"created {args.parent}/{args.name}")

    def do_rename(self, args: RenameArgs, dry_run: bool = False) -> Result:
        src = files.expand(args.path)
        if "/" in args.new_name:
            return Result(False, "the new name can't contain /")
        if not src.exists():
            return Result(False, f"nothing at {args.path}")
        dest = src.with_name(args.new_name)
        if dest.exists():
            return Result(False, f"{args.new_name} already exists there")
        if dry_run:
            return Result(True, f"would rename {src.name} to {args.new_name}")
        plan = [(src, dest)]
        undo_file = files.apply_moves(plan)
        return Result(True, f"renamed {src.name} to {args.new_name} (undo: {undo_file.name})")

    def _move_plan(self, args: MoveArgs) -> list:
        return files.move_plan(
            files.matches(files.expand(args.folder), args.match), files.expand(args.destination)
        )

    def do_move(self, args: MoveArgs, dry_run: bool = False) -> Result:
        plan = self._move_plan(args)
        if dry_run or not plan:
            return Result(True, files.describe(plan), [str(s) for s, _ in plan])
        undo_file = files.apply_moves(plan)
        return Result(True, f"moved {len(plan)} file(s); `ennung undo` reverses ({undo_file.name})")

    def do_tidy(self, args: FolderArgs, dry_run: bool = False) -> Result:
        plan = files.tidy_plan(files.expand(args.folder))
        if dry_run or not plan:
            return Result(True, files.describe(plan), [str(s) for s, _ in plan])
        undo_file = files.apply_moves(plan)
        return Result(
            True, f"tidied {len(plan)} file(s); `ennung undo` reverses ({undo_file.name})"
        )

    def do_trash(self, args: MatchArgs, dry_run: bool = False) -> Result:
        targets = files.matches(files.expand(args.folder), args.match)
        if not targets:
            return Result(True, "no matching files")
        if dry_run:
            listing = "\n".join(f"  {p.name}" for p in targets[:15])
            more = f"\n  … and {len(targets) - 15} more" if len(targets) > 15 else ""
            return Result(True, f"{len(targets)} file(s) to Trash:\n{listing}{more}")
        n = osascript.run(_TRASH, *[str(p) for p in targets], timeout=60)
        return Result(True, f"moved {n} file(s) to the Trash (Finder > Put Back restores them)")

    def affected_count(self, tool: str, args: BaseModel) -> int | None:
        try:
            if tool == "finder.tidy":
                return len(files.tidy_plan(files.expand(args.folder)))
            if tool in ("finder.move", "finder.trash"):
                return len(files.matches(files.expand(args.folder), args.match))
        except (FileNotFoundError, OSError):
            return None
        return None

    def state(self) -> str:
        try:
            front = osascript.run(_FRONT_WINDOW, timeout=3)
        except osascript.ScriptError:
            return ""
        return f"Finder front window: {front}" if front else ""
