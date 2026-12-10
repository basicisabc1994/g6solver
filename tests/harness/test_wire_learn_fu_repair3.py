# SPDX-License-Identifier: Apache-2.0
"""Repair 3: exact granted bytes, filesystem alias decisions, and the existing MCP door."""
import asyncio
import builtins
from contextlib import contextmanager
import io
import os
from pathlib import Path

import pytest

from g6.learning import PromotionPolicy
from g6.workforce import api, bench, coding, coding_learning as cl, objective, truth

from . import test_wire_learn_fu_repair2 as fu2

world = fu2.world
CHANGED = fu2.fu1.CHANGED


def _grants(wf):
    return list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))


# LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 4a): a granted name must be the same file, with the same
# bytes, through its literal (extended) path and through the ordinary path execution opens.
def _assert_identical_through_ordinary_path(root, tree):
    for name, data in tree.items():
        with open(bench._literal_path(root / name), "rb") as literal, open(root / name, "rb") as ordinary:
            first, second = os.fstat(literal.fileno()), os.fstat(ordinary.fileno())
            assert (first.st_dev, first.st_ino) == (second.st_dev, second.st_ino), name
            assert ordinary.read() == data, name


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
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 4a): this machine's filesystem decides at run time. The
    # name is either grantable and identical through the ordinary path, or refused before the person is asked (the
    # consent double is never called), with no grant recorded. Never "always grantable".
    asked = []
    try:
        grant = api.allow_execution(wf, standard["snapshot"], lambda lines: asked.append(lines) or "Ada")
    except ValueError as exc:
        assert str(exc).startswith(CHANGED), exc
        assert asked == [] and _grants(wf) == []
    else:
        assert grant["digest"] == fu2._expected(tree)
        assert len(asked) == 1
        _assert_identical_through_ordinary_path(root, tree)


@pytest.mark.skipif(os.name == "nt", reason="Git for Windows does not index device stems")
@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("name", ["aux.py", "pkg/con.py", "nul.txt"])
def test_posix_device_stem_repository_starts_normally(tmp_path, monkeypatch, name):
    core = fu2._mcp_helpers()
    rig = core.Rig(tmp_path, monkeypatch)
    core._commit(rig.repo, {name: "X = 1\n"})
    made = rig.create()
    assert made["status"] == "awaiting_plan", made


# LEAD NOTE 2026-12-10 (wlearn fu review 3): the real freeze for a scope the lane's r1._frozen cannot name: ``tree``
# committed, allowed at HEAD through the door, frozen by api.create_coding_mission with ``module``. Only truth.run_suite
# and objective.preflight are stood in (their one countable node names ``module``), only during the freeze, and
# asserted inactive afterwards; no coding.frozen stand-in. None when this filesystem does not resolve ``module``.
@contextmanager
def _freeze_suite_stood_in(node):
    live = [True]

    def run_suite(*args, **kwargs):
        assert live[0], "the freeze's run_suite stand-in was called after the freeze"
        return {"ran": True, "started": True, "why": "", "collect_errors": [], "collect_skipped": [], "seconds": 0.0,
                "outcomes": {node: "passed"}}

    def preflight(*args, **kwargs):
        assert live[0], "the freeze's preflight stand-in was called after the freeze"
        return {}

    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(truth, "run_suite", run_suite)
            patch.setattr(objective, "preflight", preflight)
            yield run_suite, preflight
    finally:
        live[0] = False


def _frozen_named(wf, tree, module, repo="project"):
    root = api.repository_dir(wf) / repo
    _committed(root, tree)
    if not (root / module).is_file():  # the filesystem, not the test, decides whether ``module`` names a file here
        return None
    api.allow_execution(wf, repo, lambda lines: "Ada", reason="review fixture")
    real = (truth.run_suite, objective.preflight, coding.frozen)
    with _freeze_suite_stood_in(f"{module}::TestStoodIn::test_accepts") as stand_ins:
        mid = api.create_coding_mission(wf, "preserve accepts", repo, module=module,
                                        function="accepts")["mission_id"]
    assert (truth.run_suite, objective.preflight, coding.frozen) == real, "a freeze stand-in outlived the freeze"
    for stood_in in stand_ins:
        with pytest.raises(AssertionError, match="called after the freeze"):
            stood_in()
    wf.missions.cancel(mid, reason="review fixture closes without executing code", actor="code")
    return mid, coding.frozen(wf, mid)


