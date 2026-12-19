# SPDX-License-Identifier: Apache-2.0
"""Repair 3 correction: literal writes must identify the file ordinary execution opens."""
import builtins
import asyncio
import io
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.learning import PromotionPolicy
from g6.workforce import api, bench, coding, coding_learning as cl

from . import test_wire_learn_fu_repair2 as fu2
from . import test_wire_learn_fu_repair3 as fu3

world = fu2.world
CHANGED = "G6_E_WORKFORCE_PROBE_CONTENT_CHANGED:"


@pytest.mark.usefixtures("declared_mcp_grants")
def test_clean_tree_still_replays_through_existing_mcp_door(tmp_path, monkeypatch):
    # Reuse the complete create -> clarify -> submit consent -> patch -> close -> MCP status
    # scenario. Its execution adapter reads ordinary paths and evaluates the patched function.
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-4): via the restated MCP door scenario.
    fu3.test_existing_mcp_grant_door_replays_the_change_at_close(tmp_path, monkeypatch, committed=False)


def _identity(stat):
    return stat.st_dev, stat.st_ino


def _assert_ordinary_identity(copy, tree):
    for name, data in tree.items():
        with open(bench._literal_path(copy / name), "rb") as literal, open(copy / name, "rb") as ordinary:
            assert _identity(os.fstat(literal.fileno())) == _identity(os.fstat(ordinary.fileno()))
            assert ordinary.read() == data


@pytest.mark.skipif(os.name != "nt", reason="Windows literal versus ordinary path semantics")
@pytest.mark.parametrize("name", ["policy.py.", "policy.py ", "aux.py", "con.py", "pkg/con.py"])
def test_windows_name_is_identical_through_ordinary_path_or_refused(tmp_path, name):
    copy = tmp_path / "repo"
    copy.mkdir()
    tree = {"a/first.py": b"FIRST = True\n", name: b"VALUE = 1\n"}
    try:
        bench._materialize(copy, tree.items())
    except ValueError as exc:
        assert str(exc).startswith(CHANGED)
        assert list(bench._literal_path(copy).iterdir()) == [], "refusal left entries from the write"
    else:
        _assert_ordinary_identity(copy, tree)
        assert name not in ("policy.py.", "policy.py "), "ordinary Win32 paths translate these names"


@pytest.mark.skipif(os.name != "nt", reason="Windows aliases and streams")
@pytest.mark.parametrize("names", [
    ("POLICY.py", "policy.py"),
    ("pkg/one.py", "PKG/two.py"),
    ("pkg/policy.py", "pkg\\policy.py"),
    ("policy.py", "policy.py:stream"),
], ids=["case_file", "case_directory", "backslash", "stream"])
def test_windows_collapsed_or_stream_tree_is_refused_and_removed(tmp_path, names):
    copy = tmp_path / "repo"
    copy.mkdir()
    tree = {"a/first.py": b"FIRST = True\n", **{name: b"VALUE = 1\n" for name in names}}
    with pytest.raises(ValueError, match=CHANGED):
        bench._materialize(copy, tree.items())
    assert list(bench._literal_path(copy).iterdir()) == []


def _ordinary_stat_fault(monkeypatch, name, fault):
    """Fault only the ordinary read handle's stat, keeping literal writes and rollback real."""
    real_open, real_fstat = builtins.open, os.fstat
    ordinary_fds = set()

    def opening(path, mode="r", *args, **kwargs):
        stream = real_open(path, mode, *args, **kwargs)
        if (not isinstance(path, int) and Path(path).name == name and mode == "rb"
                and not os.fspath(path).startswith("\\\\?\\")):
            ordinary_fds.add(stream.fileno())
        elif hasattr(stream, "fileno"):
            ordinary_fds.discard(stream.fileno())
        return stream

    def stat(fd):
        actual = real_fstat(fd)
        if fd not in ordinary_fds:
            return actual
        if fault == "stat_error":
            raise OSError("ordinary file identity unavailable")
        return SimpleNamespace(st_dev=actual.st_dev + (fault == "device"),
                               st_ino=actual.st_ino + (fault == "inode"))

    monkeypatch.setattr(builtins, "open", opening)
    monkeypatch.setattr(os, "fstat", stat)


