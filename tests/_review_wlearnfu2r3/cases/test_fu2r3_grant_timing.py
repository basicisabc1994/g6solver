"""Review wlearn-fu2 3, (c) and (d): what follows the patch grant that repair 3 moved after the review.

(c) api.submit_patch keeps refusals of its own after the grant: the runtime's size cap (runs.MAX_ARTIFACT_BYTES,
checked "before any attempt opens") and its nothing-is-waiting check (a mission cancelled while the review ran). Each
ends the submission with nothing submitted, while the grant recorded just before it stays.
(d) after a post-grant edit the reply must still name the granted captured digest and disclose the difference; the
closing snapshot that decides the disclosure (mission.py:463) can raise after the submission, and the whole reply
then becomes a refusal.

Real mission.submit, MCP server, dialog and grant records; the Rig stands in for the review, as the lane does.
"""
import pytest

from g6.core.ledger import digest
from g6.harness import patch_review
from g6.workforce import api, repo_tests
from g6.workforce.runs import MAX_ARTIFACT_BYTES

import fu2r3_helpers as h

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


def test_a_patch_the_mission_refuses_as_too_large_leaves_no_grant(tmp_path, monkeypatch):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    (rig.repo / "calc.py").write_bytes((helpers.FIXED + "# " + "x" * (MAX_ARTIFACT_BYTES + 1024) + "\n").encode())
    monkeypatch.setattr(api, "submit_patch", h.REAL_SUBMIT)
    before, attempts = h.grants(rig.wf), rig.wf.ledger.attempts(mid, "patch")
    got = h.submit(helpers, rig, mid)
    # LEAD NOTE 2026-12-11 (wlearn-fu3 completion): non-vacuous: the submission really reached the consent dialog.
    assert rig.asked, f"no submission reached the consent dialog: {h.said(got)!r}"
    assert "too large" in str(got), h.said(got)
    assert rig.wf.ledger.attempts(mid, "patch") == attempts
    new = h.new_grants(rig.wf, before, mid)
    assert not new, (f"the mission refused the submission ({h.said(got)!r}), nothing was submitted, yet the patch "
                     f"grant recorded just before it stays: {[g['digest'][:12] for g in new]}")


def test_a_mission_cancelled_while_its_review_ran_records_no_grant(tmp_path, monkeypatch):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    monkeypatch.setattr(api, "submit_patch", h.REAL_SUBMIT)
    stood_in = patch_review.review_patch

    reviewed = []

    def review_then_cancel(repo, **kwargs):
        reviewed.append(repo)
        found = stood_in(repo, **kwargs)
        rig.wf.missions.cancel(mid, reason="the person stopped it", actor="human")
        return found

    monkeypatch.setattr(patch_review, "review_patch", review_then_cancel)
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    # LEAD NOTE 2026-12-11 (wlearn-fu3 completion): non-vacuous: the submission really ran its review.
    assert reviewed, f"no submission reached the review: {h.said(got)!r}"
    assert rig.wf.missions.get(mid)["status"] == "cancelled"
    assert (got.get("mission") or got).get("completion_state") == "blocked-escalated", h.said(got)
    new = h.new_grants(rig.wf, before, mid)
    assert not new, (f"the mission was cancelled while the review ran and refused the submission "
                     f"({h.said(got.get('mission') or got)!r}), yet a patch grant was recorded after the review: "
                     f"{[g['digest'][:12] for g in new]}")


def _edit_after_grant(monkeypatch, edit):
    real = api.allow_execution

    def allow(*args, **kwargs):
        got = real(*args, **kwargs)
        edit()
        return got

    monkeypatch.setattr(api, "allow_execution", allow)


def test_a_post_grant_edit_that_stops_the_closing_snapshot_still_reports_the_submission(tmp_path, monkeypatch):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)

    def vendor():   # the agent vendors a library as an embedded repository (git records a gitlink)
        nested = rig.repo / "vendor"
        nested.mkdir()
        (nested / "lib.py").write_text("X = 1\n", encoding="utf-8")
        h.git(nested, "init", "-q")
        h.git(nested, "add", ".")
        h.git(nested, "commit", "-qm", "lib")
        h.git(rig.repo, "add", "vendor")

    _edit_after_grant(monkeypatch, vendor)
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    # LEAD NOTE 2026-12-11 (wlearn-fu3 completion): non-vacuous (a submission must really happen), and restated per
    # the FU2R3-1 ruling: an unreadable live tree is never "differs"; the reply completes (qualified-draft, not a
    # refusal) with the captured digest and a disclosure that the live tree could not be read.
    assert rig.submitted and rig.asked, f"no submission happened: {h.said(got)!r}"
    assert rig.submitted == [{"calc.py": helpers.FIXED}]
    granted = [g["digest"] for g in h.new_grants(rig.wf, before, mid)]
    text = str(got)
    assert got.get("completion_state") == "qualified-draft", (
        f"the captured patch was submitted ({len(rig.submitted)} submission) under a new grant, but after a post-grant "
        f"edit the reply is not a completed submission: {h.said(got)!r}")
    assert (got.get("mission") or {}).get("completion_state") == "qualified-draft", h.said(got)
    assert len(granted) == 1 and granted[0] in text, f"the reply lacks the captured digest: {h.said(got)!r}"
    assert "live tree could not be read" in text, f"no could-not-be-read disclosure: {h.said(got)!r}"
    assert "differs" not in text, f"an unreadable live tree was reported as differing: {h.said(got)!r}"


@pytest.mark.parametrize("edited", [False, True])
def test_control_disclosure_follows_the_live_tree(tmp_path, monkeypatch, edited):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    if edited:
        _edit_after_grant(monkeypatch, lambda: (rig.repo / "calc.py").write_bytes(b"def double(x):\n    return 2 * x\n"))
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    granted = [g["digest"] for g in h.new_grants(rig.wf, before, mid)]
    text = str(got)
    assert len(granted) == 1 and granted[0] in text, h.said(got)
    assert ("differs from the live tree" in text) is edited
    assert digest(repo_tests.snapshot(rig.repo)) not in text
