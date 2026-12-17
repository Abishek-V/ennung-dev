"""Google Chrome: tabs and links through AppleScript, page reading and clicks through JavaScript.

Page control needs Chrome's View > Developer > Allow JavaScript from Apple Events (off by
default; `ennung doctor` will check it on day 6). The debugging port is not used: Chrome 136+
ignores it on the default profile. Page text is written by strangers, so whatever is read
back is marked untrusted, and a click is rated by the words on the button.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import ClassVar
from urllib.parse import quote_plus, urlsplit

from pydantic import BaseModel, Field

from ennung.adapters.base import Adapter, NoArgs, Result, ToolSpec
from ennung.control import osascript
from ennung.safety.levels import Severity

SANDBOX = Path.home() / "EnNunG-Sandbox"
PAGE_TEXT_LIMIT = 6000


class UrlArgs(BaseModel):
    url: str = Field(min_length=1, description="Web address, such as github.com or https://…")


class QueryArgs(BaseModel):
    query: str = Field(min_length=1, description="What to search the web for")


class TabArgs(BaseModel):
    match: str = Field(min_length=1, description="Words from the tab's title or address")


class CloseArgs(BaseModel):
    match: str = Field(
        default="", description="Words from the tab's title or address; empty means the current tab"
    )


class NavArgs(BaseModel):
    action: str = Field(pattern="^(back|forward|reload)$", description="back, forward or reload")


class ClickArgs(BaseModel):
    label: str = Field(min_length=1, description="The visible text of the link or button")


def normalise_url(url: str) -> str:
    """Add https:// to bare addresses; allow only web pages and files in the sandbox."""
    url = url.strip()
    if " dot " in url:  # what Parakeet hears for "github dot com"
        url = url.replace(" dot ", ".")
    if url.startswith(("~", "/")):  # a local file path
        url = Path(url).expanduser().resolve().as_uri()
    if "://" not in url and not url.startswith(("file:", "javascript:", "data:", "chrome:")):
        url = "https://" + url.lstrip("/")
    parts = urlsplit(url)
    if parts.scheme in ("http", "https") and parts.netloc:
        return url
    if parts.scheme == "file":
        path = Path(parts.path).resolve()
        if path == SANDBOX.resolve() or SANDBOX.resolve() in path.parents:
            return url
        raise ValueError("EnNunG only opens local files from ~/EnNunG-Sandbox in Chrome")
    raise ValueError(f"EnNunG only opens web pages (http or https), not {parts.scheme or url}:")


_OPEN = """
on run argv
    tell application "Google Chrome"
        activate
        if (count of windows) is 0 then make new window
        tell front window to make new tab with properties {URL:(item 1 of argv)}
    end tell
    return "ok"
end run
"""

_TABS = """
set out to ""
tell application "Google Chrome"
    set wi to 0
    repeat with w in windows
        set wi to wi + 1
        set ti to 0
        repeat with t in tabs of w
            set ti to ti + 1
            set out to out & wi & tab & ti & tab & (title of t) & tab & (URL of t) & linefeed
        end repeat
    end repeat
end tell
return out
"""

_FOCUS = """
on run argv
    set wi to (item 1 of argv) as integer
    set ti to (item 2 of argv) as integer
    tell application "Google Chrome"
        set active tab index of window wi to ti
        set index of window wi to 1
        activate
    end tell
    return "ok"
end run
"""

_CLOSE = """
on run argv
    set wi to (item 1 of argv) as integer
    set ti to (item 2 of argv) as integer
    tell application "Google Chrome" to close tab ti of window wi
    return "ok"
end run
"""

_CLOSE_FRONT = """
tell application "Google Chrome"
    if (count of windows) is 0 then return "<<ENNUNG_NO_WINDOW>>"
    set t to active tab of front window
    set n to title of t
    close t
    return n
end tell
"""

_FRONT = """
tell application "Google Chrome"
    if (count of windows) is 0 then return ""
    tell active tab of front window to return (title) & tab & (URL)
end tell
"""

_NAV = """
on run argv
    set a to item 1 of argv
    tell application "Google Chrome"
        tell active tab of front window
            if a is "back" then go back
            if a is "forward" then go forward
            if a is "reload" then reload
        end tell
    end tell
    return "ok"
end run
"""

_JS = """
on run argv
    tell application "Google Chrome"
        if (count of windows) is 0 then return "<<ENNUNG_NO_WINDOW>>"
        tell active tab of front window to return (execute javascript (item 1 of argv)) as text
    end tell
end run
"""

READ_PAGE_JS = (
    "(function(){return document.title + '\\n' + location.href + '\\n\\n' + "
    f"(document.body ? document.body.innerText : '').slice(0, {PAGE_TEXT_LIMIT});}})()"
)

# Find a visible link or button by its text (exact match first, then contains) and click it.
CLICK_JS = """(function(label){
  label = label.trim().toLowerCase();
  var sel = 'a,button,[role=button],[role=link],[role=menuitem],' +
            'input[type=submit],input[type=button]';
  var els = Array.prototype.slice.call(document.querySelectorAll(sel)).filter(function(e){
    var r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0;
  });
  function text(e){
    return (e.innerText || e.value || e.getAttribute('aria-label') ||
            e.getAttribute('data-tooltip') || '').trim();
  }
  var hit = els.find(function(e){ return text(e).toLowerCase() === label; }) ||
            els.find(function(e){ return text(e).toLowerCase().indexOf(label) === 0; }) ||
            els.find(function(e){ return text(e).toLowerCase().indexOf(label) >= 0; });
  if (!hit) return '<<ENNUNG_MISSING>>';
  hit.click();
  return text(hit).slice(0, 80);
})(%s)"""


