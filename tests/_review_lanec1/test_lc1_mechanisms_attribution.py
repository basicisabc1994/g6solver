"""New code (``g6.core.semantic``): these tests cannot run on the release, which has no ``mechanisms`` on these
reports. They hold the change to its own stated intent: a report's ``mechanisms`` are the readings behind that report
("every reading and fallback is in mechanisms", the g6_select description; ``semantic.mechanisms``: "A detached
observation stream for a host-declared result metadata position").

``semantic.request`` is the documented way for a host to share one budget across several operations ("Open
``request`` at an application boundary to share a call budget, cache and mechanisms across sites"). Inside one, each
report copies every reading made so far in the request, so a later report lists readings about earlier, unrelated
inputs as its own. A mechanism row carries no text, so a reader cannot tell them apart.
"""
from __future__ import annotations

import pytest

semantic = pytest.importorskip("g6.core.semantic", reason="the semantic reader is new in this change")


def test_a_gate_decision_lists_only_the_readings_made_for_it():
    from g6.coding_agent_gate.gate import preflight

    with semantic.request(llm=None):
        first = preflight("update the documentation")
        second = preflight("rename a local variable")
    assert len(first.mechanisms) > 0
    assert len(second.mechanisms) == len(first.mechanisms), (
        f"the second decision lists {len(second.mechanisms)} readings; {len(first.mechanisms)} were made for it")


def test_a_feasibility_report_does_not_list_another_reports_readings():
    from g6.coding_agent_gate.gate import preflight
    from g6.intent_engine.schema import IntentContract
    from g6.reliability_pipeline.feasibility import deterministic_assess

    contract = IntentContract(goal="Add a timeout setting to the HTTP client", success_criteria=["it raises"])
    with semantic.request(llm=None):
        alone = deterministic_assess(contract)
    with semantic.request(llm=None):
        preflight("drop the production database")        # an unrelated operation in the same host request
        after = deterministic_assess(contract)
    kinds = lambda report: [(m["kind"], m["value"]) for m in report.mechanisms]   # noqa: E731
    assert kinds(after) == kinds(alone)
