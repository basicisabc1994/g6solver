# SPDX-License-Identifier: Apache-2.0
"""FU2 repair 3 correction 4: check live freshness before recording consent."""
import pytest

from g6.mcp import mission
from g6.workforce import api, coding

from . import test_wire_learn_fu2_repair2 as prior

project = prior.project


def test_raising_precondition_records_no_grant(project):
    _, rig, mid, _ = project
    wf = rig.wf
    patch = mission._patch_execution(wf, rig.repo, mid)
    before = prior._grants(wf)
    refusal = ValueError("fixture precondition refused")
    approved = []

    def approve(lines):
        approved.append(lines)
        return "Fixture person"

    def refuse():
        assert approved == [patch["terms"]["lines"]]
        assert prior._grants(wf) == before
        raise refusal

    with pytest.raises(ValueError) as caught:
        api.allow_execution(wf, patch["repository"], approve, mission_id=mid,
                            files=patch["files"], before_record=refuse)

    assert caught.value is refusal
    assert prior._grants(wf) == before


def test_none_precondition_preserves_patch_grant(project):
    _, rig, mid, _ = project
    wf = rig.wf
    patch = mission._patch_execution(wf, rig.repo, mid)
    before = prior._grants(wf)

    got = api.allow_execution(wf, patch["repository"], lambda lines: "Fixture person",
                              mission_id=mid, files=patch["files"], before_record=None)

    grants = prior._grants(wf)
    assert len(grants) == len(before) + 1
    assert got == {key: patch["terms"][key] for key in ("repository", "revision", "digest")}
    [grant] = [row["detail"] for row in grants if row["detail"].get("mission_id") == mid]
    assert grant["lines"] == patch["terms"]["lines"]
    assert grant["decided_by"] == "approver:Fixture person"
    assert coding.execution_allowed(wf, got["repository"], got["revision"], got["digest"], mission_id=mid)


def test_decline_precedes_precondition(project):
    _, rig, mid, _ = project
    wf = rig.wf
    patch = mission._patch_execution(wf, rig.repo, mid)
    before = prior._grants(wf)

    def never():
        pytest.fail("a declined grant reached its recording precondition")

    with pytest.raises(api.NotConfirmed):
        api.allow_execution(wf, patch["repository"], lambda lines: None, mission_id=mid,
                            files=patch["files"], before_record=never)

    assert prior._grants(wf) == before


def test_mcp_edit_inside_allow_execution_records_no_grant(project, monkeypatch):
    core, rig, mid, _ = project
    wf = rig.wf
    before = prior._grants(wf)
    state = wf.missions.get(mid), wf.missions.events(mid), wf.ledger.attempts(mid, "patch")
    real_allow = api.allow_execution

    def edit_before_grant(*args, **kwargs):
        (rig.repo / "calc.py").write_bytes(b"def double(x):\n    return 2 * x\n")
        return real_allow(*args, **kwargs)

    monkeypatch.setattr(api, "allow_execution", edit_before_grant)
    got = prior._submit(core, rig, mid)

    assert got["completion_state"] == "blocked-escalated"
    assert "new patch execution grant" in str(got)
    assert prior._grants(wf) == before
    assert rig.submitted == []
    assert (wf.missions.get(mid), wf.missions.events(mid), wf.ledger.attempts(mid, "patch")) == state
    assert mission.submission_execution(mid, str(rig.repo)).get("lines")


def test_runtime_order_shown_review_confirm_precondition_grant_run(project, monkeypatch):
    # LEAD NOTE 2026-12-10 (wlearn-fu2 correction 4): this node restates test_consent_binding.py's textual
    # "api.allow_execution(" before "review_reply.review(" clause for g6_mission_submit as a RUNTIME call sequence.
    # The dialog shows the lines; the review runs on the captured patch (case (b) needs it before the grant);
    # the approver confirms the shown lines; the freshness precondition runs; only then is the grant recorded,
    # and only then does the mission run the submission.
    from g6.mcp import review_reply

    core, rig, mid, _ = project
    seen = []

    async def handler(message, response_type, params, context):
        seen.append("shown")
        return await core.named(message, response_type, params, context)

    real_bound = mission._bound

    def bound(lines, who):
        approve = real_bound(lines, who)

        def confirm(current):
            got = approve(current)
            seen.append("confirm" if got else "refused")
            return got
        return confirm

    def spy(name, real):
        def call(*args, **kwargs):
            seen.append(name)
            return real(*args, **kwargs)
        return call

    real_allow = api.allow_execution

    def allow(*args, **kwargs):
        if kwargs.get("before_record") is not None:
            kwargs["before_record"] = spy("precondition", kwargs["before_record"])
        return real_allow(*args, **kwargs)

    monkeypatch.setattr(mission, "_bound", bound)
    monkeypatch.setattr(review_reply, "review", spy("review", review_reply.review))
    monkeypatch.setattr(api, "allow_execution", allow)
    monkeypatch.setattr(coding, "allow_execution", spy("grant", coding.allow_execution))
    monkeypatch.setattr(api, "submit_patch", spy("run", api.submit_patch))
    got = prior._submit(core, rig, mid, handler=handler)

    assert got["completion_state"] != "blocked-escalated", got
    assert seen == ["shown", "review", "confirm", "precondition", "grant", "run"]
