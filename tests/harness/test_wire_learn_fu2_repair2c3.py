# SPDX-License-Identifier: Apache-2.0
"""Repair 2 correction: alias content precedes missing mission authority."""
import pytest

from g6.workforce import api, bench, coding, coding_learning as cl

from . import test_wire_learn_fu_repair2 as fu2

world = fu2.world


def _guard(monkeypatch):
    fu2.r1._never_materialized_or_executed(monkeypatch)

    def never(*args, **kwargs):
        pytest.fail("refused replay reached materialization")

    monkeypatch.setattr(bench, "_materialize", never)


@pytest.mark.parametrize("alias", ["POLICY.py", "policy.py.", "policy.py ", "policy.py::$DATA"])
def test_replay_refuses_alias_before_missing_mission_grant(world, monkeypatch, alias):
    """Skipping the frozen-scope check would misreport the case alias as unapproved."""
    wf, _, _ = world
    mid, standard = fu2.r1._frozen(wf, {"policy.py": fu2.BASE})
    source = api.repository_dir(wf) / standard["repository"]
    snapshot = bench._repo(standard["snapshot"], wf.venture_id)
    trees = fu2._trees(source, snapshot)
    grants = fu2.r1._evidence(wf)
    _guard(monkeypatch)

    result = cl.replayer(wf, mid)(fu2.r1.PROBE, {alias: fu2.PATCH.decode()})

    assert result["executed"] is False
    assert result["reason"].startswith("G6_E_WORKFORCE_PROBE_CONTENT_CHANGED:")
    assert result["value"] is None and result["execution_id"] == ""
    assert "receipt" not in result
    assert fu2.r1._evidence(wf) == grants
    assert fu2._trees(source, snapshot) == trees
    assert coding.frozen(wf, mid) == standard


def test_close_unchanged_content_without_grant_reports_mission_not_allowed(world, monkeypatch):
    """Giving content-change precedence must preserve missing approval on unchanged bytes."""
    wf, mid, standard = world
    fu2.r1._active(wf, fu2.r1._key(standard))
    snapshot = bench._repo(standard["snapshot"], wf.venture_id)
    trees = fu2._trees(snapshot)
    assert fu2.r1._evidence(wf) == []
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": {"policy.py": fu2.BASE.decode()}}, "artifact_id": "patch", "run_id": "run"})
    _guard(monkeypatch)

    row = cl.at_close(wf, mid)

    assert "error" not in row
    [finding] = row["review"]["probes"]
    assert finding["status"] == cl.NOT_RUN
    assert finding["reason"] == (
        "G6_E_WORKFORCE_PROBE_EXECUTION_NOT_ALLOWED: No approval for this mission's patch "
        f"(mission {mid}); nothing ran.")
    assert finding["actual"] is None and finding["execution_id"] == ""
    assert cl.closed(wf, mid)["review"]["probes"] == [finding]
    assert fu2.r1._evidence(wf) == []
    assert fu2._trees(snapshot) == trees
    assert coding.frozen(wf, mid) == standard
