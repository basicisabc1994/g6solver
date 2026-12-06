# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Confidence at the wiring (W2 tests 4, 5 and 6): what a review records and replies when the frozen table is absent,
unusable or measured. ``test_control_data`` covers the pure function; these read the events a review writes."""
from __future__ import annotations

import ast
import inspect
import json

import pytest

from g6.harness import control, control_data, session_frame
from g6.intent_engine import IntentElicitor
from tests.harness.test_control_review import ARTIFACT, OVERCLAIM, TASK, assessed, events, of, rig  # noqa: F401



def table(outcome: str, n: int, correct: int, **changes) -> dict:
    """A frozen table with one cell for the rig's review: its phase, its client's family and the candidate G6 names."""
    row = dict(outcome=outcome, phase="repair", family="codex", candidate=control.CANDIDATE, n=n, correct=correct)
    return {"version": 1, "target": control_data.TARGET, "cells": [row], **changes}


def reviewed(rig, monkeypatch, found, outcome="supported_within_scope", frame=None):
    monkeypatch.setattr(control_data, "read_confidence_table", lambda path=None: found)
    assessment, step = rig.observe(outcome, frame=frame)
    return assessment, events(frame or rig.frame), step


def test_field_completeness_never_becomes_confidence_correct(rig, monkeypatch):
    # A contract with every field stated: the elicitor's own "confidence" is how complete the fields are.
    contract = IntentElicitor().elicit(TASK, answers={
        "goal": TASK, "success_criteria": ["add returns the sum"], "non_goals": ["no new arguments"],
        "failure_criteria": ["add raises"], "constraints": ["pure python"]}).contract
    complete = contract.confidence
    assert complete > 0
    monkeypatch.setattr(control_data, "read_confidence_table", lambda path=None: None)
    given = {**assessed("supported_within_scope"), "intent": {"confidence": complete,
                                                              "contract": contract.model_dump(mode="json")}}
    with session_frame.use(rig.frame), control.stopping(rig.session, OVERCLAIM):
        with control.reviewing("stop", rig.root, "HEAD", TASK):
            fields = control.review_observed(given, "", ARTIFACT)
    assert fields["process"]["confidence"] == {"target": control_data.TARGET, "available": False,
                                               "reason": "missing", "n": 0, "correct": 0}
    (recorded,) = of(events(rig.frame), "confidence_assessed")
    assert recorded.data["available"] is False and "confidence_correct" not in recorded.data
    assert "confidence_correct" not in json.dumps(fields)
    # Structurally: the only "confidence" the control module reads is control_data's own function and its result.
    read = {node.value.id if isinstance(node.value, ast.Name) else type(node.value).__name__
            for node in ast.walk(ast.parse(inspect.getsource(control)))
            if isinstance(node, ast.Attribute) and node.attr == "confidence"}
    assert read <= {"control_data"}, read


@pytest.mark.parametrize("found, reason", [
    (None, "missing"), ({}, "missing"), (table("supported_within_scope", 40, 38, version=0), "version_mismatch"),
    (table("supported_within_scope", 19, 19), "low_sample"),
    (table("supported_within_scope", 40, 38, target="another_target"), "version_mismatch")],
    ids=["no-table", "empty", "stale-version", "low-n", "other-target"])
def test_a_missing_stale_or_small_table_gives_no_confidence_and_refuses_no_passing_patch(rig, monkeypatch, found,
                                                                                        reason):
    assessment, seen, step = reviewed(rig, monkeypatch, found)
    assert assessment["outcome"] == "supported_within_scope" and assessment["reasons_advisory"] == []
    assert step.action == "stop" and step.note == "the report"                # the stop ends as it would have
    (recorded,) = of(seen, "confidence_assessed")
    assert recorded.data["available"] is False and recorded.data["reason"] == reason
    assert "confidence_correct" not in recorded.data and "outcome_hit_rate" not in recorded.data    # never 0.5
    assert assessment["process"]["confidence"]["available"] is False
    (decided,) = of(seen, "control_decision")
    assert decided.data["calibrated"] is False and decided.data["action"] in ("slow", "advise")      # no abstaining
    assert decided.data["extra_continuations"] == 0


def test_a_reject_outcomes_confidence_is_the_fraction_correct_not_one_minus_it(rig, monkeypatch):
    assessment, seen, _ = reviewed(rig, monkeypatch, table("defect_detected", 40, 10), "defect_detected")
    assert assessment["outcome"] == "defect_detected"
    (recorded,) = of(seen, "confidence_assessed")
    assert recorded.data["available"] is True and recorded.data["reason"] == "measured"
    assert recorded.data["confidence_correct"] == 0.25          # 10 of 40 locked patches were correct
    assert recorded.data["outcome_hit_rate"] == 0.75            # how often the rejection caught a wrong patch
    assert (recorded.data["n"], recorded.data["correct"]) == (40, 10)
    (decided,) = of(seen, "control_decision")
    assert decided.data["confidence_event"] == recorded.event_id and decided.data["calibrated"] is False


def test_a_measured_accept_cell_is_recorded_and_still_only_advises(rig, monkeypatch):
    assessment, seen, step = reviewed(rig, monkeypatch, table("supported_within_scope", 40, 38))
    (recorded,) = of(seen, "confidence_assessed")
    assert recorded.data["confidence_correct"] == recorded.data["outcome_hit_rate"] == 0.95
    assert assessment["outcome"] == "supported_within_scope" and step.action == "stop"
    monkeypatch.setenv("G6_METACOGNITION", "off")
    quiet = rig.bind("metacognition-off")
    _, seen, _ = reviewed(rig, monkeypatch, table("supported_within_scope", 40, 38), frame=quiet)
    assert not of(seen, "confidence_assessed")
