# SPDX-License-Identifier: Apache-2.0
"""Repair 3: exact granted bytes, filesystem alias decisions, and the existing MCP door."""
import asyncio
import builtins
import io
import os
from pathlib import Path

import pytest

from g6.learning import PromotionPolicy
from g6.workforce import api, bench, coding, coding_learning as cl

from . import test_wire_learn_fu_repair2 as fu2

world = fu2.world


@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("committed", [False, True], ids=["patch", "commit"])
def test_existing_mcp_grant_door_replays_the_change_at_close(tmp_path, monkeypatch, committed):
    """A grant for the committed change must authorize the bytes replayed by the original mission."""
    core = fu2._mcp_helpers()
    rig = core.Rig(tmp_path, monkeypatch)
    arguments = {**rig.arguments(), "objective": "Fix the retry logic in double."}

    async def call(tool, **args):
        async with rig.client() as client:
            return await core.finished(client, core.data(await client.call_tool(tool, args)))

    made = asyncio.run(call("g6_mission_create", **arguments))
    mid = made["mission_id"]
    assert made["status"] == "eliciting", made
    assert asyncio.run(call("g6_mission_clarify", mission_id=mid,
                            replay_semantics="not_applicable"))["status"] == "awaiting_plan"
    wf = rig.wf
    standard = coding.frozen(wf, mid)
    policy = PromotionPolicy(min_pairs=5, min_discordant=3, alpha=0.2)
    key = {k: standard["task_signature"][k] for k in fu2.r1.KEY}
    with cl.store(wf, promotion_policy=policy) as probes:
        theory = cl.propose(probes, key, {"module": "calc.py", "function": "double", "input": [3],
                                         "baseline_output": 7, "candidate_output": 6})
        variants = [cl.LabelledVariant({"calc.py": str(i)}, regression=i < 3,
                                       label_source={"kind": "hidden_evaluator", "run_id": str(i)}) for i in range(5)]
        decision = cl.validate(probes, theory.theory_id, variants, lambda probe, files: {
            "executed": True, "value": 6 if int(files["calc.py"]) < 3 else 7,
            "execution_id": "labelled-variant"}, policy=policy)
        cl.approve(probes, decision, lambda lines: "Ada")
    asyncio.run(call("g6_mission_confirm", mission_id=mid))
    (rig.repo / "calc.py").write_bytes(core.FIXED.encode())
    if committed:
        core._commit(rig.repo, {})
    rig.asked.clear()
    granted = asyncio.run(call("g6_mission_create", **arguments))
    assert "mission_id" in granted, granted
    assert len(rig.asked) == 1
    seen = fu2._observe(monkeypatch)
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": {"calc.py": core.FIXED}}, "artifact_id": "patch", "run_id": "run"})
    wf.missions.cancel(mid, reason="fixture closes the granted mission", actor="code")
    row = cl.at_close(wf, mid)
    [finding] = row["review"]["probes"]
    assert finding["status"] == cl.DISAGREES, finding
    assert finding["actual"] == 6
    assert len(seen) == 1 and seen[0]["calc.py"] == core.FIXED.encode()
    status = asyncio.run(call("g6_mission_status", mission_id=mid))
    assert status["learning"]["review"]["probes"] == [finding]


@pytest.mark.parametrize("names", [("aux.py",), ("pkg/con.py",), ("nul.txt",),
                                  ("strasse.py", "stra\u00dfe.py"), ("kelvin.py", "\u212aelvin.py")])
def test_literal_name_digest_is_grantable(world, monkeypatch, names):
    """Digest and grant must preserve spelling, including names casefold or device lists reject."""
    wf, _, standard = world
    root = bench._repo(standard["snapshot"], wf.venture_id)
    tree = {"policy.py": fu2.BASE, **{name: b"X = 1\n" for name in names}}
    for name, data in tree.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    monkeypatch.setattr(coding.repo_tests, "_git", lambda source, *args: (
        b"" if args[0] == "status" else standard["baseline_revision"].encode()))
    assert coding.content_digest(root) == fu2._expected(tree)
    assert bench._digest(root) == fu2._expected(tree)
    grant = api.allow_execution(wf, standard["snapshot"], lambda lines: "Ada")
    assert grant["digest"] == fu2._expected(tree)


