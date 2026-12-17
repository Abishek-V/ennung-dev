"""The safety gate. Every action crosses it, whichever path planned it.

See CLAUDE.md, "Safety modes", for the rules this package must keep.
"""

from ennung.safety.levels import Decision, Mode, Severity, decide
from ennung.safety.terminal import is_read_only_command

__all__ = ["Decision", "Mode", "Severity", "decide", "is_read_only_command"]
