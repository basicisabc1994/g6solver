# SPDX-License-Identifier: Apache-2.0
"""debate block: the generic-invoke surface over ``g6.debate`` (0.5.0, owner 2026-12-09), labelled research.

Research: no benefit has been measured. Nothing measures whether a debate answers better than one call, or than
self-consistency at the same number of calls (audit 029, DBT-012). The agents are not independent voters: one model,
and each turn sees the earlier ones.

``run_debate`` and ``judge_agreement`` use the model the person configured (``__g6_model__``); with none,
``run_debate`` is refused (``G6_E_NO_MODEL``) and ``judge_agreement`` gives the lexical floor alone. Each op calls the
existing function unchanged, and no answer is above ``qualified-draft``.
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from g6.core.ai_block import AIBlock
from g6.core.agent_guidance import ENVELOPE_CONTRACT
from g6.core.maturity import component_maturity
from g6.core.reliability_envelope import envelope_fields, warning_card
from g6.core.result import Result
from g6.debate.agreement import judge_agreement, overlap_agreement
from g6.debate.debate import MAX_AGENTS, MAX_ROUNDS, AgentRole, DebateAgent, Exchange, Transcript, is_mock, run_debate

#: What the block says of every debate: research, with no measured benefit.
RESEARCH = ("research: no benefit has been measured. Nothing measures whether a debate answers better than one "
            "call, or than self-consistency at the same number of calls (audit 029, DBT-012)")
UNMEASURED = "G6_E_DEBATE_UNMEASURED"
NO_CONTENT = "G6_E_DEBATE_NO_CONTENT"
INPUT = "G6_E_DEBATE_INPUT"

_OPS: dict[str, str] = {
    "run_debate": f"run_debate(question, agents=[{{name, role}}], rounds, context): role-named agents answer in turn "
                  f"through the configured model (at most {MAX_AGENTS} agents, {MAX_ROUNDS} rounds); research",
    "overlap_agreement": "overlap_agreement(transcript): the lexical floor of how far the agents' final turns agree",
    "judge_agreement": "judge_agreement(transcript): the configured model's reading of agreement, beside the floor",
}

Role = Literal["proposer", "critic", "devil_advocate", "synthesiser", "verifier"]


class AgentSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    role: Role


class ExchangeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_name: str = Field(max_length=100)
    agent_role: str = Field(max_length=100)
    round_number: int = Field(ge=1, le=MAX_ROUNDS)
    response: str = Field(max_length=20_000)
    evidence_kind: str = Field("model_inference", max_length=100)
    degraded: bool = False
    error: str = Field("", max_length=1_000)


class TranscriptSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(max_length=20_000)
    context: str = Field("", max_length=20_000)
    exchanges: list[ExchangeSpec] = Field(default_factory=list, max_length=MAX_AGENTS * MAX_ROUNDS)


class DebateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelt parameter is refused, never dropped

    op: Literal["ops", "help", "run_debate", "overlap_agreement", "judge_agreement"] = "ops"
    question: str = Field("", max_length=20_000)
    agents: list[AgentSpec] = Field(default_factory=list, max_length=MAX_AGENTS)
    rounds: int = Field(1, ge=1, le=MAX_ROUNDS)
    context: str = Field("", max_length=20_000)
    transcript: TranscriptSpec | None = None
    request_id: str = Field("", max_length=200)
    run_id: str = Field("", max_length=200)


def _transcript(spec: TranscriptSpec | None) -> Transcript:
    if spec is None:
        raise ValueError(f"{INPUT}: transcript is required: {{question, exchanges}}")
    return Transcript(spec.question, spec.context, tuple(Exchange(**e.model_dump()) for e in spec.exchanges))


def _debated(transcript: Transcript, data: DebateInput) -> dict[str, Any]:
    mock = is_mock(transcript)
    state = "blocked-escalated" if mock else "qualified-draft"
    if mock:
        code, message = NO_CONTENT, "A turn failed or gave no text, so this transcript is not clean model output."
    else:
        code, message = UNMEASURED, ("Turns from one model, each seeing the earlier ones; not independent votes and "
                                     "not verification. " + RESEARCH[0].upper() + RESEARCH[1:] + ".")
    card = warning_card(code, message, "Read the turns yourself; compare against one call before relying on it.")
    evidence = [{"kind": "debate_transcript", "turns": len(transcript.exchanges), "is_mock": mock,
                 "maturity": "research", "benefit_measured": False}]
    return {"transcript": asdict(transcript), "is_mock": mock,
            **envelope_fields(reliability_label=state, warning_card=card, evidence=evidence,
                              request_id=data.request_id, run_id=data.run_id, degradation_reason=message)}


@component_maturity("experimental", reason=RESEARCH)
class DebateBlock(AIBlock[DebateInput, dict, dict]):
    """Research: a structured debate through one model, and two readings of agreement. No benefit has been measured."""

    result_contract = ENVELOPE_CONTRACT

    def __init__(self, name: str = "debate", state: dict | None = None, llm: Any = None) -> None:
        super().__init__(name=name, state=state or {})
        self.llm = llm

    def infer(self, data: DebateInput) -> Result[dict]:
        if data.op == "ops":
            return Result.ok({"component": self.name, "op": "ops", "ops": list(_OPS), "maturity": "research"})
        if data.op == "help":
            return Result.ok({"component": self.name, "op": "help", "help": [*_OPS.values(), RESEARCH]})
        try:
            if data.op == "run_debate":
                agents = [DebateAgent(a.name, AgentRole(a.role)) for a in data.agents]
                out = _debated(run_debate(data.question, agents, data.rounds, self.llm, data.context), data)
            elif data.op == "overlap_agreement":
                out = overlap_agreement(_transcript(data.transcript)).to_envelope(request_id=data.request_id,
                                                                                  run_id=data.run_id)
            else:
                out = judge_agreement(_transcript(data.transcript), self.llm).to_envelope(
                    request_id=data.request_id, run_id=data.run_id)
        except ValueError as exc:  # the library's own refusals read "<code>: <reason>"
            code, _, reason = str(exc).partition(": ")
            if not code.startswith("G6_E_"):
                code, reason = INPUT, str(exc)
            return Result.fail(f"[{code}] {data.op}: {reason}")
        return Result.ok({"component": self.name, "op": data.op, "maturity": "research", **out})


__all__ = ["DebateBlock", "DebateInput", "RESEARCH"]
