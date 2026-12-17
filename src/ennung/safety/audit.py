"""Audit log: every request, plan, level and decision, as JSON lines in ~/.ennung/logs.

Local only, never uploaded. Text read from apps (note contents, terminal output) is not
logged, only its length, so the log never becomes a copy of private notes.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from ennung.latency import append_log


def record(
    log_file: Path,
    *,
    transcript: str,
    path: str,
    mode: str,
    tool: str | None = None,
    args: dict | None = None,
    severity: int | None = None,
    reasons: list[str] | None = None,
    decision: str | None = None,
    approved: bool | None = None,
    outcome: str | None = None,
    error: str | None = None,
    untrusted_chars: int | None = None,
) -> dict:
    entry = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "transcript": transcript,
        "path": path,  # "fast" (rules) or "model"
        "mode": mode,
        "tool": tool,
        "args": args,
        "severity": severity,
        "reasons": reasons,
        "decision": decision,
        "approved": approved,
        "outcome": outcome,
        "error": error,
        "untrusted_chars": untrusted_chars,
    }
    entry = {k: v for k, v in entry.items() if v is not None}
    append_log(log_file, entry)
    return entry