@pytest.mark.skipif(os.name == "nt", reason="Git for Windows does not index device stems")
@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("name", ["aux.py", "pkg/con.py", "nul.txt"])
def test_posix_device_stem_repository_starts_normally(tmp_path, monkeypatch, name):
    core = fu2._mcp_helpers()
    rig = core.Rig(tmp_path, monkeypatch)
    core._commit(rig.repo, {name: "X = 1\n"})
    made = rig.create()
    assert made["status"] == "awaiting_plan", made


@pytest.mark.parametrize("baseline,alias", [("POLICY.py", "policy.py"), ("policymodule.py", "policy~1.py")],
                         ids=["case", "short_name"])
def test_filesystem_existing_entry_refuses_and_rolls_back_replay(world, monkeypatch, baseline, alias):
    """Simulate a filesystem alias at create, not a guessed string equivalence."""
    wf, mid, standard = world
    root = bench._repo(standard["snapshot"], wf.venture_id)
    (root / "policy.py").rename(root / baseline)
    standard = {**standard, "baseline_digest": fu2._expected({baseline: fu2.BASE}),
                "permissions": {"files": [alias]}}
    monkeypatch.setattr(coding, "frozen", lambda *args: standard)
    grant = api.allow_execution(wf, "project", lambda lines: "Ada", mission_id=mid,
                                files={alias: fu2.PATCH.decode()})
    assert grant["digest"] == fu2._expected({baseline: fu2.BASE, alias: fu2.PATCH})
    fu2.r1._active(wf)
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": {alias: fu2.PATCH.decode()}}, "artifact_id": "patch", "run_id": "run"})
    real_open, real_io_open = builtins.open, io.open
    cleanup_trees = []
    real_temporary = cl.tempfile.TemporaryDirectory

    class InspectCleanup(real_temporary):
        def __exit__(self, *args):
            cleanup_trees.append([p for p in Path(self.name).rglob("*") if p.is_file()])
            return super().__exit__(*args)

    def opening(delegate):
        def open_file(path, mode="r", *args, **kwargs):
            if not isinstance(path, int) and Path(path).name == alias and "x" in mode:
                assert (Path(path).parent / baseline).is_file(), "the first file must exist before its alias collides"
                raise FileExistsError("filesystem reports an alias")
            return delegate(path, mode, *args, **kwargs)
        return open_file

    monkeypatch.setattr(cl.tempfile, "TemporaryDirectory", InspectCleanup)
    monkeypatch.setattr(builtins, "open", opening(real_open))
    monkeypatch.setattr(io, "open", opening(real_io_open))
    seen = fu2._observe(monkeypatch)
    row = cl.at_close(wf, mid)
    [finding] = row["review"]["probes"]
    assert finding["status"] == cl.NOT_RUN, finding
    assert finding["reason"].startswith("G6_E_WORKFORCE_PROBE_CONTENT_CHANGED:")
    assert seen == []
    assert cleanup_trees == [[]], "exclusive-create failure left materialized files before scratch cleanup"


@pytest.mark.skipif(os.name != "nt", reason="Windows extended absolute path materialization")
@pytest.mark.parametrize("name", ["aux.py", "pkg/con.py", "nul.txt", "COM\u00b9.py", "LPT0", "tail. "])
def test_windows_device_stems_are_ordinary_extended_path_files(world, monkeypatch, name):
    wf, mid, standard = world
    tree = {"policy.py": fu2.BASE, name: b"X = 1\n"}
    monkeypatch.setattr(coding, "frozen", lambda *args: {**standard, "permissions": {"files": [name]}})
    grant = api.allow_execution(wf, "project", lambda lines: "Ada", mission_id=mid, files={name: "X = 1\n"})
    assert grant["digest"] == fu2._expected(tree)
    real_open = builtins.open
    writes = []

    def open_file(path, mode="r", *args, **kwargs):
        if "x" in mode or "w" in mode:
            writes.append((os.fspath(path), mode))
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", open_file)
    seen = []

    def observe(copy, *args, **kwargs):
        literal = Path("\\\\?\\" + os.fspath(copy))
        seen.append({p.relative_to(literal).as_posix(): p.read_bytes() for p in literal.rglob("*") if p.is_file()})
        return [True], {"execution_id": "literal-device-stem"}

    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    result = cl._replay(wf, standard, fu2.r1.PROBE, {name: "X = 1\n"})
    assert result["executed"] is True, result
    assert seen == [tree]
    assert len(writes) == 2
    assert all(path.startswith("\\\\?\\") and mode == "xb" for path, mode in writes)
