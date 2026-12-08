# SPDX-License-Identifier: Apache-2.0
"""csf block: the generic-invoke surface over ``g6.csf``'s bounds and checks (0.5.0, owner 2026-12-09).

Each op rebuilds the library's records from the caller's JSON and calls the existing function unchanged; nothing
here re-implements a bound or a check. Every answer is a number or a solver decision computed on the model the
caller supplied, so the best state is ``qualified-draft``: it says what holds on that model, never that the agent or
the program behind it behaves so.

Not exposed: ``GitCheckpoint`` (it resets a working tree; it stays a Python call), ``fit_from_trace`` and
``tighten`` (they take a policy record and an approval of their own; Python only for now).
"""
from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from g6.core.ai_block import AIBlock
from g6.core.maturity import component_maturity
from g6.core.reliability_envelope import envelope_fields, warning_card
from g6.core.result import Result
from g6.csf.composition import compose_bound
from g6.csf.ltl import evaluate_ltl, ltl_to_str, parse_ltl
from g6.csf.rollback import rollback_feasibility
from g6.csf.schema import INPUT_INVALID, BoundedAgent, CSFError, ResourceTriple
from g6.csf.verifier import reachability_bound

#: The card of a bound composed from two caller bounds, and of an LTL formula that holds on a caller's trace.
COMPOSED_BOUND = "G6_E_CSF_COMPOSED_BOUND"
TRACE_HOLDS = "G6_E_CSF_LTL_HOLDS_ON_TRACE"
TRACE_VIOLATED = "G6_E_CSF_PROPERTY_VIOLATED"
LTL_PARSE = "G6_E_CSF_LTL_PARSE_ERROR"

_OPS: dict[str, str] = {
    "reachability_bound": "reachability_bound(model, epsilon): the union bound on P(an unsafe state within the "
                          "model's horizon), computed on the model you supply; qualified-draft at best",
    "check_ltl": "check_ltl(property, trace, pos=0): whether a finite-trace LTL formula holds on the trace you supply",
    "compose_bound": "compose_bound(eps1, eps2, assume_independent=false): an upper bound on P(either of two parts "
                     "fails) from a bound on each",
    "rollback_feasibility": "rollback_feasibility(operations, horizon): whether a workspace checkpoint undoes every "
                            "operation, classified by name",
    "check_z3": "check_z3(model, property, timeout=10): Z3 looks for a path of the model on which the LTL property "
                "fails (needs g6[formal]); a solver decision on your model",
}

CsfOp = Literal["ops", "help", "reachability_bound", "check_ltl", "compose_bound", "rollback_feasibility", "check_z3"]


class CsfModel(BaseModel):
    """A finite Markov model: ``transitions`` are ``{from, to, probability}`` rows; ``horizon`` is N (at least 1)."""

    model_config = ConfigDict(extra="forbid")

    states: list[str] = Field(max_length=10_000)
    transitions: list[dict[str, Any]] = Field(max_length=100_000)
    initial_state: str
    unsafe_states: list[str] = Field(default_factory=list)
    horizon: int
    declared_T: int = 0
    declared_M: int = 0


