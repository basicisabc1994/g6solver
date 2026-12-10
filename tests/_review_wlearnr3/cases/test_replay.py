"""A grant's digest and replay must hash an unchanged tree in the same order."""
from contextlib import contextmanager
from pathlib import Path
import pytest
from g6.workforce import bench, coding_learning as cl
from .helpers import r1, world, h, active_for, frozen, grant_through_door


@pytest.mark.parametrize("names", [
    ("extra.py", "extra/helper.py"),
    ("Z_extra.py",),
], ids=["directory_prefix", "mixed_case"])
def test_matching_grant_for_unchanged_multifile_tree_replays(world, tmp_path, monkeypatch, names):
    wf, _, standard = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission over the fixture's bytes plus
    # the files the loop below writes (its writes are now the same bytes); the tree grant is made through the door.
    base = bench._repo(standard["snapshot"], wf.venture_id).joinpath("policy.py").read_bytes()
    mid, standard = frozen(wf, {"policy.py": base, **{name: b"REVIEW_OWNED = True\n" for name in names}})
    root = bench._repo(standard["snapshot"], wf.venture_id)
    for name in names:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"REVIEW_OWNED = True\n")
    standard = {**standard, "baseline_digest": bench._digest(root)}
    assert grant_through_door(wf, mid, standard)["digest"] == standard["baseline_digest"]
    observed = []
    @contextmanager
    def scratch(**kwargs):
        folder = tmp_path / "ordinary_scratch"
        folder.mkdir()
        yield str(folder)
    def observe(copy, module, function, inputs, scratch, **kwargs):
        observed.append(bench._digest(copy))
        scope = {}
        exec(compile((copy / module).read_bytes(), "review_owned.py", "exec"), scope)
        return [scope[function](inputs[0])], {"execution_id": "r3-fixture"}
    monkeypatch.setattr(cl.tempfile, "TemporaryDirectory", scratch)
    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    got = cl._replay(wf, standard, r1.PROBE, {})
    assert got["executed"] is True, ("unchanged approved content was refused", names, got)
    assert observed == [standard["baseline_digest"]]


@pytest.mark.usefixtures("declared_mcp_grants")
def test_close_uses_approved_patch_digest_without_rewriting_frozen_baseline(world, tmp_path, monkeypatch):
    from g6.workforce import coding
    wf, _, standard = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission over the fixture's bytes (the
    # probe is approved for its task key); both exact grants are made through the door.
    mid, standard = frozen(wf, {"policy.py": bench._repo(standard["snapshot"], wf.venture_id).joinpath(
        "policy.py").read_bytes()})
    active_for(wf, standard)
    variant = tmp_path / "approved_variant"
    variant.mkdir()
    # No newline: the base's write_text newline translation must not obscure the grant comparison.
    patch_text = "def accepts(x): return True"
    content = {"files": {"policy.py": patch_text}}
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": content, "sha256": cl.digest(content), "artifact_id": "fixture-patch", "run_id": "fixture-run"})
    (variant / "policy.py").write_bytes(patch_text.encode("utf-8"))
    patch_digest = bench._digest(variant)
    assert patch_digest != standard["baseline_digest"]
    for allowed, files in ((standard["baseline_digest"], {}), (patch_digest, {"policy.py": patch_text})):
        assert grant_through_door(wf, mid, standard, files)["digest"] == allowed
        # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-2): the patch row passes mission_id.
        assert coding.execution_allowed(wf, standard["repository"], standard["baseline_revision"], allowed,
                                        **({"mission_id": mid} if files else {}))
    calls = []
    @contextmanager
    def scratch(**kwargs):
        folder = tmp_path / "close_scratch"
        folder.mkdir()
        yield str(folder)
    def observe(copy, module, function, inputs, scratch, **kwargs):
        calls.append(bench._digest(copy))
        scope = {}
        exec(compile((copy / module).read_bytes(), "review_owned.py", "exec"), scope)
        return [scope[function](inputs[0])], {"execution_id": "r3-fixture"}
    monkeypatch.setattr(cl.tempfile, "TemporaryDirectory", scratch)
    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    cl.at_close(wf, mid)
    monkeypatch.setenv("G6_WORKFORCE_DB_DIR", str(wf.db_dir))
    got = h._call("g6_mission_status", mission_id=mid, detail="summary")
    assert coding.frozen(wf, mid)["baseline_digest"] == standard["baseline_digest"]
    assert "learning" in got, got
    assert calls == [patch_digest], ("even both exact grants cannot enable this changed patch's replay", got["learning"])
    assert got["learning"]["review"]["probes"][0]["status"] == cl.AGREES, got


def test_real_isolation_availability():
    import sys
    from g6.core import confine
    name, why = confine.backend(sys.executable)
    if name is None:
        pytest.skip("real isolation backend unavailable: " + why)
    assert name


def test_symlink_setup_when_permitted(world, tmp_path):
    wf, _, standard = world
    target = tmp_path / "review_owned.py"
    target.write_bytes(b"VALUE = True\n")
    link = tmp_path / "review_owned_link.py"
    try:
        link.symlink_to(target)
    except OSError as exc:
        pytest.skip("sandbox stopped reviewer-owned symlink setup: " + str(exc))
    assert link.read_bytes() == target.read_bytes()