@pytest.mark.parametrize("fault", ["device", "inode", "stat_error"])
def test_ordinary_identity_failure_refuses_and_rolls_back_all_created_entries(tmp_path, monkeypatch, fault):
    copy = tmp_path / "repo"
    copy.mkdir()
    (copy / "keep").mkdir()
    _ordinary_stat_fault(monkeypatch, "policy.py", fault)
    with pytest.raises(ValueError, match=CHANGED):
        bench._materialize(copy, [("a/first.py", b"FIRST = True\n"), ("new/policy.py", fu2.BASE)])
    assert sorted(p.name for p in copy.iterdir()) == ["keep"]
    assert list((copy / "keep").iterdir()) == []


def test_ordinary_open_failure_refuses_and_rolls_back(tmp_path, monkeypatch):
    copy = tmp_path / "repo"
    copy.mkdir()
    real_open = builtins.open

    def opening(path, mode="r", *args, **kwargs):
        if not isinstance(path, int) and Path(path).name == "policy.py" and mode == "rb":
            raise OSError("ordinary path cannot be opened")
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", opening)
    with pytest.raises(ValueError, match=CHANGED):
        bench._materialize(copy, [("a/first.py", b"FIRST = True\n"), ("new/policy.py", fu2.BASE)])
    assert list(copy.iterdir()) == []


