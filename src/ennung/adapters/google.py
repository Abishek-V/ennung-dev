"""Gmail and Google Docs, riding on the Chrome adapter.

Compose, search and new documents use plain URLs, so they work without page control. Reading
an email, replying and sending use JavaScript in the Gmail tab (Chrome's "Allow JavaScript
from Apple Events" must be on, and Gmail must be in English for the button names). Send
always waits for approval, and only ever clicks Send in a tab that is really Gmail.
"""

from __future__ import annotations

import json
import time
from typing import ClassVar
from urllib.parse import quote, urlencode

from pydantic import BaseModel, Field

from ennung.adapters.base import Adapter, NoArgs, Result, ToolSpec
from ennung.adapters.chrome import _FRONT, open_url, run_js
from ennung.control import osascript
from ennung.safety.levels import Severity

GMAIL = "https://mail.google.com/mail/u/0/"
VIEWS = ("inbox", "starred", "snoozed", "sent", "drafts", "all", "spam", "trash")
NEW_DOC = {"doc": "https://docs.new", "sheet": "https://sheets.new",
           "slides": "https://slides.new", "form": "https://forms.new"}  # fmt: skip


class ViewArgs(BaseModel):
    view: str = Field(default="inbox", description="inbox, starred, snoozed, sent, drafts or all")


class SearchArgs(BaseModel):
    query: str = Field(min_length=1, description="Gmail search, such as from:priya invoice")


class ComposeArgs(BaseModel):
    to: str = Field(default="", description="Email addresses, separated by commas")
    subject: str = ""
    body: str = ""
    cc: str = Field(default="", description="Email addresses to copy, separated by commas")


class ReplyArgs(BaseModel):
    body: str = Field(min_length=1, description="The reply text")


class NewDocArgs(BaseModel):
    kind: str = Field(default="doc", pattern="^(doc|sheet|slides|form)$")


class FindDocArgs(BaseModel):
    query: str = Field(min_length=1, description="Words from the document's name")


def compose_url(to: str = "", subject: str = "", body: str = "", cc: str = "") -> str:
    params = {"view": "cm", "fs": "1", "to": to, "cc": cc, "su": subject, "body": body}
    return "https://mail.google.com/mail/?" + urlencode(
        {k: v for k, v in params.items() if v}, quote_via=quote
    )


def split_addresses(text: str) -> list[str]:
    return [a.strip() for a in text.replace(";", ",").split(",") if a.strip()]


_LAST_BODY = (
    "Array.prototype.slice.call(document.querySelectorAll("
    '\'div[aria-label="Message Body"][contenteditable="true"]\')).pop()'
)

OPEN_LATEST_JS = """(function(){
  var row = document.querySelector('tr.zA');
  if (!row) return '<<ENNUNG_MISSING>>';
  row.click();
  return (row.innerText || '').split('\\n').slice(0, 3).join(' | ').slice(0, 160);
})()"""

READ_JS = """(function(){
  var subject = (document.querySelector('h2.hP') || {}).innerText || '';
  var senders = document.querySelectorAll('span.gD');
  var from = senders.length ? senders[senders.length - 1].getAttribute('email') : '';
  var bodies = document.querySelectorAll('div.a3s');
  if (!bodies.length) return '<<ENNUNG_MISSING>>';
  var body = bodies[bodies.length - 1].innerText;
  return 'From: ' + from + '\\nSubject: ' + subject + '\\n\\n' +
         body.slice(0, 6000);
})()"""

REPLY_JS = """(function(){
  var b = document.querySelector(
    '[role=button][data-tooltip="Reply"],[role=button][aria-label="Reply"]');
  if (!b) return '<<ENNUNG_MISSING>>';
  b.click();
  return 'ok';
})()"""

TYPE_BODY_JS = """(function(text){
  var box = __BOX__;
  if (!box) return '<<ENNUNG_MISSING>>';
  box.focus();
  document.execCommand('insertText', false, text);
  return 'ok';
})(%s)""".replace("__BOX__", _LAST_BODY)

DRAFT_JS = """(function(){
  var box = __BOX__;
  if (!box) return '<<ENNUNG_MISSING>>';
  var scope = box.closest('form') || box.closest('[role=dialog]') ||
              box.closest('table') || document;
  var to = Array.prototype.slice.call(scope.querySelectorAll('[email]')).map(function(e){
    return e.getAttribute('email'); });
  var subject = (scope.querySelector('input[name=subjectbox]') || {}).value || '';
  return JSON.stringify({to: to, subject: subject, body: box.innerText.slice(0, 300)});
})()""".replace("__BOX__", _LAST_BODY)

SEND_JS = """(function(){
  var buttons = Array.prototype.slice.call(document.querySelectorAll('div[role=button]'));
  var b = buttons.find(function(e){
    return /^Send\\b/.test(e.getAttribute('data-tooltip') || e.getAttribute('aria-label') || '');
  });
  if (!b) return '<<ENNUNG_MISSING>>';
  b.click();
  return 'ok';
})()"""


def gmail_in_front() -> bool:
    front = osascript.run(_FRONT)
    url = front.partition("\t")[2]
    return url.startswith("https://mail.google.com/")


def describe_draft(raw: str) -> str:
    if raw == "<<ENNUNG_MISSING>>":
        return "no open Gmail draft"
    d = json.loads(raw)
    to = ", ".join(d.get("to") or []) or "(no recipients)"
    subject, body = d.get("subject", ""), d.get("body", "")
    return f"send this Gmail draft\n  to: {to}\n  subject: {subject}\n  text: {body}"


