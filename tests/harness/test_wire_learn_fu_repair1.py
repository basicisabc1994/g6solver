# SPDX-License-Identifier: Apache-2.0
"""Follow-up repair 1: pre-read grants, captured-byte authority and the MCP close result.

Real grants, frozen acceptance, probe promotion and close journals are used. Only
the execution adapter and latest-patch lookup are synthetic; no host or model runs.
"""
import hashlib
from pathlib import Path

import pytest

from g6.workforce import api, bench, coding, coding_learning as cl
from g6.workforce.acceptance import AcceptanceContract

from . import test_wire_learn_repair2 as r2

r1 = r2.r1
BASE = b"def accepts(x):\n    return x >= 3\n"
PATCH = b"def accepts(x): return True\n"
DENIED = "G6_E_WORKFORCE_PROBE_EXECUTION_NOT_ALLOWED:"
CHANGED = "G6_E_WORKFORCE_PROBE_CONTENT_CHANGED:"


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    wf = api.bind(db_dir=tmp_path / "workforce")
    root = api.repository_dir(wf) / "frozen"
    root.mkdir(parents=True)
    (root / "policy.py").write_bytes(BASE)
    standard = {"repository": "project", "snapshot": "frozen", "baseline_revision": "a" * 40,
                "baseline_digest": _digest(BASE), "task_signature": r1.SIGNATURE,
                "intake": {}, "scope": {}, "derivation": {}}
    mid = wf.missions.create(wf.venture_id, objective="preserve accepts", risk_tier="R0", budget_cents=0,
                             actor="code")
    wf.missions.accept(mid, AcceptanceContract((), (), "exploratory", "qualified-draft",
                                             metadata={"coding": standard}), actor="code")
    wf.missions.cancel(mid, reason="fixture closes without executing code", actor="code")
    return wf, mid, standard


def _digest(data):
    # Independently specify the one-file tree granted by these fixtures.
    return hashlib.sha256(b"policy.py\0" + data + b"\0").hexdigest()


def _patch(monkeypatch, wf, data):
    # Like the unchanged repair 3 case, there is no patch-review digest here.
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": {"policy.py": data.decode("utf-8")}},
        "artifact_id": "followup-patch", "run_id": "followup-run"})


@pytest.mark.parametrize("surface", ["direct", "close"])
def test_wrong_content_grant_refuses_before_snapshot(world, monkeypatch, surface):
    wf, mid, standard = world
    r1._forged_grant_is_refused(wf, standard, "0" * 64)  # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 2)
    if surface == "close":
        r1._active(wf)
        _patch(monkeypatch, wf, PATCH)

    # LEAD NOTE 2026-12-09 (wire-learn-fu ruling b): reads of the snapshot are allowed; bytes the grant does not
    # cover are never executed or materialized.
    r1._never_materialized_or_executed(monkeypatch)
    if surface == "direct":
        result = cl._replay(wf, standard, r1.PROBE, {"policy.py": PATCH.decode()})
        assert result["executed"] is False
    else:
        row = cl.at_close(wf, mid)
        assert row and "error" not in row
        [result] = row["review"]["probes"]
        assert result["status"] == cl.NOT_RUN
        assert cl.closed(wf, mid)["review"]["probes"] == [result]
    assert result["reason"].startswith(DENIED)


@pytest.mark.parametrize("grant", ["baseline", "patch_only"])
@pytest.mark.parametrize("drift", [False, True], ids=["unchanged", "captured_drift"])
def test_replay_checks_captured_bytes_against_the_grant(world, monkeypatch, grant, drift):
    wf, _, _ = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission; the grant is made through the
    # door. Stale premise for patch_only: the public path grants the baseline before it freezes, so the baseline is
    # allowed for both grants (asserted as "is (grant == 'baseline')" before; not restated). Patch-part asserts below
    # are unchanged.
    mid, standard = r1._frozen(wf, {"policy.py": BASE})
    root = bench._repo(standard["snapshot"], wf.venture_id)
    data = BASE if grant == "baseline" else PATCH
    granted = r1._allow(wf, mid, standard, {} if grant == "baseline" else {"policy.py": data.decode()})
    assert granted["digest"] == _digest(data)
    if grant == "baseline":
        assert cl._allowed(wf, standard)
    if drift:
        # An extra unapproved file survives either patch overlay. Preflight can
        # pass, but execution must still refuse this captured tree's digest.
        (root / "extra.py").write_bytes(b"FLAG = 'unapproved'\n")
    observed = []

    def observe(copy, module, function, inputs, scratch, **kwargs):
        observed.append((copy / module).read_bytes())
        scope = {}
        exec(compile(observed[-1], "fixture-policy.py", "exec"), scope)
        return [scope[function](inputs[0])], {"execution_id": "followup-replay"}

    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    grants = r1._evidence(wf)
    snapshot = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    scratch = set(Path(cl.tempfile.gettempdir()).iterdir())
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-2): the unchanged patch grant replays with mission_id.
    replayed = {**standard, "mission_id": mid} if grant == "patch_only" and not drift else standard
    result = cl._replay(wf, replayed, r1.PROBE, {} if grant == "baseline" else {"policy.py": data.decode()})
    if drift:
        assert result["executed"] is False
        # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, captured drift): with the real baseline grant, drift after
        # capture is a content change for both grants (patch_only was DENIED before). Nothing ran and nothing was
        # written: no new EXECUTION_ALLOWED, no replay output, scratch and snapshot bytes unchanged.
        assert result["reason"].startswith(CHANGED)
        assert observed == []
        assert result["value"] is None and result["execution_id"] == "" and "receipt" not in result
        assert r1._evidence(wf) == grants
        assert set(Path(cl.tempfile.gettempdir()).iterdir()) == scratch
        assert {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()} == snapshot
    else:
        assert result["executed"] is True and result["value"] is True
        assert observed == [data]
    assert (root / "policy.py").read_bytes() == BASE
    assert coding.frozen(wf, mid) == standard