def test_close_identity_mismatch_records_refusal_and_never_executes(world, monkeypatch):
    wf, _, _ = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission (the probe is approved for its
    # task key), its baseline granted through the door.
    mid, standard = fu2.r1._frozen(wf, {"policy.py": fu2.BASE})
    assert fu2.r1._allow(wf, mid, standard)["digest"] == fu2._expected({"policy.py": fu2.BASE})
    fu2.r1._active(wf, fu2.r1._key(standard))
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": {}}, "artifact_id": "patch", "run_id": "run"})
    _ordinary_stat_fault(monkeypatch, "policy.py", "inode")
    cleanup_trees = []
    real_temporary = cl.tempfile.TemporaryDirectory

    class InspectCleanup(real_temporary):
        def __exit__(self, *args):
            cleanup_trees.append(list(bench._literal_path(Path(self.name) / "repo").iterdir()))
            return super().__exit__(*args)

    monkeypatch.setattr(cl.tempfile, "TemporaryDirectory", InspectCleanup)
    seen = fu2._observe(monkeypatch)
    row = cl.at_close(wf, mid)
    [finding] = row["review"]["probes"]
    assert finding["status"] == cl.NOT_RUN, finding
    assert finding["reason"].startswith(CHANGED)
    assert seen == []
    assert cleanup_trees == [[]]


def test_source_is_read_once_across_capture_digest_materialization_and_replay(world, monkeypatch):
    wf, _, _ = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission, its baseline granted through
    # the door before the read and open counters below are installed.
    mid, standard = fu2.r1._frozen(wf, {"policy.py": fu2.BASE})
    source = bench._repo(standard["snapshot"], wf.venture_id) / "policy.py"
    original = source.read_bytes()
    source_id = _identity(source.stat())
    assert fu2.r1._allow(wf, mid, standard)["digest"] == standard["baseline_digest"]
    real_read, real_io_open, real_open = Path.read_bytes, io.open, builtins.open
    reads, opens = [], []

    def opening(opener, path, mode="r", *args, **kwargs):
        if not isinstance(path, int) and mode == "rb" and _identity(os.stat(path)) == source_id:
            opens.append(os.fspath(path))
        return opener(path, mode, *args, **kwargs)

    def read(path):
        data = real_read(path)
        if _identity(path.stat()) == source_id:
            reads.append(path)
            # A later source read would supply different bytes. Only the captured buffer may run.
            source.write_bytes(original.replace(b">= 3", b">= 4"))
        return data

    monkeypatch.setattr(Path, "read_bytes", read)
    monkeypatch.setattr(io, "open", lambda *a, **k: opening(real_io_open, *a, **k))
    monkeypatch.setattr(builtins, "open", lambda *a, **k: opening(real_open, *a, **k))
    seen = fu2._observe(monkeypatch)
    result = cl._replay(wf, standard, fu2.r1.PROBE, {})
    assert reads == [source], "capture must read the ordinary source once, without hiding it behind another path"
    assert len(opens) == 1, "the source was reopened after capture"
    assert result["executed"] is True, result
    assert seen == [{"policy.py": original}]


@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("committed", [False, True], ids=["uncommitted", "committed"])
@pytest.mark.parametrize("changed_after_approval", [False, True], ids=["identical", "one_byte_changed"])
def test_existing_mcp_door_close_uses_exact_approved_bytes(tmp_path, monkeypatch, committed, changed_after_approval):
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
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-4): confirmed, at its patch step.
    fu2._awaiting_patch(monkeypatch, wf, mid)
    (rig.repo / "calc.py").write_bytes(core.FIXED.encode())
    if committed:
        core._commit(rig.repo, {})
    rig.asked.clear()
    async def grant():
        async with rig.client() as client:
            return await fu2._submit_grant(core, client, mid, rig.repo)

    granted = asyncio.run(grant())
    assert "mission_id" in granted, granted
    assert len(rig.asked) == 1
    approved = list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))
    files = {"calc.py": core.FIXED}
    if changed_after_approval:
        # One byte, same path and length. No newline, filename or revision normalization can excuse it.
        files["calc.py"] = core.FIXED.replace("x + x", "x - x")
        (rig.repo / "calc.py").write_bytes(files["calc.py"].encode())
    seen = fu2._observe(monkeypatch)
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": files}, "artifact_id": "patch", "run_id": "run"})
    wf.missions.cancel(mid, reason="fixture closes the granted mission", actor="code")
    row = cl.at_close(wf, mid)
    [finding] = row["review"]["probes"]
    if changed_after_approval:
        assert finding["status"] == cl.NOT_RUN, finding
        assert finding["reason"].startswith(CHANGED), finding
        assert seen == []
    else:
        assert finding["status"] == cl.DISAGREES, finding
        assert finding["actual"] == 6
        assert len(seen) == 1 and seen[0]["calc.py"] == core.FIXED.encode()
    assert list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)) == approved
    status = asyncio.run(call("g6_mission_status", mission_id=mid))
    assert status["learning"]["review"]["probes"] == [finding]


