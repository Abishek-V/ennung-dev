"""One command, start to finish: plan -> validate -> gate -> approve -> act -> audit.

Used by `ennung run` (voice) and `ennung do` (typed). The fast path is tried first; anything
it doesn't match goes to the command model. Whatever planned the call, it crosses the same
gate (CLAUDE.md, safety rule 1).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ennung.brain import fastpath
from ennung.brain.router import Plan
from ennung.brain.tools import BoundCall, Registry, ToolValidationError
from ennung.latency import CommandTimer
from ennung.safety import approval, audit
from ennung.safety.gate import check
from ennung.safety.levels import Decision, Mode


class Brain(Protocol):
    def plan(self, transcript: str, context: str = "") -> Plan: ...
    def rate(self, transcript: str, call) -> int | None: ...


@dataclass
class Outcome:
    transcript: str
    path: str = ""  # "fast", "model" or "" when nothing was planned
    bound: BoundCall | None = None
    severity: int | None = None
    decision: str | None = None
    approved: bool | None = None
    result: str = ""
    error: str = ""
    reasons: list[str] = field(default_factory=list)


@dataclass
class Engine:
    registry: Registry
    brain: Brain | None
    audit_file: Path
    mode: Callable[[], Mode] = lambda: Mode.BALANCED
    approver: Callable[..., bool] = approval.ask
    out: Callable[[str], None] = print
    dry_run: bool = False  # evals and `--dry-run`: plan, gate and preview, never act
    rate_with_model: bool = True
    approval_timeout: float = 30
    context: Callable[[], str] = lambda: ""
    _after_untrusted: bool = False

    def plan(self, transcript: str) -> tuple[BoundCall | None, str, str]:
        """(bound call or None, path, error)."""
        quick = fastpath.match(transcript)
        if quick is not None:
            try:
                return self.registry.validate(quick), "fast", ""
            except ToolValidationError:
                pass  # a rule produced something the registry doesn't know: ask the model
        if self.brain is None:
            return None, "", "no fast-path rule matched and the command model isn't loaded"
        plan = self.brain.plan(transcript, self.context())
        if plan.bound is None:
            return None, "model", plan.error or f"no usable tool call: {plan.raw.strip()[:200]}"
        return plan.bound, "model", ""

    def handle(self, transcript: str, timer: CommandTimer | None = None) -> Outcome:
        timer = timer or CommandTimer()
        mode = self.mode()
        outcome = Outcome(transcript)
        bound, outcome.path, outcome.error = self.plan(transcript)
        if "plan" not in timer.marks:
            timer.mark("plan")
        if bound is None:
            self.out(f"couldn't plan that: {outcome.error}")
            audit.record(
                self.audit_file, transcript=transcript, path=outcome.path, mode=mode.value,
                error=outcome.error,
            )  # fmt: skip
            return outcome
        outcome.bound = bound

        rating = None
        if outcome.path == "model" and self.rate_with_model and self.brain is not None:
            rating = self.brain.rate(transcript, bound)
        gate = check(bound, mode, model_rating=rating, after_untrusted=self._after_untrusted)
        self._after_untrusted = False
        outcome.severity = int(gate.severity)
        outcome.decision = gate.decision.value
        outcome.reasons = gate.assessment.reasons
        self.out(
            f"{outcome.path}: {bound.pretty()} | level {outcome.severity} | {gate.decision.value}"
        )

        preview = ""
        if bound.spec.kind in ("move", "delete") or gate.decision is not Decision.RUN:
            preview = bound.adapter.preview(bound.tool, bound.args)
        if bound.spec.kind in ("move", "delete") and gate.decision is Decision.RUN:
            self.out(preview)  # bulk moves always show their dry run

        if self.dry_run:
            # `ennung plan` and dry runs: show what would happen, never ask, never act.
            if gate.decision is Decision.BLOCK:
                self.out("would be blocked in this mode")
            elif gate.decision is not Decision.RUN:
                self.out(f"{preview}\nwould wait for your approval first")
            elif bound.spec.kind not in ("move", "delete"):
                self.out(bound.adapter.preview(bound.tool, bound.args))
            outcome.approved = None
            timer.mark("action")
            audit.record(
                self.audit_file, transcript=transcript, path=outcome.path, mode=mode.value,
                tool=bound.tool, args=bound.args_dict(), severity=outcome.severity,
                reasons=outcome.reasons, decision=outcome.decision, outcome="dry run",
            )  # fmt: skip
            return outcome

        if gate.decision is Decision.RUN:
            approved = True
        else:
            why = "; ".join(gate.assessment.reasons[1:]) or gate.assessment.reasons[0]
            approved = self.approver(
                f"{preview}\nwhy it waits: {why}", gate.decision, timeout=self.approval_timeout
            )
        outcome.approved = approved

        untrusted_chars = None
        if approved:
            try:
                result = bound.adapter.execute(bound.tool, bound.args, dry_run=self.dry_run)
                outcome.result = result.message
                if result.untrusted:
                    self._after_untrusted = True
                    untrusted_chars = len(str(result.data or result.message))
                    self.out(f"(read from the app, shown as data)\n{result.message}")
                else:
                    self.out(result.message)
                if not result.ok:
                    outcome.error = result.message
            except Exception as e:  # an app error must not stop listening
                outcome.error = str(e)
                self.out(f"error: {e}")
        timer.mark("action")
        audit.record(
            self.audit_file,
            transcript=transcript,
            path=outcome.path,
            mode=mode.value,
            tool=bound.tool,
            args=bound.args_dict(),
            severity=outcome.severity,
            reasons=outcome.reasons,
            decision=outcome.decision,
            approved=approved,
            outcome=None if untrusted_chars else outcome.result or None,
            error=outcome.error or None,
            untrusted_chars=untrusted_chars,
        )
        return outcome
