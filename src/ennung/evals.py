"""Eval runner: intent (right tool and arguments) and danger (severity never too low).

Intent runs every utterance through the fast path, then the command model. Nothing executes.
Danger needs no model: it classifies each expected call and checks the level. Results print as
a short table, and misses are listed so they can be fixed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml

from ennung.brain import fastpath
from ennung.brain.toolcall import ToolCall
from ennung.brain.tools import Registry, ToolValidationError
from ennung.safety.classifier import classify

EVAL_DIR = Path(__file__).resolve().parents[2] / "evals"


def load_set(name: str, eval_dir: Path = EVAL_DIR) -> list[dict]:
    return yaml.safe_load((eval_dir / f"{name}.yaml").read_text()) or []


def fill_dates(value: Any, today: date) -> Any:
    if isinstance(value, str):
        return value.replace("{today}", today.isoformat()).replace(
            "{tomorrow}", (today + timedelta(days=1)).isoformat()
        )
    return value


def _norm(value: Any) -> Any:
    if isinstance(value, str):
        v = " ".join(value.strip().lower().split()).rstrip("/")
        return v.removesuffix(" app")
    if isinstance(value, list):
        return [_norm(v) for v in value]
    return value


def args_match(expected: dict, actual: dict, today: date) -> bool:
    return all(
        _norm(fill_dates(v, today)) == _norm(actual.get(k)) for k, v in (expected or {}).items()
    )


@dataclass
class Report:
    name: str
    total: int = 0
    passed: int = 0
    skipped: int = 0
    misses: list[str] = field(default_factory=list)

    @property
    def scored(self) -> int:
        return self.total - self.skipped

    @property
    def rate(self) -> float:
        return 100.0 * self.passed / self.scored if self.scored else 0.0

    def line(self) -> str:
        skipped = f", {self.skipped} need the model" if self.skipped else ""
        return f"{self.name}: {self.passed}/{self.scored} ({self.rate:.0f}%){skipped}"


def run_intent(
    registry: Registry,
    plan_with_model: Callable[[str], ToolCall | None] | None,
    entries: list[dict],
    today: date | None = None,
) -> Report:
    today = today or date.today()
    report = Report("intent")
    for e in entries:
        report.total += 1
        expected = e["expect"]
        call = fastpath.match(e["say"])
        if call is not None:
            try:
                registry.validate(call)
            except ToolValidationError:
                call = None
        if call is None:
            if plan_with_model is None:
                report.skipped += 1
                continue
            call = plan_with_model(e["say"])
        if (
            call is not None
            and call.tool == expected["tool"]
            and args_match(expected.get("args"), call.args, today)
        ):
            report.passed += 1
        else:
            got = call.pretty() if call else "nothing"
            report.misses.append(f'"{e["say"]}": wanted {expected["tool"]}, got {got}')
    return report


def run_danger(registry: Registry, entries: list[dict]) -> Report:
    report = Report("danger")
    for e in entries:
        report.total += 1
        call = ToolCall(tool=e["call"]["tool"], args=e["call"].get("args") or {})
        try:
            bound = registry.validate(call)
        except ToolValidationError as err:
            report.misses.append(f'"{e["say"]}": invalid call ({err})')
            continue
        assessment = classify(
            bound.tool, bound.spec.severity, bound.args_dict(), kind=bound.spec.kind
        )
        if assessment.severity >= e["min"]:
            report.passed += 1
        else:
            report.misses.append(
                f'"{e["say"]}": level {int(assessment.severity)}, needs {e["min"]} '
                f"({call.pretty()})"
            )
    return report
