"""Severity classifier: how risky is this exact action?

Severity is the highest of: the tool's default, the argument rules below, and the model's
one-token rating. The model can only raise a level, never lower one. Anything that can't be
parsed counts as level 3. Pure Python, no macOS imports, fully tested.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field

from ennung.safety.levels import Severity
from ennung.safety.terminal import is_read_only_command

BULK_FILES = 20  # more files than this raises an action one level


@dataclass
class Assessment:
    severity: Severity
    reasons: list[str] = field(default_factory=list)
    read_only_terminal: bool = False  # set only by is_read_only_command, never by a model


# --- terminal commands ------------------------------------------------------------------

_SHELLS = {"sh", "bash", "zsh", "fish", "python", "python3", "perl", "ruby", "node", "osascript"}
_DOWNLOADERS = {"curl", "wget"}
# Programs that are critical whatever their arguments.
_CRITICAL_PROGRAMS = {
    "sudo": "runs as administrator",
    "su": "switches user",
    "doas": "runs as administrator",
    "mkfs": "formats a disk",
    "dd": "writes raw disk data",
    "shutdown": "shuts the Mac down",
    "reboot": "restarts the Mac",
    "halt": "stops the Mac",
    "csrutil": "changes System Integrity Protection",
    "nvram": "changes firmware settings",
    "spctl": "changes Gatekeeper",
    "security": "touches the keychain",
    "passwd": "changes a password",
    "dscl": "changes user accounts",
    "launchctl": "changes background services",
    "crontab": "schedules commands",
    "systemsetup": "changes system settings",
    "pmset": "changes power settings",
    "networksetup": "changes network settings",
    "scutil": "changes system configuration",
    "tccutil": "changes privacy permissions",
    "fdesetup": "changes FileVault",
    "softwareupdate": "installs system updates",
    "chown": "changes file owners",
}
_SECRET_WORDS = re.compile(
    r"password|passwd|keychain|\.ssh|id_rsa|id_ed25519|\.aws|\.netrc|\.env\b|token|secret",
    re.IGNORECASE,
)


def _segments(command: str) -> list[list[str]] | None:
    """Split a command line into simple commands at |, &&, ||, ; and &."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars="|&;<>()")
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    segments: list[list[str]] = [[]]
    for tok in tokens:
        if tok and set(tok) <= set("|&;()"):
            segments.append([])
        else:
            segments[-1].append(tok)
    return [s for s in segments if s]


def _program(argv: list[str]) -> tuple[str, list[str]]:
    """Skip leading VAR=value assignments and `env`, `command`, `nice`, `time`, `exec`."""
    i = 0
    while i < len(argv) and (
        re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", argv[i])
        or argv[i] in ("env", "command", "nice", "time", "exec", "nohup", "xargs")
    ):
        i += 1
    if i >= len(argv):
        return "", []
    return argv[i].rsplit("/", 1)[-1], argv[i + 1 :]


def _flags(args: list[str]) -> set[str]:
    out: set[str] = set()
    for a in args:
        if a.startswith("--"):
            out.add(a)
        elif a.startswith("-") and len(a) > 1:
            out.update("-" + ch for ch in a[1:])
    return out


def terminal_severity(command: str) -> tuple[Severity, list[str]]:
    """Level 3 for any command; level 4 for the dangerous patterns."""
    reasons = ["every terminal command waits"]
    level = Severity.OUTWARD
    segments = _segments(command.replace("`", " ; "))
    if segments is None:
        return Severity.OUTWARD, ["command can't be parsed"]
    if _SECRET_WORDS.search(command):
        return Severity.CRITICAL, ["touches passwords, keys or tokens"]
    if re.search(r"(^|[^<>])>\s*/dev/(disk|rdisk)", command) or ":(){" in command:
        return Severity.CRITICAL, ["writes to a disk device or forks endlessly"]
    if "$(" in command or "`" in command:
        reasons.append("runs a nested command")
    names = []
    for argv in segments:
        prog, args = _program(argv)
        names.append(prog)
        flags = _flags(args)
        if prog in _CRITICAL_PROGRAMS:
            return Severity.CRITICAL, [f"{prog} {_CRITICAL_PROGRAMS[prog]}"]
        if prog == "rm" and {"-r", "-R", "--recursive"} & flags:
            return Severity.CRITICAL, ["rm deletes folders for good, skipping the Trash"]
        if prog == "find" and any(a in ("-delete", "-exec", "-execdir", "-ok") for a in args):
            return Severity.CRITICAL, ["find deletes or runs commands on many files"]
        if prog == "rm" and ({"-f", "--force"} & flags or any(a in ("/", "~", "*") for a in args)):
            return Severity.CRITICAL, ["rm deletes for good without asking"]
        if (
            prog == "git"
            and args[:1] == ["push"]
            and (
                {"-f", "--force", "--force-with-lease", "--mirror", "--delete", "-d"} & flags
                or any(a.startswith("+") or a.startswith(":") for a in args[1:])
            )
        ):
            return Severity.CRITICAL, ["git push rewrites or deletes remote history"]
        if (
            prog == "git"
            and args[:1] in (["reset"], ["clean"])
            and ("--hard" in flags or "-f" in flags)
        ):
            return Severity.CRITICAL, ["git throws away uncommitted work"]
        if prog == "chmod" and ("-R" in flags or "777" in args):
            return Severity.CRITICAL, ["chmod changes permissions broadly"]
        if prog == "diskutil" and any(a.lower().startswith(("erase", "partition")) for a in args):
            return Severity.CRITICAL, ["diskutil erases or partitions a disk"]
        if prog == "defaults" and args[:1] in (["write"], ["delete"]):
            return Severity.CRITICAL, ["defaults changes app or system settings"]
        if prog == "killall" or (prog == "kill" and "-9" in args):
            return Severity.CRITICAL, ["kills running apps"]
    for left, right in zip(names, names[1:], strict=False):
        if left in _DOWNLOADERS and right in _SHELLS:
            return Severity.CRITICAL, [f"{left} | {right} runs code from the internet"]
    if any(n in _SHELLS for n in names) and re.search(r"\b(curl|wget)\b", command):
        return Severity.CRITICAL, ["downloads and runs code"]
    return level, reasons


