"""Read-only terminal command check.

Used only for the Easy-mode exception: read-only commands run without asking.
The check is an allowlist: anything it does not recognise is treated as not
read-only, and so waits for approval like every other terminal command.
"""

from __future__ import annotations

import shlex

# Characters that can chain, redirect or substitute commands. Any of them anywhere
# in the raw text means "not read-only", even inside quotes, to keep the check simple.
_SHELL_META = set("|&;<>`$(){}\n\\*?~!")

_READ_ONLY_COMMANDS = {
    "ls",
    "pwd",
    "cat",
    "head",
    "wc",
    "which",
    "whoami",
    "date",
    "df",
    "du",
    "file",
    "stat",
    "uname",
}

_READ_ONLY_GIT = {"status", "log", "diff", "show"}

# Arguments that make an otherwise read-only command write a file or run something.
_BANNED_ARG_PREFIXES = ("--output", "--ext-diff", "--exec")


def is_read_only_command(command: str) -> bool:
    """True if `command` is on the read-only allowlist and has no shell features."""
    if not command.strip() or any(ch in _SHELL_META for ch in command):
        return False
    try:
        argv = shlex.split(command)
    except ValueError:
        return False
    if not argv:
        return False
    if any(arg.startswith(_BANNED_ARG_PREFIXES) for arg in argv[1:]):
        return False

    program = argv[0]
    if program in _READ_ONLY_COMMANDS:
        return True
    # git: the subcommand must come straight after "git", so options such as
    # `git -c core.pager=...` never get through.
    return program == "git" and len(argv) >= 2 and argv[1] in _READ_ONLY_GIT
