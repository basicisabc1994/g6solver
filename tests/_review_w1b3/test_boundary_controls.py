"""Review-3 controls for uncovered combinations; no host/model/Git writes.

These are verification candidates, not reproduced findings if setup is blocked.
The lane's recorded fixture replaces repository, runner and machinery observations.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import patch_review
from tests.harness import test_w1_preserve as lane

recorded = lane.recorded


def fixed_reply(monkeypatch, root, requirements):
    monkeypatch.setattr(patch_review.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(patch_review.uuid, "uuid4", lambda: SimpleNamespace(hex="0" * 32))
    monkeypatch.setattr(patch_review.platform, "python_version", lambda: "fixture-python")
    monkeypatch.setattr(patch_review.platform, "platform", lambda: "fixture-platform")
    got = patch_review.review_patch(root, task="Keep existing behavior", requirements=requirements,
                                    search={"propose": False})
    if "assessment" in got:
        del got["assessment"]["scope"]["seconds"]
    return got


OFF_SETTINGS = [
    {"G6_DEFAULT_REQUIREMENT": spelling} for spelling in
    ("off", "ofF", "oFf", "oFF", "Off", "OfF", "OFf", "OFF")
] + [{"G6_W1_REVIEW": "OFF"}, {"G6_DEFAULT_REQUIREMENT": "OFF", "G6_W1_REVIEW": "oFf"}]


@pytest.mark.parametrize("settings", OFF_SETTINGS)
def test_off_spellings_and_both_switches_keep_every_empty_reply_field(recorded, monkeypatch, settings):
    root, state = recorded
    state["selected"] = []
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    fixture = Path(__file__).parents[1] / "harness/fixtures/w1_legacy_df12aed7.json"
    assert fixed_reply(monkeypatch, root, []) == json.loads(fixture.read_text(encoding="utf-8"))


@pytest.mark.parametrize("provenance", ["inferred", "model_hypothesis", "future_non_normative"])
@pytest.mark.parametrize("settings", OFF_SETTINGS)
def test_off_spellings_keep_every_reserved_reply_field(recorded, monkeypatch, settings, provenance):
    root, state = recorded
    state["selected"] = []
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    ordinary = patch_review.Requirement.model_construct(id="hypothesis", text="An idea", provenance=provenance)
    expected = fixed_reply(monkeypatch, root, [ordinary])
    assert expected["ok"] is True
    listed = (expected["assessment"]["scope"]["assumptions"] if provenance == "inferred"
              else expected["assessment"]["proposals"])
    assert len(listed) == 1 and listed[0]["id"] == "hypothesis"
    listed[0]["id"] = lane.DEFAULT
    reserved = ordinary.model_copy(update={"id": lane.DEFAULT})
    assert fixed_reply(monkeypatch, root, [reserved]) == expected


@pytest.mark.parametrize("ident", ["G6-DEFAULT-PRESERVE", " g6-default-preserve", "g6-default-preserve ",
                                   "\tg6-default-preserve\n"])
@pytest.mark.parametrize("provenance", ["inferred", "model_hypothesis", "future_non_normative"])
def test_listed_id_variants_cannot_impersonate_or_suppress_default(recorded, ident, provenance):
    item = patch_review.Requirement.model_construct(id=ident, text="An idea", provenance=provenance)
    assessment = lane.review(recorded, [item])
    assert [r["id"] for r in assessment["requirements"]] == [lane.DEFAULT]
    req = lane.preservation(assessment)
    assert req["origin"] == "default_preserve" and req["text"] != item.text
    assert req["status"] == patch_review.PASSED_ON_CHECKS


@pytest.mark.parametrize("form", ["dict", "validated", "constructed"])
def test_exact_reserved_non_normative_refusal_precedes_every_runner(recorded, form):
    root, state = recorded
    values = dict(id=lane.DEFAULT, text="An idea", provenance="inferred")
    item = (values if form == "dict" else patch_review.Requirement(**values) if form == "validated" else
            patch_review.Requirement.model_construct(**{**values, "provenance": "future_non_normative"}))
    got = patch_review.review_patch(root, task="Keep existing behavior", requirements=[item], search={"propose": False})
    assert got["warning_card"]["code"] == "G6_E_INPUT_VALIDATION"
    assert got["completion_state"] == "blocked-escalated" and "assessment" not in got
    assert state["calls"] == []


@pytest.mark.parametrize("count", [200, 201])
@pytest.mark.parametrize("reverse", [False, True])
def test_ceiling_has_a_positive_boundary_and_no_order_dependent_prefix(recorded, count, reverse):
    nodes = [lane.FILE + f"::test_baseline_{n}" for n in range(count)]
    if reverse:
        nodes.reverse()
    recorded[1]["patch"] = lane.result(nodes)
    recorded[1]["base"] = lane.result(nodes)
    assessment = lane.review(recorded)
    req = lane.preservation(assessment)
    if count == 200:
        assert assessment["outcome"] == patch_review.SUPPORTED, assessment["reasons"]
        assert {c["id"] for c in req["checks"]} == set(nodes)
    else:
        assert assessment["outcome"] != patch_review.SUPPORTED
        assert req["checks"] == [] and req["status"] == patch_review.NOT_ESTABLISHED
        assert any("more than 200 eligible nodes" in note for note in assessment["unknowns"])


def test_positive_preservation_control_stays_unverified(recorded):
    assessment = lane.review(recorded)
    assert assessment["outcome"] == patch_review.SUPPORTED
    issued = assessment["requirement_evidence"]
    assert issued["state"] == "qualified-draft"
    assert issued["certificate"]["state"] == "qualified-draft"
    assert issued["requirements"] and all(not r["checked"] for r in issued["requirements"])