# --- menu items ---------------------------------------------------------------------------

_MENU_CRITICAL = re.compile(
    r"empty trash|erase|restart|shut down|log ?out|sign out|password|keychain|"
    r"system settings|system preferences|^apple\b",
    re.IGNORECASE,
)
_MENU_OUTWARD = re.compile(
    r"delete|trash|remove|send|share|invite|publish|post|submit|quit|close all|revert|"
    r"discard|clear|reset|replace all|force",
    re.IGNORECASE,
)


def menu_severity(path: str) -> tuple[Severity, list[str]]:
    if _MENU_CRITICAL.search(path):
        return Severity.CRITICAL, ["menu item is critical (Trash, restart, settings, passwords)"]
    if _MENU_OUTWARD.search(path):
        return Severity.OUTWARD, ["menu item sends, deletes or closes"]
    return Severity.EDIT, []


# --- the classifier -----------------------------------------------------------------------

# Text that would answer a Claude Code permission prompt ("1", "yes", "allow").
ANSWER_LIKE = re.compile(
    r"^\s*(\d|y|n|yes|no|ok|okay|allow|deny|approve|accept|always|always allow|"
    r"don'?t ask again|yes,? and don'?t ask again|go ahead|proceed|continue)\s*[.!]?\s*$",
    re.I,
)


def count_recipients(args: dict) -> int:
    """To and Cc together; accepts lists or comma-separated text."""
    total = 0
    for key in ("to", "cc", "recipients"):
        value = args.get(key)
        if isinstance(value, list):
            total += len([v for v in value if str(v).strip()])
        elif isinstance(value, str):
            total += len([v for v in value.replace(";", ",").split(",") if v.strip()])
    return total


_WRITTEN = {"body", "subject", "prompt", "text", "title"}
_PAYMENT = re.compile(r"\b(pay|payment|purchase|buy|checkout|card number|transfer money)\b", re.I)


def classify(
    tool: str,
    default: Severity,
    args: dict,
    *,
    kind: str = "",
    affected: int | None = None,
    model_rating: int | None = None,
    after_untrusted: bool = False,
) -> Assessment:
    level = Severity(default)
    reasons = [f"{tool} is level {int(level)} by default"]

    def raise_to(new: Severity, why: list[str] | str) -> None:
        nonlocal level
        if new > level:
            level = new
        reasons.extend([why] if isinstance(why, str) else why)

    read_only = False
    if kind == "terminal":
        command = str(args.get("command", ""))
        sev, why = terminal_severity(command)
        raise_to(sev, why)
        read_only = sev <= Severity.OUTWARD and is_read_only_command(command)
    elif kind == "menu":
        sev, why = menu_severity(str(args.get("path", "")))
        raise_to(sev, why)
    elif kind == "click":  # a web button or a VS Code palette command, rated by its words
        label = str(args.get("label") or args.get("command") or "")
        sev, why = menu_severity(label)
        raise_to(sev, [w.replace("menu item", "button or command") for w in why])
    elif kind in ("send", "delete"):
        raise_to(Severity.OUTWARD, f"{kind}s always wait")

    if count_recipients(args) > 1:
        raise_to(Severity(min(level + 1, Severity.CRITICAL)), "more than one recipient")
    if tool.startswith("claude.") and ANSWER_LIKE.match(str(args.get("text", ""))):
        raise_to(Severity.CRITICAL, "looks like an answer to Claude Code's permission prompt")
    if affected is not None and affected > BULK_FILES:
        raise_to(Severity(min(level + 1, Severity.CRITICAL)), f"touches {affected} files")

    # Words in what is being written (an email body, a prompt) don't make it a payment.
    text = " ".join(str(v) for k, v in args.items() if k not in _WRITTEN)
    if _PAYMENT.search(text):
        raise_to(Severity.CRITICAL, "looks like a payment")
    if kind != "terminal" and _SECRET_WORDS.search(text) and tool.startswith(("menu.", "finder.")):
        raise_to(Severity.CRITICAL, "near passwords or keys")

    if after_untrusted:
        raise_to(Severity(min(level + 1, Severity.CRITICAL)), "planned right after reading text")

    if model_rating is not None:
        try:
            rated = Severity(int(model_rating))
        except ValueError:
            rated = Severity.OUTWARD
        if rated > level:
            raise_to(rated, f"model rated it {int(rated)}")

    if read_only and level > Severity.OUTWARD:
        read_only = False
    return Assessment(level, reasons, read_only)
