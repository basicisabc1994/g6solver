# SPDX-License-Identifier: Apache-2.0
"""Research analyses (ECHA's claim rule and ledger, the mission bridge's screen and replay, AHI's local validation).

Research programmes (CSIR, RVC, ECHA, AHI). Every module here is ``implemented`` or less; see docs/theory/ for the
specifications they implement.

One component, ``research``, reaches them through the existing doors (``g6_find``, ``g6_describe``, ``g6_invoke``,
``g6.invoke``): its ops are thin adapters (:mod:`g6.research.component`), every answer is labelled research and is
``qualified-draft`` at most, and AHI's promotion gate is not an op. Calling the component is the explicit opt-in for
that call, so it needs neither ``G6_ECHA_RESEARCH`` nor ``G6_MISSION_BRIDGE``; a direct Python import of
``g6.research.ahi`` or ``g6.research.mission_bridge`` keeps its flag, unchanged. The block is imported only when the
registry asks for it, so importing a research package loads nothing more than before.
"""
from typing import Any

__g6_component__ = True
__g6_block__ = "ResearchBlock"
__g6_maturity__ = "experimental"  # research: the closest label G6 has
__g6_sensitive_ops__: tuple[str, ...] = ()  # pure computation; no op reads a path the caller names
__g6_requires__: tuple[str, ...] = ()
# Failure-mode codes (g6.core.failure_modes): what it guards against, and what its own use can cause.
__g6_mitigates__: tuple[str, ...] = ("overstated_verification", "tampered_audit_record", "plan_fails_midway",
                                     "unchecked_self_change")
__g6_introduces__: tuple[str, ...] = ("overstated_certainty",)

#: How each refusal this component writes is repaired (``g6.core.refusals``).
__g6_refusals__ = {
    "G6_E_EVIDENCE_BINDING_UNREADABLE": "person",
    "G6_E_RESEARCH_INPUT_INVALID": "input",
    "G6_E_RESEARCH_LEDGER_BROKEN": "person",
    "G6_E_RESEARCH_MISSION_FINDINGS": "person",
    "G6_E_RESEARCH_NOT_VALIDATED": "person",
    "G6_E_RESEARCH_ONLY": "person",
}


def __getattr__(name: str) -> Any:
    if name in ("ResearchBlock", "ResearchInput"):
        from g6.research import component

        return getattr(component, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
