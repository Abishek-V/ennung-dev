"""Run AppleScript or JXA through `osascript`.

Values always go in as `argv` to an `on run argv` handler, never pasted into the script
text, so a note title or a file name can't change what the script does.
"""

from __future__ import annotations

import subprocess


class ScriptError(RuntimeError):
    pass


def run(script: str, *args: str, language: str = "AppleScript", timeout: float = 20.0) -> str:
    """Run `script` with `args` as argv and return its stdout, stripped."""
    cmd = ["osascript", "-l", language, "-e", script, *[str(a) for a in args]]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as e:
        raise ScriptError("osascript not found: EnNunG controls apps on macOS only") from e
    except subprocess.TimeoutExpired as e:
        raise ScriptError(f"the app didn't answer within {timeout:.0f} s") from e
    if proc.returncode != 0:
        raise ScriptError(explain(proc.stderr.strip()))
    return proc.stdout.strip()


def explain(stderr: str) -> str:
    """Turn osascript's error text into a sentence that says what to fix."""
    if "-1743" in stderr or "Not authorized to send Apple events" in stderr:
        return (
            "macOS blocked EnNunG from controlling that app. In System Settings > Privacy & "
            "Security > Automation, allow your terminal to control it."
        )
    if "-1719" in stderr or "assistive access" in stderr:
        return (
            "EnNunG needs Accessibility permission for menus. In System Settings > Privacy & "
            "Security > Accessibility, turn on your terminal."
        )
    if "JavaScript through AppleScript is turned off" in stderr or "-1723" in stderr:
        return (
            "Chrome blocks page control. In Chrome, turn on View > Developer > Allow JavaScript "
            "from Apple Events, then try again."
        )
    return stderr or "osascript failed with no message"
