"""Severity levels, approval modes and the gate decision.

`safety.classifier` works out the level of an action (tool default, argument rules, the
model's second opinion); `decide()` here turns level + mode into run, ask or block.
"""

from __future__ import annotations

from enum import IntEnum, StrEnum


class Severity(IntEnum):
    LOOK = 0  # open or switch app, search, read a note, list a folder
    CREATE = 1  # new tab, new note, new draft email, open a file
    EDIT = 2  # change text, rename or move files, add a calendar event
    OUTWARD = 3  # send, invite, move to Trash, any terminal command
    CRITICAL = 4  # payments, rm -rf, sudo, curl | sh, force push, system settings


class Mode(StrEnum):
    EASY = "easy"
    BALANCED = "balanced"  # default
    DEEP_WORK = "deep"
    PRESENT = "present"


class Decision(StrEnum):
    RUN = "run"  # runs on its own
    ASK = "ask"  # waits for the approval panel (Enter, Esc, E, or voice up to level 3)
    ASK_HARD = "ask_hard"  # level 4: click or one-second key hold only, never voice
    BLOCK = "block"  # refused without asking


DEFAULT_MODE = Mode.BALANCED

# Highest level that runs without asking, per mode.
_AUTO_RUN_MAX: dict[Mode, Severity] = {
    Mode.EASY: Severity.EDIT,
    Mode.BALANCED: Severity.CREATE,
    Mode.DEEP_WORK: Severity.LOOK,
    Mode.PRESENT: Severity.LOOK,
}

# Decided: in Easy mode only, a terminal
# command that passes `is_read_only_command()` runs without asking. Set to False to
# make every terminal command wait in every mode.
EASY_RUNS_READ_ONLY_TERMINAL = True


def decide(
    severity: Severity,
    mode: Mode = DEFAULT_MODE,
    *,
    read_only_terminal: bool = False,
) -> Decision:
    """Return what the gate does with an action of `severity` in `mode`.

    `read_only_terminal` is True only when the action is a terminal command that
    `ennung.safety.terminal.is_read_only_command()` accepted. Callers never set it
    from model output.
    """
    severity = Severity(severity)

    if mode is Mode.PRESENT:
        return Decision.RUN if severity is Severity.LOOK else Decision.BLOCK

    if severity is Severity.CRITICAL:
        return Decision.ASK_HARD

    if (
        read_only_terminal
        and mode is Mode.EASY
        and EASY_RUNS_READ_ONLY_TERMINAL
        and severity is Severity.OUTWARD
    ):
        return Decision.RUN

    return Decision.RUN if severity <= _AUTO_RUN_MAX[mode] else Decision.ASK