def run_js(script: str) -> str:
    out = osascript.run(_JS, script, timeout=15)
    if out == "<<ENNUNG_NO_WINDOW>>":
        raise RuntimeError("Chrome has no window open")
    return out


def open_url(url: str) -> None:
    osascript.run(_OPEN, url)


def parse_tabs(text: str) -> list[tuple[int, int, str, str]]:
    tabs = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) >= 4:
            tabs.append((int(parts[0]), int(parts[1]), parts[2], "\t".join(parts[3:])))
    return tabs


def find_tab(tabs: list[tuple[int, int, str, str]], match: str):
    words = match.lower().split()
    for tab in tabs:
        hay = f"{tab[2]} {tab[3]}".lower()
        if all(w in hay for w in words):
            return tab
    return None


class ChromeAdapter(Adapter):
    name: ClassVar[str] = "chrome"
    bundle_id: ClassVar[str] = "com.google.Chrome"
    tools: ClassVar[list[ToolSpec]] = [
        ToolSpec(
            "chrome.open_url", "Open a web address in a new Chrome tab.", UrlArgs, Severity.CREATE
        ),
        ToolSpec(
            "chrome.search", "Search the web in a new Chrome tab.", QueryArgs, Severity.CREATE
        ),
        ToolSpec("chrome.list_tabs", "List the open Chrome tabs.", NoArgs, Severity.LOOK),
        ToolSpec("chrome.switch_tab", "Bring a Chrome tab to the front.", TabArgs, Severity.LOOK),
        ToolSpec("chrome.close_tab", "Close a Chrome tab.", CloseArgs, Severity.EDIT),
        ToolSpec(
            "chrome.navigate", "Go back, forward or reload the current tab.", NavArgs, Severity.LOOK
        ),
        ToolSpec(
            "chrome.read_page",
            "Read the text of the current page.",
            NoArgs,
            Severity.LOOK,
            reads_untrusted=True,
        ),
        ToolSpec(
            "chrome.click",
            "Click a link or button on the current page by its text.",
            ClickArgs,
            Severity.EDIT,
            kind="click",
        ),
    ]

    def do_open_url(self, args: UrlArgs, dry_run: bool = False) -> Result:
        url = normalise_url(args.url)
        if dry_run:
            return Result(True, f"would open {url} in a new tab")
        open_url(url)
        return Result(True, f"opened {url}")

    def do_search(self, args: QueryArgs, dry_run: bool = False) -> Result:
        url = "https://www.google.com/search?q=" + quote_plus(args.query)
        if dry_run:
            return Result(True, f'would search the web for "{args.query}"')
        open_url(url)
        return Result(True, f'searching for "{args.query}"')

    def do_list_tabs(self, args: NoArgs, dry_run: bool = False) -> Result:
        tabs = parse_tabs(osascript.run(_TABS))
        if not tabs:
            return Result(True, "no tabs open", [])
        lines = [f"{title} ({url})" for _, _, title, url in tabs[:20]]
        return Result(True, f"{len(tabs)} tab(s):\n" + "\n".join(lines), lines, untrusted=True)

    def do_switch_tab(self, args: TabArgs, dry_run: bool = False) -> Result:
        tab = find_tab(parse_tabs(osascript.run(_TABS)), args.match)
        if tab is None:
            return Result(False, f'no tab matching "{args.match}"')
        if dry_run:
            return Result(True, f"would switch to {tab[2]}")
        osascript.run(_FOCUS, str(tab[0]), str(tab[1]))
        return Result(True, f"switched to {tab[2]}")

    def do_close_tab(self, args: CloseArgs, dry_run: bool = False) -> Result:
        if not args.match:
            if dry_run:
                return Result(True, "would close the current Chrome tab")
            title = osascript.run(_CLOSE_FRONT)
            if title == "<<ENNUNG_NO_WINDOW>>":
                return Result(False, "Chrome has no window open")
            return Result(True, f"closed {title}")
        tab = find_tab(parse_tabs(osascript.run(_TABS)), args.match)
        if tab is None:
            return Result(False, f'no tab matching "{args.match}"')
        if dry_run:
            return Result(True, f"would close {tab[2]}")
        osascript.run(_CLOSE, str(tab[0]), str(tab[1]))
        return Result(True, f"closed {tab[2]}")

    def do_navigate(self, args: NavArgs, dry_run: bool = False) -> Result:
        if dry_run:
            return Result(True, f"would {args.action} the current tab")
        osascript.run(_NAV, args.action)
        return Result(True, {"back": "went back", "forward": "went forward"}.get(
            args.action, "reloaded"))  # fmt: skip

    def do_read_page(self, args: NoArgs, dry_run: bool = False) -> Result:
        text = run_js(READ_PAGE_JS)
        return Result(True, text[:2000], text, untrusted=True)

    def do_click(self, args: ClickArgs, dry_run: bool = False) -> Result:
        if dry_run:
            return Result(True, f'would click "{args.label}" on the current Chrome page')
        out = run_js(CLICK_JS % json.dumps(args.label))
        if out == "<<ENNUNG_MISSING>>":
            return Result(False, f'no link or button called "{args.label}" on this page')
        return Result(True, f'clicked "{out}"')

    def state(self) -> str:
        try:
            front = osascript.run(_FRONT, timeout=3)
        except osascript.ScriptError:
            return ""
        if not front:
            return ""
        title, _, url = front.partition("\t")
        return f"Chrome front tab: {title} ({url})"
