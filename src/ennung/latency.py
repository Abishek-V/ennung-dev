"""Per-stage latency for every command: release -> transcript -> plan -> action done.

Pure Python. `run` prints one line per command and appends a JSON line to
~/.ennung/logs/latency.jsonl, so day 6's eval can report p50 and p95 per stage.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

# Stage names in pipeline order. Each mark is the time that stage finished.
STAGES = ("release", "transcript", "plan", "action")


@dataclass
class CommandTimer:
    """Marks stage end times for one command. `clock` is injectable for tests."""

    clock: Callable[[], float] = time.perf_counter
    marks: dict[str, float] = field(default_factory=dict)

    def mark(self, stage: str) -> None:
        if stage not in STAGES:
            raise ValueError(f"unknown stage {stage!r}; expected one of {STAGES}")
        self.marks[stage] = self.clock()

    def durations_ms(self) -> dict[str, float]:
        """Milliseconds spent in each stage, measured from the previous marked stage."""
        out: dict[str, float] = {}
        prev: float | None = None
        for stage in STAGES:
            if stage not in self.marks:
                continue
            if prev is not None:
                out[stage] = round((self.marks[stage] - prev) * 1000, 1)
            prev = self.marks[stage]
        return out

    def total_ms(self) -> float | None:
        """Key release to the last marked stage, or None before two stages are marked."""
        if "release" not in self.marks or len(self.marks) < 2:
            return None
        last = max(self.marks.values())
        return round((last - self.marks["release"]) * 1000, 1)

    def summary(self) -> str:
        parts = [f"{stage} {ms:.0f} ms" for stage, ms in self.durations_ms().items()]
        total = self.total_ms()
        if total is not None:
            parts.append(f"total {total:.0f} ms")
        return " | ".join(parts)


def append_log(path: Path, record: dict) -> None:
    """Append one JSON line. Creates the folder; never raises on a write error."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"latency log not written: {e}")