@pytest.mark.parametrize("baseline,alias", [("POLICY.py", "policy.py"), ("policymodule.py", "policy~1.py")],
                         ids=["case", "short_name"])
def test_filesystem_existing_entry_refuses_and_rolls_back_replay(world, monkeypatch, baseline, alias):
    """Simulate a filesystem alias at create, not a guessed string equivalence."""
    wf, _, _ = world
    # LEAD NOTE 2026-12-10 (wlearn fu review 3): a REAL frozen mission over {baseline} whose permissions name the alias
    # (the freeze reads the module through the alias); no coding.frozen stand-in. Its HEAD grant exists, so "no grant"
    # below means none added by the refused call.
    made = _frozen_named(wf, {baseline: fu2.BASE}, alias)
    if made is None:
        pytest.skip(f"this filesystem does not resolve {alias!r} to {baseline!r}, so no real freeze can name it")
    mid, standard = made
    assert standard["permissions"]["files"] == [alias]
    assert standard["baseline_digest"] == fu2._expected({baseline: fu2.BASE})
    root = bench._repo(standard["snapshot"], wf.venture_id)
    before = _grants(wf)
    # LEAD NOTE 2026-12-10 (wlearn fu review 3): the cross-machine case: the filesystem answer is simulated on purpose.
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 4b): the full-tree probe now meets the alias before the
    # question, so the grant is refused before consent with nothing written: no grant, no scratch entry left, the
    # snapshot unchanged and nothing run. The simulated alias is installed first so every platform's probe meets it;
    # the replay rollback is test_entry_appearing_after_the_probe_rolls_back_the_replay below.
    real_open, real_io_open = builtins.open, io.open

    def opening(delegate):
        def open_file(path, mode="r", *args, **kwargs):
            if not isinstance(path, int) and Path(path).name == alias and "x" in mode:
                assert (Path(path).parent / baseline).is_file(), "the first file must exist before its alias collides"
                raise FileExistsError("filesystem reports an alias")
            return delegate(path, mode, *args, **kwargs)
        return open_file

    snapshot = {p.name: p.read_bytes() for p in bench._literal_path(root).iterdir()}
    scratch = set(Path(cl.tempfile.gettempdir()).iterdir())
    monkeypatch.setattr(builtins, "open", opening(real_open))
    monkeypatch.setattr(io, "open", opening(real_io_open))
    seen = fu2._observe(monkeypatch)
    with pytest.raises(ValueError, match="^" + CHANGED):
        api.allow_execution(wf, "project", lambda lines: pytest.fail("an alias tree reached the person"),
                            mission_id=mid, files={alias: fu2.PATCH.decode()})
    assert _grants(wf) == before and seen == []  # LEAD NOTE 2026-12-10 (wlearn fu review 3): none added
    assert set(Path(cl.tempfile.gettempdir()).iterdir()) == scratch, "the refused probe left scratch entries"
    assert {p.name: p.read_bytes() for p in bench._literal_path(root).iterdir()} == snapshot


# LEAD NOTE 2026-12-10 (wlearn step 5): device stems are refused lexically.
@pytest.mark.parametrize("name", ["nul.txt", "LPT0", "aux.py", "pkg/con.py", "COM\u00b9.py",
                                  "nul.txt.", "LPT0 ", "pkg/con.py.", "aux.py "])
def test_windows_device_stems_refused_before_probe_or_consent(tmp_path, monkeypatch, name):
    wf = api.bind(db_dir=tmp_path / "workforce")
    before = _grants(wf)
    real_open, real_os_open = builtins.open, os.open

    def guarded(delegate):
        def opening(path, *args, **kwargs):
            if not isinstance(path, int):
                for part in Path(path).parts:
                    if part.rstrip(" .").split(".")[0].upper() in {"NUL", "LPT0", "AUX", "CON", "COM\u00b9"}:
                        pytest.fail("a reserved device path was opened")
            return delegate(path, *args, **kwargs)
        return opening

    monkeypatch.setattr(builtins, "open", guarded(real_open))
    monkeypatch.setattr(os, "open", guarded(real_os_open))
    monkeypatch.setattr(bench, "_probe_tree", lambda *args: pytest.fail("a device path reached the probe"))
    monkeypatch.setattr(cl.patch_checks, "_observe", lambda *args, **kwargs: pytest.fail("a device patch ran"))
    with pytest.raises(ValueError, match="^" + CHANGED):
        api.allow_execution(wf, "project", lambda lines: pytest.fail("a device patch reached consent"),
                            mission_id="absent", files={name: "X = 1\n"})
    assert _grants(wf) == before


