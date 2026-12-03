# SPDX-License-Identifier: Apache-2.0
"""Repair controls for enclosing activity fields and extended finding continuations."""
import pytest

from tests.harness import test_asserted_report as lane


@pytest.mark.parametrize("fault", ["kept", "wrong-label", "missing", "unfenced", "unattributed", "wrong-tail"])
def test_fu3_activity_requires_its_complete_enclosing_form(monkeypatch, fault):
    original = lane.render

    def changed(value):
        text = original(value)
        if value["evidence_status"] == "asserted":
            old, new = {
                "kept": ("; isolation `none`;", "; isolation `none`;"),
                "wrong-label": ("; isolation `none`;", "; unrelated `none`;"),
                "missing": ("; isolation `none`;", ";"),
                "unfenced": ("; isolation `none`;", "; isolation none;"),
                "unattributed": ("G6 did not run it", "caller run"),
                "wrong-tail": ("0.0 seconds.", "0.0 elapsed."),
            }[fault]
            text = text.replace(old, new)
            if fault == "unattributed":
                text += "\n- G6 did not run it."
        return text

    monkeypatch.setattr(lane, "render", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("activity")
    else:
        with pytest.raises(AssertionError, match="observed details missing|reported detail"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("activity")


@pytest.mark.parametrize("kind", ["static-finding", "proposed-reproduction", "confirmed-reproduction",
                                 "stated-reproduction", "regression-reproduction"])
@pytest.mark.parametrize("label", ["source digest", "note digest"])
@pytest.mark.parametrize("fault", ["reported", "unattributed", "unfenced", "extra-prose"])
def test_fu3_finding_extension_keeps_its_own_contract(monkeypatch, kind, label, fault):
    original = lane.render

    def changed(value):
        text = original(value)
        asserted = value["evidence_status"] == "asserted"
        prefix = "  - the agent reports " if asserted else (
            "  - Read from the files" if kind == "static-finding" else "  - Reproduce:")
        lines = text.splitlines()
        index = next(i for i, line in enumerate(lines) if line.startswith(prefix))
        field = ("Reported " + label if fault != "unattributed" else label.capitalize()) if asserted else "Observed " + label
        digest = "fresh-digest" if asserted and fault == "unfenced" else "`fresh-digest`"
        lines[index] += f" {field}: {digest}."
        if asserted and fault == "extra-prose":
            lines[index] += " Unrecognised continuation prose."
        return "\n".join(lines)

    monkeypatch.setattr(lane, "render", changed)
    if fault == "reported":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind)
    else:
        with pytest.raises(AssertionError, match="observed details missing|reported detail"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind)
