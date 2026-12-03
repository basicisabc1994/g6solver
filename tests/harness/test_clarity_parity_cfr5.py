# SPDX-License-Identifier: Apache-2.0
"""CFR5 controls for structural attribution and complete run-name values."""
from copy import deepcopy

import pytest

from tests.harness import test_asserted_report as lane


@pytest.mark.parametrize("prefix", ["Unrelated value: reported", "Unrelated value: reports",
                                  "Unrelated value: G6 did not run it", "Unrelated prose reported"])
@pytest.mark.parametrize("fault", ["kept", "unattributed"])
def test_cfr5_only_the_digest_label_attributes_its_value(monkeypatch, prefix, fault):
    original = lane.completion_report

    def changed(value, review):
        text = original(value, review)
        if value["evidence_status"] == "observed_by_g6":
            return text.replace("## What the reviews found", "## What the reviews found\n"
                                "- Source digest: `fresh-digest`.")
        label = "Reported source digest" if fault == "kept" else "Source digest"
        return text.replace("- Reported reason:", f"- {prefix}; {label}: `fresh-digest`.\n- Reported reason:")

    monkeypatch.setattr(lane, "completion_report", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")
    else:
        with pytest.raises(AssertionError, match="reported detail lacks attribution"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("name", ["plain run", "reported verdict: x", "source digest: x", "note digest is x",
                                 "run `quoted`", "x: `inner`", "run: `nested` rest",
                                 "reported verdict: x: `inner`"])
@pytest.mark.parametrize("fault", ["kept", "dropped", "unattributed", "unfenced"])
def test_cfr5_complete_run_name_keeps_its_position(monkeypatch, name, fault):
    from g6.harness.patch_report import _INERT, _inert

    inert = bool(_INERT.fullmatch(name)) and name == name.strip()
    shown = _inert(name)
    original = lane.render
    seen = []

    def changed(value):
        value = deepcopy(value)
        value["scope"]["checks_run"][0]["check"] = name
        seen.append(value["evidence_status"])
        text = original(value)
        if value["evidence_status"] == "asserted":
            if fault == "dropped":
                text = text.replace(f"**Tested:** {shown}:", "**Tested:** another run:")
            elif fault == "unattributed":
                text = text.replace("the agent reports 139 passed; G6 did not run it; reported verdict:",
                                    "139 passed; verdict:")
                text = text.replace("## For you to decide", "## For you to decide\n- G6 did not run it.")
            elif fault == "unfenced":
                text = text.replace(f"**Tested:** {shown}:", f"**Tested:** {name}:")
        return text

    monkeypatch.setattr(lane, "render", changed)
    if fault == "kept" or fault == "unfenced" and inert:
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("run")
    else:
        with pytest.raises(AssertionError, match="observed details missing|reported detail"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("run")
    assert seen == ["observed_by_g6", "asserted"]