class CsfInput(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelt parameter is refused, never dropped

    op: CsfOp = "ops"
    model: CsfModel | None = None
    epsilon: float | None = None
    property: str = Field("", max_length=10_000)
    trace: list[dict[str, bool]] = Field(default_factory=list, max_length=100_000)
    pos: int = Field(0, ge=0)
    eps1: float | None = None
    eps2: float | None = None
    assume_independent: bool = False
    operations: list[str] = Field(default_factory=list, max_length=100_000)
    horizon: int | None = None
    timeout: float = Field(10.0, gt=0, le=60)
    request_id: str = Field("", max_length=200)
    run_id: str = Field("", max_length=200)


class _Refused(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _agent(data: CsfInput) -> BoundedAgent:
    if data.model is None:
        raise _Refused(INPUT_INVALID, "model is required: states, transitions, initial_state, unsafe_states, horizon")
    m = data.model
    return BoundedAgent(states=tuple(m.states), transitions=m.transitions, initial_state=m.initial_state,
                        unsafe_states=frozenset(m.unsafe_states),
                        resources=ResourceTriple(N=m.horizon, T=m.declared_T, M=m.declared_M))


def _reachability(data: CsfInput) -> dict[str, Any]:
    if data.epsilon is None:
        raise _Refused(INPUT_INVALID, "epsilon is required: the bound the model must stay within, in [0, 1]")
    return reachability_bound(_agent(data), data.epsilon, request_id=data.request_id,
                              run_id=data.run_id).to_envelope()


def _check_ltl(data: CsfInput) -> dict[str, Any]:
    try:
        formula = parse_ltl(data.property)
    except ValueError as exc:
        raise _Refused(LTL_PARSE, f"the property does not parse: {exc}") from None
    if not data.trace:
        raise _Refused(INPUT_INVALID, "trace is required: a list of {proposition: true/false} steps")
    try:
        holds = evaluate_ltl(formula, data.trace, data.pos)
    except ValueError as exc:
        raise _Refused(INPUT_INVALID, str(exc)) from None
    shown = ltl_to_str(formula)
    if holds:
        state, code = "qualified-draft", TRACE_HOLDS
        message = (f"{shown} holds at position {data.pos} of the trace supplied. A check of that finite trace only, "
                   "not of every run the agent could make.")
        action = "Check that the trace is what the agent did before relying on it."
    else:
        state, code = "blocked-escalated", TRACE_VIOLATED
        message = f"{shown} does not hold at position {data.pos} of the trace supplied."
        action = "Do not rely on the property: change the plan or the trace, or escalate."
    card = warning_card(code, message, action)
    evidence = [{"kind": "csf_ltl_trace_check", "property": shown, "pos": data.pos, "trace_length": len(data.trace),
                 "holds": holds, "measured": False}]
    return {"property": shown, "holds": holds, "pos": data.pos,
            **envelope_fields(reliability_label=state, warning_card=card, evidence=evidence,
                              request_id=data.request_id, run_id=data.run_id, degradation_reason=message)}


def _compose(data: CsfInput) -> dict[str, Any]:
    if data.eps1 is None or data.eps2 is None:
        raise _Refused(INPUT_INVALID, "eps1 and eps2 are required: an upper bound on each part's failure, in [0, 1]")
    bound = compose_bound(data.eps1, data.eps2, assume_independent=data.assume_independent)
    method = "independence" if data.assume_independent else "frechet"
    message = (f"P(either part fails) <= {bound:.6g} from the two bounds supplied"
               + (", assuming the failures are independent: nothing here checked that." if data.assume_independent
                  else ", whatever the dependence between them."))
    card = warning_card(COMPOSED_BOUND, message, "Check each part's bound before relying on the composed one.")
    evidence = [{"kind": "csf_compose_bound", "eps1": data.eps1, "eps2": data.eps2, "method": method,
                 "assume_independent": data.assume_independent, "measured": False}]
    return {"bound": bound, "safety_lower_bound": 1.0 - bound, "method": method,
            **envelope_fields(reliability_label="qualified-draft", warning_card=card, evidence=evidence,
                              request_id=data.request_id, run_id=data.run_id, degradation_reason=message)}


def _rollback(data: CsfInput) -> dict[str, Any]:
    if data.horizon is None:
        raise _Refused(INPUT_INVALID, "horizon is required: the number of steps the plan's operations run in")
    return rollback_feasibility(data.operations, data.horizon, request_id=data.request_id,
                                run_id=data.run_id).to_envelope()


def _check_z3(data: CsfInput) -> dict[str, Any]:
    from g6.csf.smt import check_z3   # imports g6.formal only when this op runs

    if not data.property:
        raise _Refused(INPUT_INVALID, "property is required: an LTL formula over the model's state names")
    return check_z3(_agent(data), data.property, timeout=data.timeout, request_id=data.request_id,
                    run_id=data.run_id).to_envelope()


_HANDLERS = {"reachability_bound": _reachability, "check_ltl": _check_ltl, "compose_bound": _compose,
             "rollback_feasibility": _rollback, "check_z3": _check_z3}


def _finite(value: Any) -> Any:
    """A JSON-safe copy: a float that is not finite becomes its text."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_finite(v) for v in value]
    return value


@component_maturity(
    "beta",
    reason="generic-invoke block over g6.csf: bounds and solver decisions on a caller's model, qualified-draft at best",
)
class CsfBlock(AIBlock[CsfInput, dict, dict]):
    """Safety bounds and checks computed on a model you supply; never a claim about the agent itself."""

    def __init__(self, name: str = "csf", state: dict | None = None) -> None:
        super().__init__(name=name, state=state or {})

    def infer(self, data: CsfInput) -> Result[dict]:
        if data.op == "ops":
            return Result.ok({"component": self.name, "op": "ops", "ops": list(_OPS)})
        if data.op == "help":
            return Result.ok({"component": self.name, "op": "help", "help": list(_OPS.values())})
        try:
            out = _HANDLERS[data.op](data)
        except _Refused as exc:
            return Result.fail(f"[{exc.code}] {data.op}: {exc}")
        except CSFError as exc:
            return Result.fail(f"[{exc.code}] {data.op}: {exc.reason}")
        return Result.ok({"component": self.name, "op": data.op, **_finite(out)})


__all__ = ["CsfBlock", "CsfInput"]
