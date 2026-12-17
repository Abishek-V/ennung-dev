"""Terminal-text approvals, until the floating panel arrives on day 5.

Level 1–3: press Enter (or type y) to approve; n, Esc or anything else rejects.
Level 4: type the word `approve`. A typed word stands in for the panel's click or one-second
key hold, and is never accepted by voice. No answer within the timeout is a reject.
"""

from __future__ import annotations

import select
import sys
from collections.abc import Callable

from ennung.safety.levels import Decision

HARD_WORD = "approve"
ESC = "\x1b"


def read_line_with_timeout(timeout: float) -> str | None:
    """A line from stdin, or None after `timeout` seconds. POSIX terminals only."""
    ready, _, _ = select.select([sys.stdin], [], [], timeout)
    if not ready:
        return None
    line = sys.stdin.readline()
    return line if line else None


def ask(
    summary: str,
    decision: Decision,
    *,
    timeout: float = 30,
    reader: Callable[[float], str | None] = read_line_with_timeout,
    out: Callable[[str], None] = print,
) -> bool:
    """Show the action and wait for a typed answer. Returns True only on a clear yes."""
    if decision is Decision.RUN:
        return True
    if decision is Decision.BLOCK:
        out("blocked: Present mode only allows looking")
        return False
    out(summary)
    if decision is Decision.ASK_HARD:
        out(
            f"Critical action. Type '{HARD_WORD}' and press Enter within {timeout:.0f} s to run it."
        )
    else:
        out(f"Press Enter to run it, or n to cancel ({timeout:.0f} s).")
    answer = reader(timeout)
    if answer is None:
        out("no answer: cancelled")
        return False
    answer = answer.strip()
    if decision is Decision.ASK_HARD:
        ok = answer.lower() == HARD_WORD
    else:
        ok = answer.lower() in ("", "y", "yes") and ESC not in answer
    out("approved" if ok else "cancelled")
    return ok
