"""Open apps and find out which one is in front."""

from __future__ import annotations

import subprocess

# Spoken names to the app's real name, for names Parakeet hears differently.
ALIASES = {
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "vs code": "Visual Studio Code",
    "vscode": "Visual Studio Code",
    "visual studio code": "Visual Studio Code",
    "code": "Visual Studio Code",
    "mail": "Mail",
    "apple mail": "Mail",
    "notes": "Notes",
    "calendar": "Calendar",
    "finder": "Finder",
    "terminal": "Terminal",
    "settings": "System Settings",
    "system settings": "System Settings",
}


def real_name(spoken: str) -> str:
    key = " ".join(spoken.lower().split())
    return ALIASES.get(key, spoken.strip().title() if spoken.islower() else spoken.strip())


def open_app(name: str) -> None:
    proc = subprocess.run(["open", "-a", name], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"couldn't open {name}: {proc.stderr.strip() or 'not found'}")


def frontmost() -> tuple[str, str]:
    """(app name, bundle id) of the app in front, or ("", "") if it can't be read."""
    try:
        from AppKit import NSWorkspace

        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        return str(app.localizedName() or ""), str(app.bundleIdentifier() or "")
    except Exception:
        return "", ""
