"""Keyboard shortcuts and typing, sent through System Events.

Used where an app has no scripting for a step: VS Code's command palette, Gmail's site
shortcuts, Chrome's Cmd+Enter. Needs Accessibility and Automation > System Events for the
terminal app. Text and key names go in as argv, never pasted into the script.
"""

from __future__ import annotations

from ennung.control import osascript

MODIFIERS = {
    "cmd": "command down",
    "command": "command down",
    "shift": "shift down",
    "option": "option down",
    "alt": "option down",
    "ctrl": "control down",
    "control": "control down",
}

# Named keys to macOS key codes (System Events `key code`).
KEY_CODES = {
    "return": 36, "enter": 36, "tab": 48, "space": 49, "delete": 51, "escape": 53, "esc": 53,
    "left": 123, "right": 124, "down": 125, "up": 126,
}  # fmt: skip

_PRESS = """
on run argv
    set appName to item 1 of argv
    set k to item 2 of argv
    set isCode to (item 3 of argv) is "code"
    set mods to {}
    repeat with i from 4 to count of argv
        set m to item i of argv
        if m is "command down" then set end of mods to command down
        if m is "shift down" then set end of mods to shift down
        if m is "option down" then set end of mods to option down
        if m is "control down" then set end of mods to control down
    end repeat
    if appName is not "" then
        tell application appName to activate
        delay 0.2
    end if
    tell application "System Events"
        if isCode then
            key code (k as integer) using mods
        else
            keystroke k using mods
        end if
    end tell
    return "ok"
end run
"""

_TYPE = """
on run argv
    set appName to item 1 of argv
    if appName is not "" then
        tell application appName to activate
        delay 0.2
    end if
    tell application "System Events" to keystroke (item 2 of argv)
    return "ok"
end run
"""


def parse_combo(combo: str) -> tuple[str, bool, list[str]]:
    """Split a shortcut into (key, is_key_code, modifiers).

    "cmd+shift+p" -> ("p", False, ["command down", "shift down"]); "return" -> ("36", True, []).
    """
    parts = [p.strip().lower() for p in combo.replace(" ", "").split("+") if p.strip()]
    if not parts:
        raise ValueError("empty key combination")
    *mods, key = parts
    try:
        flags = [MODIFIERS[m] for m in mods]
    except KeyError as e:
        raise ValueError(f"unknown modifier {e.args[0]!r} in {combo!r}") from None
    if key in KEY_CODES:
        return str(KEY_CODES[key]), True, flags
    if len(key) != 1:
        raise ValueError(f"unknown key {key!r} in {combo!r}")
    return key, False, flags


def press(combo: str, app: str = "") -> None:
    """Press a shortcut such as "cmd+shift+p", bringing `app` to the front first."""
    key, is_code, flags = parse_combo(combo)
    osascript.run(_PRESS, app, key, "code" if is_code else "char", *flags)


def type_text(text: str, app: str = "") -> None:
    osascript.run(_TYPE, app, text, timeout=60)
