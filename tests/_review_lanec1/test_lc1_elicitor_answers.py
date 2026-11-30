"""The intent elicitor's reading of a free-text risk-tolerance answer (``IntentElicitor._coerce_literal``).

The release's rule (its docstring, and tests/intent_engine/test_elicitor_freetext_answers.py): an exact or whole-word
keyword answer coerces; "naming a level is not choosing it" (audit 005 IE-004), so a negated or ranged answer keeps
the prior value and the person's words are kept as an explicit assumption, "never silently dropped".
"""
from __future__ import annotations

from lc1_support import configured


def test_an_answer_that_names_the_level_already_held_is_still_a_parsed_answer():
    """No model anywhere. The contract already holds ``medium``; the person answers "medium, I guess". The release
    coerces it and records nothing more. Here it is recorded as an answer G6 could not parse."""
    from g6.intent_engine.elicitor import IntentElicitor

    elicitor = IntentElicitor()
    prior = elicitor.elicit("task", answers={"risk_tolerance": "medium"}).contract
    assert prior.risk_tolerance == "medium" and prior.assumptions == []
    again = elicitor.elicit("task", prior=prior, answers={"risk_tolerance": "medium, I guess"}).contract
    assert again.risk_tolerance == "medium"
    assert [a.statement for a in again.assumptions] == []


def test_a_model_does_not_overrule_the_level_the_person_named(monkeypatch):
    from g6.intent_engine.elicitor import IntentElicitor

    configured(monkeypatch, {"level": {"value": "high", "reason": "sounds confident"}})
    contract = IntentElicitor().elicit("task", answers={"risk_tolerance": "Low risk is fine"}).contract
    assert contract.risk_tolerance == "low"


def test_anything_but_high_does_not_become_high_and_the_words_are_kept(monkeypatch):
    """IE-004. A model that picks the level the person ruled out is taken at its word, and the person's own words,
    which the release keeps as an explicit assumption, are dropped."""
    from g6.intent_engine.elicitor import IntentElicitor

    configured(monkeypatch, {"level": {"value": "high", "reason": "the answer mentions high"}})
    answer = "anything but high risk"
    contract = IntentElicitor().elicit("task", answers={"risk_tolerance": answer}).contract
    assert contract.risk_tolerance == "unknown"
    assert any(answer in a.statement and a.source == "explicit" for a in contract.assumptions)
