# SPDX-License-Identifier: Apache-2.0
"""Advisory extraction around the unchanged certificate-bound lexical block."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from g6.core import semantic
from g6.core.result import Result
from g6.grounding.claims import split_claims
from g6.grounding.grounding_block import GroundingBlock as LexicalBlock
from g6.grounding.grounding_block import GroundingInput as LexicalInput
from g6.grounding.model_reading import _model_enabled, model_reading

_OPT_IN = 'pip install ".[langextract]"'
_LEXICAL_MESSAGE = (
    "G6 matched the claims to the sources by strict text matching, which misses paraphrases. "
    "In G6's V1 validation, lexical matching found 19 of 100 paraphrased claims "
    "(docs/validation/results/V1/README.md).")
_RECOMMENDATION = f"Google's LangExtract is optional; opt in from the G6 repository: {_OPT_IN}"


class GroundingInput(LexicalInput):
    judge: Literal["lexical", "model"] = "model"
    patterns: dict[Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")],
                   Annotated[str, Field(max_length=2000)]] = Field(default_factory=dict, max_length=30)


def add_model_readings(payload: dict, data: GroundingInput, *, langextract_module=None) -> None:
    """Add observations only: no existing code, warning, check or gate is replaced."""
    if data.op in ("ops", "help"):
        return
    readings = []
    if data.op in ("check_claim", "check_claims") and data.judge == "model" and _model_enabled():
        checks = [payload["check"]] if data.op == "check_claim" else payload["checks"]
        claims = [data.claim] if data.op == "check_claim" else split_claims(data.text)
        for check, claim in zip(checks, claims, strict=True):
            reading = model_reading(claim, data.sources, patterns=data.patterns,
                                    langextract_module=langextract_module)
            check["model_reading"] = reading
            readings.append(reading)
    if not readings or any(r.get("model_ran") is not True or r.get("engine") not in ("langextract", "ctx_langextract")
                           for r in readings):
        payload["engine_guidance"] = {"message": _LEXICAL_MESSAGE, "suggested_action": _RECOMMENDATION}
    elif any(r.get("engine") == "ctx_langextract" for r in readings):
        payload["engine_note"] = "Advisory reading used G6's ctx_langextract model backend. " + _RECOMMENDATION


class GroundingBlock(LexicalBlock):
    """Explicit Python adapter; the bound registry still resolves the lexical block."""

    def __init__(self, name: str = "grounding", state: dict | None = None, *, llm=None,
                 langextract_module=None) -> None:
        super().__init__(name=name, state=state)
        self.llm = llm
        self.langextract_module = langextract_module

    def infer(self, data: GroundingInput) -> Result[dict]:
        lexical = LexicalInput.model_validate(data.model_dump(exclude={"judge", "patterns"}))
        with semantic.request(llm=None):
            result = super().infer(lexical)
        if result.is_fail():
            return result
        scope = semantic.use_request() if self.llm is None else semantic.use_request(llm=self.llm)
        with scope:
            add_model_readings(result.value, data, langextract_module=self.langextract_module)
        return result
