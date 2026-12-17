"""Apple Notes through AppleScript: create, search, read, append, open.

Note text is written by the user or pasted from elsewhere, so anything read back is marked
untrusted and never goes to the model as instructions (safety rule 6).
"""

from __future__ import annotations

import html
from typing import ClassVar

from pydantic import BaseModel, Field

from ennung.adapters.base import Adapter, Result, ToolSpec
from ennung.control import osascript
from ennung.safety.levels import Severity


class CreateArgs(BaseModel):
    title: str = Field(min_length=1, description="Note title")
    body: str = Field(default="", description="Note text, if any")
    folder: str = Field(default="", description="Notes folder; empty means the default folder")


class QueryArgs(BaseModel):
    query: str = Field(min_length=1, description="Words to look for in note titles")


class TitleArgs(BaseModel):
    title: str = Field(min_length=1, description="Title of an existing note")


class AppendArgs(BaseModel):
    title: str = Field(min_length=1, description="Title of an existing note")
    text: str = Field(min_length=1, description="Text to add at the end")


_CREATE = """
on run argv
    set t to item 1 of argv
    set b to item 2 of argv
    set f to item 3 of argv
    tell application "Notes"
        if f is "" then
            set n to make new note with properties {name:t, body:b}
        else
            set n to make new note at folder f with properties {name:t, body:b}
        end if
        return name of n
    end tell
end run
"""

_SEARCH = """
on run argv
    set q to item 1 of argv
    tell application "Notes"
        set found to name of (notes whose name contains q)
    end tell
    set AppleScript's text item delimiters to linefeed
    return found as text
end run
"""

_READ = """
on run argv
    tell application "Notes"
        set found to (notes whose name is (item 1 of argv))
        if (count of found) is 0 then return "<<ENNUNG_MISSING>>"
        return plaintext of item 1 of found
    end tell
end run
"""

_APPEND = """
on run argv
    tell application "Notes"
        set found to (notes whose name is (item 1 of argv))
        if (count of found) is 0 then return "missing"
        set n to item 1 of found
        set body of n to (body of n) & (item 2 of argv)
        return "ok"
    end tell
end run
"""

_SHOW = """
on run argv
    tell application "Notes"
        set found to (notes whose name is (item 1 of argv))
        if (count of found) is 0 then return "missing"
        show item 1 of found
        activate
        return "ok"
    end tell
end run
"""


def to_html(text: str) -> str:
    """Notes stores HTML; escape the text and keep line breaks."""
    return "".join(f"<div>{html.escape(line) or '<br>'}</div>" for line in text.splitlines())


class NotesAdapter(Adapter):
    name: ClassVar[str] = "notes"
    bundle_id: ClassVar[str] = "com.apple.Notes"
    tools: ClassVar[list[ToolSpec]] = [
        ToolSpec("notes.create", "Create a new note.", CreateArgs, Severity.CREATE),
        ToolSpec("notes.search", "Find notes by title.", QueryArgs, Severity.LOOK),
        ToolSpec(
            "notes.read", "Read a note's text.", TitleArgs, Severity.LOOK, reads_untrusted=True
        ),
        ToolSpec("notes.append", "Add text to the end of a note.", AppendArgs, Severity.EDIT),
        ToolSpec("notes.open", "Show a note in the Notes app.", TitleArgs, Severity.LOOK),
    ]

    def do_create(self, args: CreateArgs, dry_run: bool = False) -> Result:
        where = f" in {args.folder}" if args.folder else ""
        if dry_run:
            return Result(True, f'would create note "{args.title}"{where}')
        body = f"<h1>{html.escape(args.title)}</h1>" + (to_html(args.body) if args.body else "")
        osascript.run(_CREATE, args.title, body, args.folder)
        return Result(True, f'created note "{args.title}"{where}')

    def do_search(self, args: QueryArgs, dry_run: bool = False) -> Result:
        out = osascript.run(_SEARCH, args.query)
        names = [n for n in out.splitlines() if n]
        if not names:
            return Result(True, f'no notes with "{args.query}" in the title', [])
        return Result(True, f"{len(names)} note(s): " + "; ".join(names[:10]), names, True)

    def do_read(self, args: TitleArgs, dry_run: bool = False) -> Result:
        text = osascript.run(_READ, args.title)
        if text == "<<ENNUNG_MISSING>>":
            return Result(False, f'no note called "{args.title}"')
        return Result(True, text[:2000], text, untrusted=True)

    def do_append(self, args: AppendArgs, dry_run: bool = False) -> Result:
        if dry_run:
            return Result(True, f'would add to "{args.title}": {args.text[:80]}')
        if osascript.run(_APPEND, args.title, to_html(args.text)) == "missing":
            return Result(False, f'no note called "{args.title}"')
        return Result(True, f'added to "{args.title}"')

    def do_open(self, args: TitleArgs, dry_run: bool = False) -> Result:
        if dry_run:
            return Result(True, f'would show "{args.title}"')
        if osascript.run(_SHOW, args.title) == "missing":
            return Result(False, f'no note called "{args.title}"')
        return Result(True, f'showing "{args.title}"')