def _committed(root, tree):
    """A real, clean git repository holding ``tree``; git reads no user or system configuration."""
    import subprocess

    for name, data in tree.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    for args in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "fixture")):
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test", "-c",
                        "commit.gpgsign=false", "-c", "core.autocrlf=false", "-C", str(root), *args],
                       env=env, check=True, capture_output=True, timeout=60)


# LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 4c): the one node that reaches the replay rollback. A real,
# ordinary tree is probed and granted through the door; the conflicting entry is injected only AFTER that probe, in
# the replay's own scratch, just before the exclusive create of policy.py (the race). The replay refuses with the
# stable code, runs nothing, and rolls back every entry it created; the scratch is gone afterwards.
def test_entry_appearing_after_the_probe_rolls_back_the_replay(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    wf = api.bind(db_dir=tmp_path / "workforce")
    root = api.repository_dir(wf) / "racy"
    root.mkdir(parents=True)
    tree = {"a/first.py": b"FIRST = True\n", "policy.py": fu2.BASE}
    _committed(root, tree)
    asked = []
    grant = api.allow_execution(wf, "racy", lambda lines: asked.append(lines) or "Ada")
    assert grant["digest"] == fu2._expected(tree) and len(asked) == 1
    granted = _grants(wf)
    standard = {"repository": "racy", "snapshot": "racy", "baseline_revision": grant["revision"],
                "baseline_digest": grant["digest"]}
    real_open, real_io_open = builtins.open, io.open
    injected, scratches, cleanup_trees, raced = [], [], [], []

    def _key(path):
        return os.path.normcase(os.fspath(bench._literal_path(Path(path))))

    def opening(delegate):
        def open_file(path, mode="r", *args, **kwargs):
            where = "" if isinstance(path, int) else os.fspath(path)
            if "g6_learned_probe_" in where and Path(where).name == "policy.py" and "x" in mode:
                assert (Path(where).parent / "a" / "first.py").is_file(), "the earlier entry must exist first"
                os.mkdir(where)  # the conflicting entry appears after the probe, before this create
                injected.append(Path(where).name)
                # LEAD NOTE 2026-12-10 (wire-learn-fu GREEN): the race scratch is the one whose repo holds the injected entry.
                raced.extend(s for s in scratches if _key(Path(where).parent) == _key(s / "repo"))
            return delegate(path, mode, *args, **kwargs)
        return open_file

    class InspectCleanup(cl.tempfile.TemporaryDirectory):
        def __enter__(self):
            scratches.append(Path(self.name))
            return super().__enter__()

        def __exit__(self, *args):
            repo = bench._literal_path(Path(self.name) / "repo")
            cleanup_trees.append((Path(self.name), sorted(p.relative_to(repo).as_posix() for p in repo.rglob("*"))))
            return super().__exit__(*args)

    monkeypatch.setattr(cl.tempfile, "TemporaryDirectory", InspectCleanup)
    monkeypatch.setattr(builtins, "open", opening(real_open))
    monkeypatch.setattr(io, "open", opening(real_io_open))
    seen = fu2._observe(monkeypatch)
    result = cl._replay(wf, standard, fu2.r1.PROBE, {})
    assert injected == ["policy.py"], "the race was not reached"
    assert result["executed"] is False and result["reason"].startswith(CHANGED), result
    assert seen == []
    # LEAD NOTE 2026-12-10 (wire-learn-fu GREEN): step 5 adds a scratch; only the race scratch holds the injected entry.
    assert len(raced) == 1, "the race scratch was not identified by its injected entry"
    assert [tree for scratch, tree in cleanup_trees if scratch == raced[0]] == [["policy.py"]], \
        "G6's created entries were not rolled back before scratch cleanup"
    assert all(tree == [] for scratch, tree in cleanup_trees if scratch != raced[0]), "another scratch was not empty"
    assert scratches and not any(bench._literal_path(s).exists() for s in scratches), "scratch was left behind"
    assert _grants(wf) == granted
