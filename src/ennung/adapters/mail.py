"""Apple Mail through AppleScript: list, read, draft, reply and send.

Drafting opens a compose window and never sends. Sending always waits for approval: either
`mail.send` with every field spelled out, or `mail.send_draft` for the one compose window that
is open. Email text is written by strangers, so anything read back is marked untrusted.
"""

from __future__ import annotations

import time
from typing import ClassVar

from pydantic import BaseModel, Field

from ennung.adapters.base import Adapter, NoArgs, Result, ToolSpec
from ennung.control import keys, osascript
from ennung.safety.levels import Severity


class ComposeArgs(BaseModel):
    to: list[str] = Field(default_factory=list, description="Email addresses")
    subject: str = ""
    body: str = ""
    cc: list[str] = Field(default_factory=list, description="Email addresses to copy")


class SendArgs(ComposeArgs):
    to: list[str] = Field(min_length=1, description="Email addresses")


class CountArgs(BaseModel):
    count: int = Field(default=10, ge=1, le=50, description="How many of the newest emails")


class IndexArgs(BaseModel):
    index: int = Field(default=1, ge=1, le=200, description="1 is the newest email in the inbox")


class MailReplyArgs(BaseModel):
    index: int = Field(default=1, ge=1, le=200, description="1 is the newest email in the inbox")
    body: str = Field(min_length=1, description="The reply text")


class SearchArgs(BaseModel):
    query: str = Field(min_length=1, description="Words from the sender or subject")


_COMPOSE = """
on run argv
    set toText to item 1 of argv
    set ccText to item 2 of argv
    set s to item 3 of argv
    set b to item 4 of argv
    set doSend to (item 5 of argv) is "send"
    set AppleScript's text item delimiters to linefeed
    set toList to text items of toText
    set ccList to text items of ccText
    set AppleScript's text item delimiters to ""
    tell application "Mail"
        set m to make new outgoing message with properties {subject:s, content:b, visible:(not doSend)}
        tell m
            repeat with a in toList
                if (a as text) is not "" then make new to recipient at end of to recipients with properties {address:(a as text)}
            end repeat
            repeat with a in ccList
                if (a as text) is not "" then make new cc recipient at end of cc recipients with properties {address:(a as text)}
            end repeat
        end tell
        if doSend then
            send m
        else
            activate
        end if
    end tell
    return "ok"
end run
"""  # noqa: E501

_LIST = """
on run argv
    set n to (item 1 of argv) as integer
    set out to ""
    tell application "Mail"
        set c to count of messages of inbox
        if c < n then set n to c
        repeat with i from 1 to n
            set m to message i of inbox
            set out to out & i & tab & (sender of m) & tab & (subject of m) & tab & ((date received of m) as string) & linefeed
        end repeat
    end tell
    return out
end run
"""  # noqa: E501

_READ = """
on run argv
    set i to (item 1 of argv) as integer
    tell application "Mail"
        if (count of messages of inbox) < i then return "<<ENNUNG_MISSING>>"
        set m to message i of inbox
        return "From: " & (sender of m) & linefeed & "Subject: " & (subject of m) & linefeed & "Date: " & ((date received of m) as string) & linefeed & linefeed & (content of m)
    end tell
end run
"""  # noqa: E501

_SEARCH = """
on run argv
    set q to item 1 of argv
    set out to ""
    tell application "Mail"
        set hits to (messages of inbox whose subject contains q or sender contains q)
        set n to count of hits
        if n > 10 then set n to 10
        repeat with i from 1 to n
            set m to item i of hits
            set out to out & (sender of m) & tab & (subject of m) & linefeed
        end repeat
    end tell
    return out
end run
"""

_REPLY = """
on run argv
    set i to (item 1 of argv) as integer
    tell application "Mail"
        if (count of messages of inbox) < i then return "<<ENNUNG_MISSING>>"
        set m to message i of inbox
        reply m with opening window
        activate
        return subject of m
    end tell
end run
"""

_DRAFTS = """
set out to ""
tell application "Mail"
    repeat with m in outgoing messages
        set addrs to ""
        repeat with r in to recipients of m
            set addrs to addrs & (address of r) & ", "
        end repeat
        set out to out & addrs & tab & (subject of m) & linefeed
    end repeat
end tell
return out
"""


_SEND_DRAFT = """
tell application "Mail"
    if (count of outgoing messages) is not 1 then error "expected exactly one open draft"
    send (item 1 of outgoing messages)
end tell
return "ok"
"""


def lines_to_argv(addresses: list[str]) -> str:
    return "\n".join(a.strip() for a in addresses if a.strip())


def parse_drafts(text: str) -> list[tuple[str, str]]:
    out = []
    for line in text.splitlines():
        if line.strip():
            to, _, subject = line.partition("\t")
            out.append((to.strip().rstrip(","), subject))
    return out