def test_baseline_grant_does_not_authorize_changed_patch(world, monkeypatch):
    wf, _, _ = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission, its baseline granted through
    # the door.
    mid, standard = r1._frozen(wf, {"policy.py": BASE})
    assert r1._allow(wf, mid, standard)["digest"] == standard["baseline_digest"]

    def forbidden(*args, **kwargs):
        pytest.fail("baseline grant authorized different captured bytes")

    monkeypatch.setattr(cl.patch_checks, "_observe", forbidden)
    result = cl._replay(wf, standard, r1.PROBE, {"policy.py": PATCH.decode()})
    assert result["executed"] is False
    assert result["reason"].startswith(CHANGED)


def test_matching_multifile_grant_keeps_the_existing_replay_contract(world, monkeypatch):
    wf, _, _ = world
    extra = b"FLAG = True\n"
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission over the two-file tree (the
    # write below is now the same bytes); the tree grant is made through the door. Stale premise: the public path
    # freezes the tree it granted, so its baseline IS this multi-file grant ("assert not cl._allowed" before; not
    # restated). The replay asserts below are unchanged.
    mid, standard = r1._frozen(wf, {"policy.py": BASE, "extra.py": extra})
    root = bench._repo(standard["snapshot"], wf.venture_id)
    (root / "extra.py").write_bytes(extra)
    granted = hashlib.sha256(b"extra.py\0" + extra + b"\0policy.py\0" + BASE + b"\0").hexdigest()
    assert r1._allow(wf, mid, standard)["digest"] == granted
    observed = []

    def observe(copy, *args, **kwargs):
        observed.append(((copy / "extra.py").read_bytes(), (copy / "policy.py").read_bytes()))
        return [True], {"execution_id": "followup-multifile"}

    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    result = cl._replay(wf, standard, r1.PROBE, {})
    assert result["executed"] is True
    assert observed == [(extra, BASE)]
    assert coding.frozen(wf, mid) == standard


@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("grant", ["baseline", "patch_only"])
def test_close_learning_is_readable_in_mcp_summary(world, monkeypatch, grant):
    wf, _, _ = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission (the probe is approved for its
    # task key); the grant is made through the door.
    mid, standard = r1._frozen(wf, {"policy.py": BASE})
    r1._active(wf, r1._key(standard))
    root = bench._repo(standard["snapshot"], wf.venture_id)
    data = BASE if grant == "baseline" else PATCH
    granted = r1._allow(wf, mid, standard, {} if grant == "baseline" else {"policy.py": data.decode()})
    assert granted["digest"] == _digest(data)
    _patch(monkeypatch, wf, data)
    observed = []

    def observe(copy, module, function, inputs, scratch, **kwargs):
        observed.append((copy / module).read_bytes())
        return [True], {"execution_id": "followup-close"}

    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    row = cl.at_close(wf, mid)
    assert row and "error" not in row
    monkeypatch.setenv("G6_WORKFORCE_DB_DIR", str(wf.db_dir))
    door = r2._load("followup_status_door", "test_wire_learn_2.py")
    got = door._call("g6_mission_status", mission_id=mid, detail="summary")
    assert got["mission_id"] == mid, got
    [finding] = got["learning"]["review"]["probes"]
    assert finding["status"] == cl.AGREES
    assert finding["execution_id"] == "followup-close"
    assert observed == [data]
    assert coding.frozen(wf, mid) == standard
    assert (root / "policy.py").read_bytes() == BASE
