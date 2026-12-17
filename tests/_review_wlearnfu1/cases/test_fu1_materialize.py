"""Review wlearn-fu 1, question (a) and ruling d-1: the tree that runs must be the tree whose digest was compared with
the grant. The replay hashes (name, bytes) pairs, then writes each pair into the scratch copy. Names the platform's
file system treats as one file (case, trailing dot or space, the ::$DATA stream) are two entries in the digest and one
file on disk, so the bytes that run at policy.py are not the bytes the granted tree names there."""
import pytest

import fu1_helpers as h
from g6.workforce import api, coding_learning as cl

ALIASES = ["POLICY.py", "policy.py.", "policy.py ", "policy.py::$DATA"]


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    wf = api.bind(db_dir=tmp_path / "workforce")
    root = api.repository_dir(wf) / "frozen"
    root.mkdir(parents=True)
    (root / "policy.py").write_bytes(h.BASE)
    return wf, h.standard_for(wf, root, "a" * 40)


@pytest.mark.parametrize("alias", ALIASES, ids=["case", "trailing_dot", "trailing_space", "data_stream"])
def test_the_tree_that_runs_is_the_granted_tree(world, monkeypatch, alias):
    wf, standard = world
    h.activate_probe(wf)  # not needed by _replay; keeps the world identical to the close path
    granted = {"policy.py": h.BASE, alias: h.PATCH}
    from g6.workforce import coding
    from g6.workforce.decisions import principal
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 2): this digest-only grant for the alias tree is now
    # refused with its stable code and records nothing; the replay then runs nothing.
    with pytest.raises(ValueError, match="^G6_E_WORKFORCE_PROBE_CONTENT_CHANGED:"):
        coding.allow_execution(wf, {"repository": "project", "revision": "a" * 40, "digest": h.tree_digest(granted),
                                    "lines": ["review: the tree named in this grant"]}, reason="review",
                               decided_by="approver:Ada", principal=principal("approver:Ada", channel="approver"))
    assert list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)) == []
    seen = h.executing(monkeypatch)
    result = cl._replay(wf, standard, h.PROBE, {alias: h.PATCH.decode()})
    assert result["executed"] is False and seen == [] and result["reason"].startswith("G6_E_")


def test_junction_in_the_snapshot_never_materializes_its_target(world, tmp_path, monkeypatch):
    """Control (question a): a junction planted in the frozen snapshot after the grant. Reading through it to hash is
    allowed (ruling b); its target's bytes must not be written into a run directory or executed."""
    import subprocess
    from g6.workforce import bench
    wf, _ = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission over the same bytes, its
    # baseline granted through the door.
    mid, standard = h.frozen(wf, {"policy.py": h.BASE})
    granted = h.grant_through_door(wf, mid, standard)
    assert granted["digest"] == standard["baseline_digest"]
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "planted.py").write_bytes(b"raise SystemExit('outside bytes ran')\n")
    root = bench._repo(standard["snapshot"], wf.venture_id)
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "linked"), str(outside)], capture_output=True)
    if made.returncode != 0:
        pytest.skip("junction setup unavailable: " + made.stdout.decode(errors="replace"))
    seen = h.executing(monkeypatch)
    result = cl._replay(wf, standard, h.PROBE, {})
    assert seen == [] and result["executed"] is False
    assert result["reason"].startswith("G6_E_WORKFORCE_PROBE_CONTENT_CHANGED:")