class MailAdapter(Adapter):
    name: ClassVar[str] = "mail"
    bundle_id: ClassVar[str] = "com.apple.mail"
    tools: ClassVar[list[ToolSpec]] = [
        ToolSpec(
            "mail.list", "List the newest emails in the Mail inbox.", CountArgs, Severity.LOOK
        ),
        ToolSpec(
            "mail.read",
            "Read an email from the Mail inbox.",
            IndexArgs,
            Severity.LOOK,
            reads_untrusted=True,
        ),
        ToolSpec(
            "mail.search",
            "Find emails in the inbox by sender or subject.",
            SearchArgs,
            Severity.LOOK,
        ),
        ToolSpec(
            "mail.compose", "Open a new Mail draft. Never sends.", ComposeArgs, Severity.CREATE
        ),
        ToolSpec(
            "mail.reply",
            "Open a reply to an inbox email with this text. Never sends.",
            MailReplyArgs,
            Severity.CREATE,
        ),
        ToolSpec(
            "mail.send",
            "Write and send an email from Mail.",
            SendArgs,
            Severity.OUTWARD,
            kind="send",
        ),
        ToolSpec(
            "mail.send_draft",
            "Send the one Mail draft that is open.",
            NoArgs,
            Severity.OUTWARD,
            kind="send",
        ),
    ]

    def do_list(self, args: CountArgs, dry_run: bool = False) -> Result:
        rows = [r.split("\t") for r in osascript.run(_LIST, str(args.count)).splitlines() if r]
        if not rows:
            return Result(True, "the inbox is empty", [])
        lines = [f"{r[0]}. {r[1]}: {r[2]}" for r in rows if len(r) >= 3]
        return Result(True, "\n".join(lines), lines, untrusted=True)

    def do_read(self, args: IndexArgs, dry_run: bool = False) -> Result:
        text = osascript.run(_READ, str(args.index))
        if text == "<<ENNUNG_MISSING>>":
            return Result(False, f"the inbox has fewer than {args.index} emails")
        return Result(True, text[:2000], text, untrusted=True)

    def do_search(self, args: SearchArgs, dry_run: bool = False) -> Result:
        rows = [
            r.replace("\t", ": ")
            for r in osascript.run(_SEARCH, args.query, timeout=60).splitlines()
            if r
        ]
        if not rows:
            return Result(True, f'no inbox emails match "{args.query}"', [])
        return Result(True, "\n".join(rows), rows, untrusted=True)

    def _compose(self, args: ComposeArgs, send: bool) -> None:
        osascript.run(
            _COMPOSE, lines_to_argv(args.to), lines_to_argv(args.cc), args.subject, args.body,
            "send" if send else "draft",
        )  # fmt: skip

    def do_compose(self, args: ComposeArgs, dry_run: bool = False) -> Result:
        to = ", ".join(args.to) or "nobody yet"
        if dry_run:
            return Result(True, f'would open a Mail draft to {to}: "{args.subject}"')
        self._compose(args, send=False)
        return Result(True, f"Mail draft to {to} is open; it is not sent")

    def do_reply(self, args: MailReplyArgs, dry_run: bool = False) -> Result:
        if dry_run:
            return Result(True, f"would reply to inbox email {args.index}: {args.body[:120]}")
        subject = osascript.run(_REPLY, str(args.index))
        if subject == "<<ENNUNG_MISSING>>":
            return Result(False, f"the inbox has fewer than {args.index} emails")
        time.sleep(1.0)  # let the reply window open; the cursor starts above the quoted text
        keys.type_text(args.body, app="Mail")
        return Result(True, f'reply to "{subject}" drafted in Mail; it is not sent')

    def do_send(self, args: SendArgs, dry_run: bool = False) -> Result:
        cc = f"\n  cc: {', '.join(args.cc)}" if args.cc else ""
        summary = (
            f"to: {', '.join(args.to)}{cc}\n  subject: {args.subject}\n  text: {args.body[:300]}"
        )
        if dry_run:
            return Result(True, f"send this email from Mail\n  {summary}")
        self._compose(args, send=True)
        return Result(True, f"sent from Mail to {', '.join(args.to)}")

    def do_send_draft(self, args: NoArgs, dry_run: bool = False) -> Result:
        drafts = parse_drafts(osascript.run(_DRAFTS))
        if not drafts:
            return Result(False, "no Mail draft is open")
        if len(drafts) > 1:
            return Result(
                False, f"{len(drafts)} Mail drafts are open; close the others or send it yourself"
            )
        to, subject = drafts[0]
        if dry_run:
            return Result(
                True, f"send this Mail draft\n  to: {to or '(no recipients)'}\n  subject: {subject}"
            )
        if not to:
            return Result(False, "the Mail draft has no recipients, so nothing was sent")
        osascript.run(_SEND_DRAFT)  # not Shift-Cmd-D: in a viewer window that is Send Again
        return Result(True, f'sent the Mail draft "{subject}" to {to}')