@pytest.mark.skipif(os.name != "nt", reason="Windows literal baseline aliases")
@pytest.mark.parametrize("name", ["x.", "x ", "aux"])
def test_baseline_alias_refuses_capture_grant_and_close_without_reading(world, monkeypatch, name):
    wf, mid, standard = world
    root = bench._repo(standard["snapshot"], wf.venture_id)
    # x. and x<space> open the sibling x; aux opens a device rather than this literal entry.
    sibling = "aux.txt" if name == "aux" else "x"
    alias_bytes = b"ALIAS_BYTES_MUST_NOT_BE_CAPTURED_OR_EXECUTED\n"
    tree = {"policy.py": fu2.BASE, sibling: alias_bytes, name: b"LITERAL_BASELINE\n"}
    (root / sibling).write_bytes(alias_bytes)
    literal = bench._literal_path(root / name)
    literal.write_bytes(tree[name])
    standard = {**standard, "baseline_digest": fu2._expected(tree), "permissions": {"files": ["policy.py"]}}
    monkeypatch.setattr(coding, "frozen", lambda *args: standard)
    fu2.r1._active(wf)
    # A previously recorded grant must not bypass capture identity checks at close.
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 2): such a digest-only grant is itself now refused with
    # its stable code and records nothing, so the close below runs nothing and reports the no-grant refusal.
    fu2.r1._forged_grant_is_refused(wf, standard, standard["baseline_digest"])
    before = list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))
    real_io_open, real_open, real_rglob = io.open, builtins.open, Path.rglob
    alias_reads, writes = [], []

    def rglob(path, pattern, *args, **kwargs):
        entries = real_rglob(path, pattern, *args, **kwargs)
        if path == root:
            # Check the hazardous entry first, then prove refusal reads nothing further.
            return iter(sorted(entries, key=lambda p: p.name != name))
        return entries

    class WatchAliasRead:
        def __init__(self, stream):
            self.stream = stream

        def __getattr__(self, attr):
            return getattr(self.stream, attr)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def read(self, *args):
            alias_reads.append(name)
            # Never actually read a console/device, even on the unfixed implementation.
            return alias_bytes

    def opening(delegate, path, mode="r", *args, **kwargs):
        stream = delegate(path, mode, *args, **kwargs)
        if (not isinstance(path, int) and mode == "rb"
                and os.fspath(path) in (os.fspath(root / name), os.fspath(root / sibling))):
            return WatchAliasRead(stream)
        return stream

    monkeypatch.setattr(Path, "rglob", rglob)
    monkeypatch.setattr(io, "open", lambda *a, **k: opening(real_io_open, *a, **k))
    monkeypatch.setattr(builtins, "open", lambda *a, **k: opening(real_open, *a, **k))
    monkeypatch.setattr(bench, "_materialize", lambda *a, **k: writes.append(a))
    seen = fu2._observe(monkeypatch)
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": {}}, "artifact_id": "patch", "run_id": "run"})
    try:
        with pytest.raises(ValueError, match=CHANGED):
            bench._replay_tree(root, {})
        with pytest.raises(ValueError, match=CHANGED):
            api.allow_execution(
                wf, "project", lambda lines: pytest.fail("an alias reached the consent dialog"),
                mission_id=mid, files={})
        row = cl.at_close(wf, mid)
        [finding] = row["review"]["probes"]
        assert finding["status"] == cl.NOT_RUN, finding
        # LEAD NOTE 2026-12-10 (wlearn fu2 repair 2 correction: content check first): the alias is refused on its
        # content before any grant is consulted, so the close reports CONTENT_CHANGED (was DENIED under 12-09 rule 2).
        assert finding["reason"].startswith(CHANGED), finding
        assert alias_reads == [], "ordinary alias content was captured before refusal"
        assert writes == [] and seen == [], "refused baseline reached materialization or execution"
        assert list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)) == before
        assert {p.relative_to(bench._literal_path(root)).as_posix(): p.read_bytes()
                for p in bench._literal_path(root).iterdir()} == tree
    finally:
        # pytest's ordinary-path cleanup cannot reliably remove trailing-dot/space entries.
        literal.unlink()


def test_ordinary_baseline_control_replays_captured_tree(world, monkeypatch):
    wf, _, _ = world
    tree = {"policy.py": fu2.BASE, "ordinary.txt": b"ordinary baseline\n"}
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission over this tree (the write below
    # is now the same bytes); the snapshot's tree grant is made through the door.
    mid, standard = fu2.r1._frozen(wf, tree)
    root = bench._repo(standard["snapshot"], wf.venture_id)
    (root / "ordinary.txt").write_bytes(tree["ordinary.txt"])
    assert fu2.r1._allow(wf, mid, standard)["digest"] == fu2._expected(tree)
    seen = fu2._observe(monkeypatch)
    result = cl._replay(wf, standard, fu2.r1.PROBE, {})
    assert result["executed"] is True, result
    assert result["value"] is True
    assert seen == [tree]
