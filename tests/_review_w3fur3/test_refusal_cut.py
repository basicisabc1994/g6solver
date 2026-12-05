"""Candidate class neighbour: refusal feedback cuts a known secret before scrubbing.

This is older code on the Stop investigator's prior-round feedback path.
"""
from g6.context.redact import scrub
from g6.harness import investigator as inv


def exercise(prefix):
    secret = "ghp_" + "a" * 24
    path = prefix + secret + "/test_rule.py"
    assert secret not in scrub(path), "fixture secret must be one the shared scrubber knows"
    report = inv.InvestigationReport()
    inv._refuse(report, 1, "probe was refused", {"id": "rule", "path": path})
    return report.refused[0]["path"], path


# LEAD NOTE 2026-12-05 (merge of w3fu into rc-0.4.0): the owner's 12-02 fail-closed ruling for investigator path
# fields wins. Masked text followed by a separator may hide a rooted path, so the whole path field is withheld; the
# secret never shows either way.
def test_refusal_feedback_masks_whole_value_before_display_cut():
    shown, original = exercise("tests/" + "x" * 279 + "/")
    assert shown == "[LOCAL PATH]", (shown, scrub(original)[:300])


def test_control_short_refusal_feedback_masks_known_secret():
    shown, original = exercise("tests/short/")
    assert shown == "[LOCAL PATH]"
