# SPDX-License-Identifier: Apache-2.0
"""solver block: the generic-invoke surface over ``g6.solver``'s public entry points (0.5.0, owner 2026-12-09),
labelled research.

Research: whether a 15-step run beats one direct model call is not established (audit 028, SV-008). Each op calls
the existing function unchanged. Over JSON a runner cannot be code, so ``solve`` takes ``step_outputs``: for each
step name, the value that step returns (what you or your agent produced for it); a planned step with none did not
run. Planning here is the deterministic floor: no model is passed in. No answer is above ``qualified-draft``.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from g6.core.ai_block import AIBlock
from g6.core.agent_guidance import ENVELOPE_CONTRACT
from g6.core.maturity import component_maturity
from g6.core.reliability_envelope import envelope_fields, warning_card
from g6.core.result import Result
from g6.solver.complexity_classifier import classify_task
from g6.solver.constraints import constraint_problem, evaluate_constraints
from g6.solver.engine import plan_run, solve
from g6.solver.red_flag_detector import red_flags
from g6.solver.schema import ConstraintSpec, SolverInput
from g6.solver.step_profiles import profile_for
from g6.solver.step_registry import STEP_REGISTRY

RESEARCH = ("research: whether a 15-step run beats one direct model call is not established (audit 028, SV-008); "
            "every step returning a value is not a check")
PLAN_ONLY = "G6_E_SOLVER_PLAN_ONLY"
FLAGS = "G6_E_SOLVER_RED_FLAGS"
INPUT = "G6_E_SOLVER_INPUT"
CHECKED = "G6_E_SOLVER_CHECKED_DRAFT"
CHECK_FAILED = "G6_E_SOLVER_CHECK_FAILED"

_OPS: dict[str, str] = {
    "steps": "steps(): the 15 steps, their runner names and fallback categories",
    "classify_task": "classify_task(goal, context): simple, moderate or complex, by the deterministic classifier",
    "profile_for": "profile_for(complexity): the steps that run and are skipped at that complexity",
    "plan_run": "plan_run(goal, context, constraints, complexity_override, skip_steps): the plan, without running "
                "a step",
    "evaluate_constraints": "evaluate_constraints(answer, constraints): each deterministic constraint on an answer",
    "red_flags": "red_flags(text, step_number): empty, refusal and repetition flags on a step's text",
    "solve": "solve(goal, constraints, step_outputs={step name: value}, ...): run the plan over the values you "
             "supply and check the final answer; research",
}


class SolverBlockInput(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelt parameter is refused, never dropped

    op: Literal["ops", "help", "steps", "classify_task", "profile_for", "plan_run", "evaluate_constraints",
                "red_flags", "solve"] = "ops"
    goal: str = Field("", max_length=20_000)
    context: str | None = Field(None, max_length=20_000)
    constraints: list[ConstraintSpec] = Field(default_factory=list, max_length=100)
    complexity: Literal["simple", "moderate", "complex"] | None = None
    complexity_override: Literal["simple", "moderate", "complex"] | None = None
    skip_steps: list[int] = Field(default_factory=list, max_length=15)
    answer: str = Field("", max_length=100_000)
    text: str | None = Field(None, max_length=100_000)
    step_number: int = Field(0, ge=0, le=15)
    step_outputs: dict[str, Any] = Field(default_factory=dict, max_length=15)
    request_id: str = Field("", max_length=200)
    run_id: str = Field("", max_length=200)


def _labelled(out: dict[str, Any], data: SolverBlockInput, *, code: str, message: str, kind: str,
              state: str = "qualified-draft") -> dict[str, Any]:
    card = warning_card(code, message, "Review it before relying on it.")
    return {**out, **envelope_fields(reliability_label=state, warning_card=card,
                                     evidence=[{"kind": kind, "maturity": "research"}], request_id=data.request_id,
                                     run_id=data.run_id, degradation_reason=message)}


def _plan_only(out: dict[str, Any], data: SolverBlockInput, kind: str) -> dict[str, Any]:
    return _labelled(out, data, code=PLAN_ONLY, kind=kind,
                     message="A plan or classification only: no step ran and nothing was checked.")


def _input(data: SolverBlockInput) -> SolverInput:
    return SolverInput(goal=data.goal, context=data.context, constraints=data.constraints,
                       complexity_override=data.complexity_override, skip_steps=data.skip_steps)


def _steps(data: SolverBlockInput) -> dict[str, Any]:
    steps = [{"number": m.number, "name": m.name, "title": m.title, "fallback_categories": list(m.fallback_categories),
              "max_attempts": m.max_attempts} for m in STEP_REGISTRY]
    return _plan_only({"steps": steps}, data, "solver_steps")


def _classify(data: SolverBlockInput) -> dict[str, Any]:
    if len(data.goal.strip()) < 3:
        raise ValueError("G6_E_SOLVER_EMPTY_GOAL: the goal is empty or shorter than 3 characters")
    return _plan_only({"complexity": classify_task(data.goal, data.context).value}, data, "solver_complexity")


def _profile(data: SolverBlockInput) -> dict[str, Any]:
    if data.complexity is None:
        raise ValueError(f"{INPUT}: complexity is required: simple, moderate or complex")
    profile = profile_for(data.complexity)
    return _plan_only({"complexity": profile.complexity.value, "active_steps": sorted(profile.active_steps),
                       "skipped_steps": sorted(profile.skipped_steps)}, data, "solver_profile")


def _plan(data: SolverBlockInput) -> dict[str, Any]:
    if len(data.goal.strip()) < 3:
        raise ValueError("G6_E_SOLVER_EMPTY_GOAL: the goal is empty or shorter than 3 characters")
    plan = plan_run(_input(data))
    return _plan_only({"complexity": plan.complexity.value, "steps_to_run": sorted(plan.steps_to_run),
                       "skipped_by_caller": sorted(plan.skipped_by_caller),
                       "decisions": [d.as_dict() for d in plan.decisions]}, data, "solver_plan")


def _constraints(data: SolverBlockInput) -> dict[str, Any]:
    if not data.constraints:
        raise ValueError(f"{INPUT}: constraints are required: [{{raw, kind, value or threshold}}]")
    for spec in data.constraints:
        problem = constraint_problem(spec)
        if problem:
            raise ValueError(f"G6_E_SOLVER_CONSTRAINT_UNEVALUABLE: {problem}")
    checks, satisfied = evaluate_constraints(data.constraints, data.answer)
    passed = all(satisfied.values())
    out = {"checks": [c.model_dump() for c in checks], "constraints_satisfied": satisfied, "passed": passed}
    if passed:
        return _labelled(out, data, code=CHECKED, kind="solver_constraints",
                         message="Each named constraint passed; they check those properties only.")
    return _labelled(out, data, code=CHECK_FAILED, kind="solver_constraints", state="blocked-escalated",
                     message="A named constraint failed on the answer.")


def _flags(data: SolverBlockInput) -> dict[str, Any]:
    flags = [{"name": f.name, "detail": f.detail} for f in red_flags(data.text, step_number=data.step_number)]
    return _labelled({"flags": flags}, data, code=FLAGS, kind="solver_red_flags",
                     message="Heuristic flags only: no flag does not mean the text is right.")


def _qualify_step_output(value: Any) -> Any:
    """Copy dumped JSON, capping state claims without retaining their original words.

    A step's own labels are claims, not checks. Preserve blocked and draft states;
    mark changed labels with a boolean instead of retaining their original values.
    """
    if isinstance(value, dict):
        copied = {key: _qualify_step_output(item) for key, item in value.items()
                  if not key.startswith("original_") and key != "label_capped"}
        for key in ("completion_state", "reliability_label"):
            if key in value and value[key] not in ("qualified-draft", "blocked-escalated"):
                copied[key] = "qualified-draft"
                copied["label_capped"] = True
        return copied
    if isinstance(value, (list, tuple)):
        return [_qualify_step_output(item) for item in value]
    return value


def _solve(data: SolverBlockInput) -> dict[str, Any]:
    runners = {name: (lambda _ctx, value=value: value) for name, value in data.step_outputs.items()}
    out = solve(_input(data), runners, request_id=data.request_id, run_id=data.run_id)
    return {**out.to_envelope(), "steps": [_qualify_step_output(s.model_dump(mode="json")) for s in out.steps],
            "checks": [c.model_dump() for c in out.checks], "complexity_detected": out.complexity_detected,
            "maturity": "research"}


_HANDLERS = {"steps": _steps, "classify_task": _classify, "profile_for": _profile, "plan_run": _plan,
             "evaluate_constraints": _constraints, "red_flags": _flags, "solve": _solve}


@component_maturity("experimental", reason=RESEARCH)
class SolverBlock(AIBlock[SolverBlockInput, dict, dict]):
    """Research: plan a goal over the fixed 15-step table, and run it over step values you supply."""

    result_contract = ENVELOPE_CONTRACT

    def __init__(self, name: str = "solver", state: dict | None = None) -> None:
        super().__init__(name=name, state=state or {})

    def infer(self, data: SolverBlockInput) -> Result[dict]:
        if data.op == "ops":
            return Result.ok({"component": self.name, "op": "ops", "ops": list(_OPS), "maturity": "research"})
        if data.op == "help":
            return Result.ok({"component": self.name, "op": "help", "help": [*_OPS.values(), RESEARCH]})
        try:
            out = _HANDLERS[data.op](data)
        except ValueError as exc:  # the library's own refusals read "<code>: <reason>"
            code, _, reason = str(exc).partition(": ")
            if not code.startswith("G6_E_"):
                code, reason = INPUT, str(exc)
            return Result.fail(f"[{code}] {data.op}: {reason}")
        return Result.ok({"component": self.name, "op": data.op, **out})


__all__ = ["RESEARCH", "SolverBlock", "SolverBlockInput"]
