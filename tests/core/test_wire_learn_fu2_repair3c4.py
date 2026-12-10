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
