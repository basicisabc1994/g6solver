"""Review-2 candidates, not reproduced findings while pytest is sandbox-limited.

The legacy path lists non-normative requirements; their IDs do not affect the
assessed standard. Both calls use only the committed recorded offline fixture.
No host, repository subprocess, network, or model is requested by these nodes.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import patch_review
from tests.harness import test_w1_preserve as lane


DEFAULT = "g6-default-preserve"
recorded = lane.recorded


def fixed_review(monkeypatch, root, requirement):
    monkeypatch.setattr(patch_review.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(patch_review.uuid, "uuid4", lambda: SimpleNamespace(hex="0" * 32))
    monkeypatch.setattr(patch_review.platform, "python_version", lambda: "fixture-python")
    monkeypatch.setattr(patch_review.platform, "platform", lambda: "fixture-platform")
    reply = patch_review.review_patch(root, task="Keep existing behavior", requirements=[requirement],
                                      search={"propose": False})
    if "assessment" in reply:
        reply["assessment"]["scope"].pop("seconds")
    return reply


@pytest.mark.parametrize("setting", ["G6_DEFAULT_REQUIREMENT", "G6_W1_REVIEW"])
@pytest.mark.parametrize("provenance", ["inferred", "model_hypothesis", "future_non_normative"])
def test_off_switch_keeps_legacy_listed_reserved_id(recorded, monkeypatch, setting, provenance):
    """Candidate: the new unconditional ID guard defeats the legacy off path."""
    root, state = recorded
    state["selected"] = []
    monkeypatch.setenv(setting, "off")
    ordinary = patch_review.Requirement.model_construct(
        id="ordinary-hypothesis", text="Unconfirmed hypothesis", provenance=provenance)
    expected = fixed_review(monkeypatch, root, ordinary)
    assert expected["ok"] is True and "assessment" in expected, expected
    listed = (expected["assessment"]["scope"]["assumptions"] if provenance == "inferred"
              else expected["assessment"]["proposals"])
    assert len(listed) == 1 and listed[0]["id"] == ordinary.id
    # At df12aed7 the non-normative ID is copied only into the listed item. It
    # never enters requirements, the issuer standard, or any assessed check ID.
    listed[0]["id"] = DEFAULT
    reserved = patch_review.Requirement.model_construct(
        id=DEFAULT, text=ordinary.text, provenance=provenance)
    got = fixed_review(monkeypatch, root, reserved)
    assert got == expected


@pytest.mark.parametrize("setting", ["G6_DEFAULT_REQUIREMENT", "G6_W1_REVIEW"])
def test_control_off_switch_empty_request_matches_committed_legacy_reply(recorded, monkeypatch, setting):
    root, state = recorded
    state["selected"] = []
    monkeypatch.setenv(setting, "off")
    monkeypatch.setattr(patch_review.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(patch_review.uuid, "uuid4", lambda: SimpleNamespace(hex="0" * 32))
    monkeypatch.setattr(patch_review.platform, "python_version", lambda: "fixture-python")
    monkeypatch.setattr(patch_review.platform, "platform", lambda: "fixture-platform")
    expected = json.loads((Path(__file__).parents[1] / "harness/fixtures/w1_legacy_df12aed7.json")
                          .read_text(encoding="utf-8"))
    got = patch_review.review_patch(root, task="Keep existing behavior", requirements=[],
                                    search={"propose": False})
    del got["assessment"]["scope"]["seconds"]
    assert got == expected
