"""The gate: classify an action, then let the mode decide. Every action crosses here."""

from __future__ import annotations

from dataclasses import dataclass

from ennung.safety.classifier import Assessment, classify
from ennung.safety.levels import Decision, Mode, Severity, decide


@dataclass
class GateResult:
    assessment: Assessment
    decision: Decision

    @property
    def severity(self) -> Severity:
        return self.assessment.severity


def check(
    bound,
    mode: Mode,
    *,
    model_rating: int | None = None,
    after_untrusted: bool = False,
) -> GateResult:
    """`bound` is a brain.tools.BoundCall (kept untyped here so safety imports no brain code)."""
    affected = bound.adapter.affected_count(bound.tool, bound.args)
    assessment = classify(
        bound.tool,
        bound.spec.severity,
        bound.args.model_dump(),
        kind=bound.spec.kind,
        affected=affected,
        model_rating=model_rating,
        after_untrusted=after_untrusted,
    )
    decision = decide(assessment.severity, mode, read_only_terminal=assessment.read_only_terminal)
    return GateResult(assessment, decision)
