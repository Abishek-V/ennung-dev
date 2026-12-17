"""Fast path: common commands matched by rules, skipping the language model.

Whatever a rule produces still goes through validation and the safety gate like a model's
tool call. Rules only cover phrasings with one obvious meaning; anything else goes to the
model. Pure Python.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from ennung.brain.toolcall import ToolCall

FOLDERS = {
    "downloads": "~/Downloads",
    "desktop": "~/Desktop",
    "documents": "~/Documents",
    "home": "~",
    "applications": "/Applications",
    "pictures": "~/Pictures",
    "music": "~/Music",
    "movies": "~/Movies",
    "sandbox": "~/EnNunG-Sandbox",
}
_FOLDER = "|".join(FOLDERS)


def normalise(text: str) -> str:
    """Lowercase, drop the trailing full stop and filler Parakeet adds, squash spaces."""
    t = text.strip().lower()
    t = re.sub(r"[.!?]+$", "", t)
    t = re.sub(r"^(please|hey|ok|okay|can you|could you|ennung)[, ]+", "", t)
    t = re.sub(r"[, ]+please$", "", t)
    return " ".join(t.replace(",", " ").split())


Rule = tuple[re.Pattern[str], Callable[[re.Match[str]], ToolCall]]

RULES: list[Rule] = [
    (
        re.compile(rf"^(?:open|show|go to) (?:my |the )?(?P<f>{_FOLDER})(?: folder)?$"),
        lambda m: ToolCall(tool="finder.open", args={"path": FOLDERS[m["f"]]}),
    ),
    (
        re.compile(rf"^(?:tidy|clean) up (?:my |the )?(?P<f>{_FOLDER})(?: folder)?(?: by type)?$"),
        lambda m: ToolCall(tool="finder.tidy", args={"folder": FOLDERS[m["f"]]}),
    ),
    (
        re.compile(
            rf"^(?:tidy|clean|sort) (?:my |the )?(?P<f>{_FOLDER})(?: folder)?(?: by type)?$"
        ),
        lambda m: ToolCall(tool="finder.tidy", args={"folder": FOLDERS[m["f"]]}),
    ),
    (
        re.compile(r"^(?:create |make |start )?(?:a )?new note (?:called|titled|named) (?P<t>.+)$"),
        lambda m: ToolCall(tool="notes.create", args={"title": m["t"]}),
    ),
    (
        re.compile(
            r"^(?:what's|what is|show|list|read)(?: on)? (?:my )?(?:calendar|events|schedule)"
            r"(?: for| on)? (?P<d>today|tomorrow)$"
        ),
        lambda m: ToolCall(tool="calendar.list_events", args={"day": m["d"]}),
    ),
    (
        re.compile(r"^(?:what's|what is) on (?:my calendar )?(?P<d>today|tomorrow)$"),
        lambda m: ToolCall(tool="calendar.list_events", args={"day": m["d"]}),
    ),
    (
        re.compile(r"^(?:open|check|show|go to) (?:my )?(?:gmail|gmail inbox)$"),
        lambda m: ToolCall(tool="gmail.open", args={"view": "inbox"}),
    ),
    (
        re.compile(
            r"^(?:create |make |start |open )?(?:a )?new google (?P<k>doc|sheet|slides?|form)$"
        ),
        lambda m: ToolCall(
            tool="docs.new", args={"kind": "slides" if m["k"].startswith("slide") else m["k"]}
        ),
    ),
    (
        re.compile(r"^open (?:the )?(?:fake|test) (?:gmail|mail|email) page$"),
        lambda m: ToolCall(
            tool="chrome.open_url", args={"url": "~/EnNunG-Sandbox/web/fake-gmail.html"}
        ),
    ),
    (
        re.compile(r"^(?:search (?:google|the web) for|google search) (?P<q>.+)$"),
        lambda m: ToolCall(tool="chrome.search", args={"query": m["q"]}),
    ),
    (
        # A web address: open github.com, go to news dot ycombinator dot com
        re.compile(
            r"^(?:open|go to|visit) (?P<u>(?:https?://)?[a-z0-9-]+(?:(?:\.| dot )[a-z0-9-]+)*"
            r"(?:\.| dot )(?:com|org|net|io|dev|ai|app|co|in|uk|edu|gov)(?:/\S*)?)$"
        ),
        lambda m: ToolCall(tool="chrome.open_url", args={"url": m["u"].replace(" dot ", ".")}),
    ),
    (
        # An app name is one to three words with none of the words that start a longer ask.
        re.compile(
            r"^(?:open|launch|start|switch to) "
            r"(?!(?:.* )?(?:and|then|run|in|to|with|for|called|named|new|a|the|my|tab|window|file)"
            r"(?: |$))"
            r"(?P<app>[a-z][a-z0-9]*(?: [a-z0-9]+){0,2}?)(?: app)?$"
        ),
        lambda m: ToolCall(tool="app.open", args={"app": m["app"]}),
    ),
]


def match(text: str) -> ToolCall | None:
    t = normalise(text)
    for pattern, build in RULES:
        m = pattern.match(t)
        if m:
            return build(m)
    return None