class GmailAdapter(Adapter):
    name: ClassVar[str] = "gmail"
    bundle_id: ClassVar[str] = "com.google.Chrome"
    tools: ClassVar[list[ToolSpec]] = [
        ToolSpec(
            "gmail.open", "Open Gmail in Chrome (inbox or another view).", ViewArgs, Severity.LOOK
        ),
        ToolSpec("gmail.search", "Search Gmail.", SearchArgs, Severity.LOOK),
        ToolSpec(
            "gmail.compose", "Start a new Gmail draft. Never sends.", ComposeArgs, Severity.CREATE
        ),
        ToolSpec(
            "gmail.open_latest", "Open the newest email in the Gmail inbox.", NoArgs, Severity.LOOK
        ),
        ToolSpec(
            "gmail.read",
            "Read the email open in Gmail.",
            NoArgs,
            Severity.LOOK,
            reads_untrusted=True,
        ),
        ToolSpec(
            "gmail.reply",
            "Start a reply to the open email with this text. Never sends.",
            ReplyArgs,
            Severity.CREATE,
        ),
        ToolSpec("gmail.send", "Send the open Gmail draft.", NoArgs, Severity.OUTWARD, kind="send"),
    ]

    def do_open(self, args: ViewArgs, dry_run: bool = False) -> Result:
        view = args.view.lower().strip() or "inbox"
        if view not in VIEWS:
            return Result(False, f"Gmail has no {view} view; try one of {', '.join(VIEWS)}")
        if dry_run:
            return Result(True, f"would open Gmail ({view})")
        open_url(GMAIL + "#" + view)
        return Result(True, f"opened Gmail ({view})")

    def do_search(self, args: SearchArgs, dry_run: bool = False) -> Result:
        if dry_run:
            return Result(True, f'would search Gmail for "{args.query}"')
        open_url(GMAIL + "#search/" + quote(args.query, safe=""))
        return Result(True, f'searching Gmail for "{args.query}"')

    def do_compose(self, args: ComposeArgs, dry_run: bool = False) -> Result:
        to = ", ".join(split_addresses(args.to)) or "nobody yet"
        if dry_run:
            return Result(True, f'would start a Gmail draft to {to}: "{args.subject}"')
        open_url(compose_url(args.to, args.subject, args.body, args.cc))
        return Result(True, f"Gmail draft to {to} is open; it is not sent")

    def do_open_latest(self, args: NoArgs, dry_run: bool = False) -> Result:
        if dry_run:
            return Result(True, "would open the newest email in the inbox")
        if not gmail_in_front():
            return Result(False, 'Gmail isn\'t the front Chrome tab; say "open gmail" first')
        out = run_js(OPEN_LATEST_JS)
        if out == "<<ENNUNG_MISSING>>":
            return Result(False, "no emails listed; open the Gmail inbox first")
        return Result(True, f"opened: {out}", out, untrusted=True)

    def do_read(self, args: NoArgs, dry_run: bool = False) -> Result:
        if not gmail_in_front():
            return Result(False, "Gmail isn't the front Chrome tab")
        text = run_js(READ_JS)
        if text == "<<ENNUNG_MISSING>>":
            return Result(False, "no email is open in Gmail")
        return Result(True, text[:2000], text, untrusted=True)

    def do_reply(self, args: ReplyArgs, dry_run: bool = False) -> Result:
        if dry_run:
            return Result(True, f"would start a reply: {args.body[:120]}")
        if not gmail_in_front():
            return Result(False, "Gmail isn't the front Chrome tab")
        if run_js(REPLY_JS) == "<<ENNUNG_MISSING>>":
            return Result(False, "no Reply button: open an email first")
        time.sleep(1.5)  # the reply box takes a moment to appear
        if run_js(TYPE_BODY_JS % json.dumps(args.body)) == "<<ENNUNG_MISSING>>":
            return Result(False, "the reply box didn't open")
        return Result(True, "reply drafted in Gmail; it is not sent")

    def do_send(self, args: NoArgs, dry_run: bool = False) -> Result:
        if not gmail_in_front():
            return Result(False, "Gmail isn't the front Chrome tab, so nothing was sent")
        draft = run_js(DRAFT_JS)
        if draft == "<<ENNUNG_MISSING>>":
            return Result(False, "no open Gmail draft to send")
        if dry_run:
            return Result(True, describe_draft(draft))
        if run_js(SEND_JS) == "<<ENNUNG_MISSING>>":
            return Result(False, "couldn't find Gmail's Send button; nothing was sent")
        return Result(True, "sent the Gmail draft (Gmail shows Undo for a few seconds)")


class DocsAdapter(Adapter):
    name: ClassVar[str] = "docs"
    bundle_id: ClassVar[str] = "com.google.Chrome"
    tools: ClassVar[list[ToolSpec]] = [
        ToolSpec(
            "docs.new",
            "Create a new Google Doc, Sheet, Slides or Form.",
            NewDocArgs,
            Severity.CREATE,
        ),
        ToolSpec("docs.find", "Search Google Drive for a document.", FindDocArgs, Severity.LOOK),
    ]

    def do_new(self, args: NewDocArgs, dry_run: bool = False) -> Result:
        if dry_run:
            return Result(True, f"would create a new Google {args.kind}")
        open_url(NEW_DOC[args.kind])
        return Result(True, f"new Google {args.kind} is open")

    def do_find(self, args: FindDocArgs, dry_run: bool = False) -> Result:
        if dry_run:
            return Result(True, f'would search Google Drive for "{args.query}"')
        open_url("https://drive.google.com/drive/search?q=" + quote(args.query, safe=""))
        return Result(True, f'searching Google Drive for "{args.query}"')
