# SPDX-License-Identifier: Apache-2.0
"""FU2 repair 1: fresh missions, literal test selections and platform device names."""
import asyncio
import json
import os
import subprocess
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import pytest

from g6.workforce import api, bench, calls, coding, coding_learning as cl, repo_tests, truth

from .test_wire_learn_fu_repair2 import _mcp_helpers

INPUT = "G6_E_INPUT_VALIDATION"
CHANGED = "G6_E_WORKFORCE_PROBE_CONTENT_CHANGED"
NODE = "tests/test_policy.py::test_accepts"
BAD_NODES = ["-otestpaths=x q::z", "-p x::y", "-q", "[t]ests/test_policy.py::test_accepts",
             "tests/test_policy].py::test_accepts", "tests/*.py::test_accepts", "tests/test_?.py::test_accepts"]


def _submit_mcp(core, rig, mid, handler):
    async def call():
        async with rig.client(handler) as client:
            return await core.finished(client, core.data(await client.call_tool(
                "g6_mission_submit", {"mission_id": mid, "repo": str(rig.repo)})))

    return asyncio.run(call())


@pytest.fixture
def submitted_patch(tmp_path, monkeypatch, declared_mcp_grants):
    core = _mcp_helpers()
    rig = core.Rig(tmp_path, monkeypatch)
    mid = rig.create()["mission_id"]
    rig.confirm(mid)
    rig.waiting_for_a_patch()  # only downstream review and submission executors are synthetic
    (rig.repo / "calc.py").write_bytes(core.FIXED.encode())
    rig.asked.clear()
    return core, rig, mid


def _grants(wf):
    return list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))


def _submission_state(wf, mid):
    return wf.missions.get(mid), wf.missions.events(mid), wf.ledger.attempts(mid, "patch")


def test_submit_dialog_binds_exact_patch_and_close_replays_it(submitted_patch, monkeypatch):
    from g6.learning import PromotionPolicy
    from g6.mcp import mission
    from .test_wire_learn_fu_repair2 import _expected, _observe, r1

    core, rig, mid = submitted_patch
    wf, before = rig.wf, _grants(rig.wf)
    standard = coding.frozen(wf, mid)
    policy = PromotionPolicy(min_pairs=5, min_discordant=3, alpha=0.2)
    key = {k: standard["task_signature"][k] for k in r1.KEY}
    with cl.store(wf, promotion_policy=policy) as probes:
        theory = cl.propose(probes, key, {"module": "calc.py", "function": "double", "input": [3],
                                         "baseline_output": 7, "candidate_output": 6})
        variants = [cl.LabelledVariant({"calc.py": str(i)}, regression=i < 3,
                                       label_source={"kind": "hidden_evaluator", "run_id": str(i)}) for i in range(5)]
        decision = cl.validate(probes, theory.theory_id, variants, lambda probe, files: {
            "executed": True, "value": 6 if int(files["calc.py"]) < 3 else 7,
            "execution_id": "labelled-variant"}, policy=policy)
        cl.approve(probes, decision, lambda lines: "Fixture person")
    snapshot = bench._repo(standard["snapshot"], wf.venture_id)
    tree = dict(bench._replay_tree(snapshot, {"calc.py": core.FIXED}))
    digest = _expected(tree)
    expected_lines = [*[line.format(repository=standard["repository"],
                                    revision=standard["baseline_revision"], digest=digest)
                        for line in coding.EXECUTION_TERMS],
                      f"Mission: {mid}. Base HEAD: {standard['baseline_revision']}. Patch-tree digest: {digest}.",
                      "This grant covers that exact frozen snapshot plus patch for learned probes. A different patch "
                      "needs another grant; it does not confirm the standard or submit the patch."]
    expected_question = "\n".join([f"Folder: {rig.repo}", *expected_lines, mission.IN_PLACE, mission.NAME])

    async def approve(message, response_type, params, context):
        assert message == expected_question
        assert _grants(wf) == before and rig.reviewed == [] and rig.submitted == []
        return response_type(value="Fixture person")

    got = _submit_mcp(core, rig, mid, approve)
    assert rig.asked == [expected_question]
    assert got["mission"]["mission_id"] == mid and rig.submitted == [{"calc.py": core.FIXED}]
    grants = _grants(wf)
    assert len(grants) == len(before) + 1
    grant = next(g["detail"] for g in grants if g["detail"]["digest"] == digest)
    assert grant["revision"] == standard["baseline_revision"] and grant["lines"] == expected_lines
    assert grant["decided_by"] == "approver:Fixture person"
    seen = _observe(monkeypatch)
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": {"calc.py": core.FIXED}}, "artifact_id": "patch", "run_id": "run"})
    wf.missions.cancel(mid, reason="fixture closes the submitted mission", actor="code")
    row = cl.at_close(wf, mid)
    [finding] = row["review"]["probes"]
    assert finding["actual"] == 6 and seen == [tree]
    assert _grants(wf) == grants


@pytest.mark.parametrize("support", ["decline", "no-dialog"])
def test_submit_without_consent_grants_nothing_and_uses_no_attempt(submitted_patch, support):
    core, rig, mid = submitted_patch
    wf, before, state = rig.wf, _grants(rig.wf), _submission_state(rig.wf, mid)
    got = _submit_mcp(core, rig, mid, core.declined if support == "decline" else None)
    expected = "G6_E_CONSENT_DECLINED" if support == "decline" else "G6_E_CONSENT_NO_DIALOG"
    assert got["warning_card"]["code"] == expected
    assert _grants(wf) == before and _submission_state(wf, mid) == state
    assert rig.reviewed == [] and rig.submitted == []


def test_submit_probe_refusal_precedes_dialog(submitted_patch, monkeypatch):
    core, rig, mid = submitted_patch
    before, state = _grants(rig.wf), _submission_state(rig.wf, mid)

    def refuse(*args, **kwargs):
        raise ValueError(CHANGED + ": fixture materialization refused")

    monkeypatch.setattr(bench, "_probe_tree", refuse)
    got = _submit_mcp(core, rig, mid, core.named)
    assert got["warning_card"]["code"] == CHANGED
    assert rig.asked == [] and _grants(rig.wf) == before
    assert _submission_state(rig.wf, mid) == state and rig.reviewed == [] and rig.submitted == []


def test_submit_already_granted_digest_asks_nothing(submitted_patch):
    core, rig, mid = submitted_patch
    first = _submit_mcp(core, rig, mid, core.named)
    assert len(rig.asked) == 1
    grants = _grants(rig.wf)
    rig.asked.clear()
    again = _submit_mcp(core, rig, mid, None)
    assert first["mission"]["mission_id"] == again["mission"]["mission_id"] == mid
    assert rig.asked == [] and _grants(rig.wf) == grants


def test_submit_changed_during_dialog_never_grants_or_runs(submitted_patch):
    core, rig, mid = submitted_patch
    before = _grants(rig.wf)

    async def change(message, response_type, params, context):
        (rig.repo / "calc.py").write_bytes(b"def double(x): return 0\n")
        return response_type(value="Fixture person")

    got = _submit_mcp(core, rig, mid, change)
    assert got["completion_state"] == "blocked-escalated"
    assert _grants(rig.wf) == before and rig.reviewed == [] and rig.submitted == []


def test_submit_listed_input_schema_stays_byte_identical():
    core = _mcp_helpers()

    async def listed():
        async with core.Client(core.build_server()) as client:
            return next(tool.inputSchema for tool in await client.list_tools() if tool.name == "g6_mission_submit")

    # Captured from Client.list_tools at the completion's parent, before Context injection.
    before = (b'{"properties":{"claim":{"default":"","type":"string"},"mission_id":{"type":"string"},'
              b'"repo":{"type":"string"},"timeout_s":{"default":300,"type":"integer"}},'
              b'"required":["mission_id","repo"],"type":"object"}')
    assert json.dumps(asyncio.run(listed()), sort_keys=True, separators=(",", ":")).encode() == before


@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("committed", [
    pytest.param({"README.md": "# notes\n"}, id="commit-outside-scope"),
    pytest.param({"calc.py": "def double(x):\n    return x + x\n"}, id="commit-inside-scope"),
])
def test_new_objective_after_commit_creates_new_mission(tmp_path, monkeypatch, committed):
    core = _mcp_helpers()
    rig = core.Rig(tmp_path, monkeypatch)
    old = rig.create()["mission_id"]
    core._commit(rig.repo, committed)
    assert repo_tests.change(rig.repo, "HEAD").files == ()
    rig.asked.clear()
    objective = "Make double reject negative input."

    async def create():
        async with rig.client() as client:
            return await core.finished(client, core.data(await client.call_tool(
                "g6_mission_create", {**rig.arguments(), "objective": objective})))

    made = asyncio.run(create())
    assert made.get("mission_id") and made["mission_id"] != old, made
    assert rig.wf.missions.get(made["mission_id"])["objective"] == objective
    assert len(rig.asked) == 1
    assert all("Patch-tree digest" not in question and old not in question for question in rig.asked)
    grants = list(rig.wf.missions.scope.evidence(rig.wf.venture_id, kind=coding.EXECUTION_ALLOWED))
    assert all(f"Mission: {old}." not in "\n".join(grant["detail"]["lines"]) for grant in grants)
    assert "G6_E_MISSION_OUT_OF_SCOPE" not in json.dumps(made)
    assert "working tree changes files" not in json.dumps(made)


@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("eliciting", [False, True], ids=["frozen", "eliciting"])
def test_dirty_create_never_grants_or_returns_existing_mission(tmp_path, monkeypatch, eliciting):
    """Create must use the new-mission dirty refusal before any old patch dialog.

    After the person commits, retrying the same new objective creates its own mission.
    """
    core = _mcp_helpers()
    rig = core.Rig(tmp_path, monkeypatch)

    async def create(objective):
        async with rig.client() as client:
            return await core.finished(client, core.data(await client.call_tool(
                "g6_mission_create", {**rig.arguments(), "objective": objective})))

    objective = "Make double reject negative input."
    old = asyncio.run(create("Fix the retry logic in double." if eliciting else core.OBJECTIVE))["mission_id"]
    wf = rig.wf
    grants = list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))
    missions = {m["mission_id"] for m in wf.missions.list(wf.venture_id)}
    (rig.repo / "calc.py").write_bytes(core.FIXED.encode())
    assert repo_tests.change(rig.repo, "HEAD").files
    rig.asked.clear()

    refused = asyncio.run(create(objective))
    assert refused.get("code") == "G6_E_GIT_REPO_DIRTY", refused
    assert not refused.get("mission_id"), refused
    assert rig.asked == []
    assert list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)) == grants
    assert {m["mission_id"] for m in wf.missions.list(wf.venture_id)} == missions

    core._commit(rig.repo, {})
    made = asyncio.run(create(objective))
    assert made.get("mission_id") and made["mission_id"] != old, made
    assert wf.missions.get(made["mission_id"])["objective"] == objective
    assert len(rig.asked) == 1
    assert all("Patch-tree digest" not in question and old not in question for question in rig.asked)
    assert all(f"Mission: {old}." not in "\n".join(grant["detail"]["lines"])
               for grant in wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))


@pytest.mark.usefixtures("declared_mcp_grants")
def test_explicit_mission_api_grant_keeps_old_frozen_baseline(tmp_path, monkeypatch):
    """The frozen MCP create signature has no mission_id; exercise the existing named API grant."""
    core = _mcp_helpers()
    rig = core.Rig(tmp_path, monkeypatch)
    mid = rig.create()["mission_id"]
    standard = coding.frozen(rig.wf, mid)
    core._commit(rig.repo, {"calc.py": core.FIXED})
    asked = []
    grant = api.allow_execution(rig.wf, standard["repository"], lambda lines: asked.append(lines) or "Fixture person",
                                mission_id=mid, files={"calc.py": core.FIXED})
    assert grant["revision"] == standard["baseline_revision"]
    assert grant["revision"] != repo_tests._git(rig.repo, "rev-parse", "HEAD").decode().strip()
    assert len(asked) == 1 and any(f"Mission: {mid}." in line for line in asked[0])
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-2): pass mission_id; another mission is refused.
    assert coding.execution_allowed(rig.wf, grant["repository"], grant["revision"], grant["digest"], mission_id=mid)
    assert not coding.execution_allowed(rig.wf, grant["repository"], grant["revision"], grant["digest"],
                                        mission_id=mid + "-other")


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "workforce"
    monkeypatch.setitem(bench._BOUND_ROOTS, "fixture", root)
    repo = root / bench.REPOS / "fixture" / "project"
    (repo / "tests").mkdir(parents=True)
    (repo / "policy.py").write_bytes(b"VALUE = 1\n")
    (repo / "tests/test_policy.py").write_bytes(b"def test_accepts():\n    assert True\n")
    return repo


def _door(op, nodes, **params):
    return calls._registry_invoke("workforce", op, {"repo": "project", "tests": nodes, **params}, venture="fixture")


@pytest.mark.parametrize("op", ["run_tests", "run_tests_in_place"])
@pytest.mark.parametrize("node", BAD_NODES)
def test_nodes_refused_before_write_or_runner(project, monkeypatch, op, node):
    def never(*args, **kwargs):
        pytest.fail("invalid test node reached a write or runner")

    monkeypatch.setattr(bench.confine, "run_folder", never)
    monkeypatch.setattr(bench.shutil, "copytree", never)
    monkeypatch.setattr(bench, "_write", never)
    monkeypatch.setattr(truth, "run_isolated", never)
    monkeypatch.setattr(repo_tests, "run", never)
    params = {"files": {"policy.py": "VALUE = 2\n"}} if op == "run_tests" else {}
    reply = _door(op, [NODE, node], **params)
    assert reply["ok"] is False and reply["error"].startswith(INPUT + ":"), reply
    assert (project / "policy.py").read_bytes() == b"VALUE = 1\n"


@pytest.mark.parametrize("op", ["run_tests", "run_tests_in_place"])
def test_ordinary_parametrized_node_reaches_runner(project, monkeypatch, op):
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-1): the positive control uses [literal-1].
    node = NODE + "[literal-1]"

    class Reached(Exception):
        pass

    def isolated(selected, copy):
        assert selected == node and copy.resolve() != project.resolve()
        assert (copy / "tests/test_policy.py").is_file()
        raise Reached

    def in_place(repo, selected, **kwargs):
        assert selected == [node] and repo.resolve() == project.resolve()
        raise Reached

    monkeypatch.setattr(truth, "run_isolated", isolated)
    monkeypatch.setattr(repo_tests, "run", in_place)
    with pytest.raises(Reached):
        _door(op, [node])


# LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-1): a glob parameter is refused before a runner.
@pytest.mark.parametrize("op", ["run_tests", "run_tests_in_place"])
def test_glob_parametrized_node_refused_before_runner(project, monkeypatch, op):
    def never(*args, **kwargs):
        pytest.fail("a glob parameter node reached a write or runner")

    monkeypatch.setattr(bench.confine, "run_folder", never)
    monkeypatch.setattr(bench.shutil, "copytree", never)
    monkeypatch.setattr(bench, "_write", never)
    monkeypatch.setattr(truth, "run_isolated", never)
    monkeypatch.setattr(repo_tests, "run", never)
    params = {"files": {"policy.py": "VALUE = 2\n"}} if op == "run_tests" else {}
    reply = _door(op, [NODE + "[literal*?]"], **params)
    assert reply["ok"] is False and reply["error"].startswith(INPUT + ":"), reply
    assert (project / "policy.py").read_bytes() == b"VALUE = 1\n"


def _confined_plan():
    return SimpleNamespace(backend=None, why="fixture", allowed_by="", release=lambda: "")


def test_isolated_runner_places_separator_before_node(project, monkeypatch):
    monkeypatch.setattr(truth, "_confined", lambda *args: _confined_plan())
    monkeypatch.setattr(truth, "confine_record", lambda plan: {})
    monkeypatch.setattr(truth, "confine_refused", lambda plan: "")

    def run(cmd, repo, env, limit, confined):
        args = cmd[cmd.index(truth._ISOLATED_BOOT) + 3:]
        assert args[-2:] == ["--", NODE], args
        assert "-q" in args[:-2] and "-c" in args[:-2]
        result = Path(cmd[cmd.index(truth._ISOLATED_BOOT) + 2])
        result.write_text(json.dumps({"outcomes": {NODE: "passed"}, "collect_errors": [], "control": "failed"}),
                          encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", truth.STARTED)

    monkeypatch.setattr(truth, "_run_owned", run)
    assert truth.run_isolated(NODE, project)


@pytest.mark.parametrize("node", BAD_NODES)
def test_isolated_runner_refuses_unsafe_nodes_before_scratch(project, monkeypatch, node):
    monkeypatch.setattr(truth.confine, "run_folder", lambda *a, **kw: pytest.fail("unsafe node reached scratch"))
    assert truth.run_isolated(node, project) is False
    assert truth.LAST_RUN["refused"].startswith(INPUT + ":")
    assert truth.LAST_RUN["started"] is False


@pytest.mark.parametrize("node", BAD_NODES)
def test_in_place_runner_refuses_unsafe_nodes_before_scratch(project, monkeypatch, node):
    def never(*args, **kwargs):
        pytest.fail("unsafe in-place node reached scratch or runner")

    monkeypatch.setattr(repo_tests.confine, "run_folder", never)
    monkeypatch.setattr(repo_tests, "_bounded", never)
    with pytest.raises(repo_tests.RepoRefused) as caught:
        repo_tests._run(project, [NODE, node], roots=(), timeout_s=10, network=False)
    assert caught.value.code == INPUT


@pytest.mark.parametrize("collect_only", [False, True])
def test_in_place_runner_places_separator_before_nodes(project, monkeypatch, collect_only):
    """Observe the real argv builder at its subprocess boundary; start no child."""
    monkeypatch.setattr(repo_tests, "_repo_env", lambda: {})
    monkeypatch.setattr(repo_tests, "_untracked", lambda repo: [])
    monkeypatch.setattr(repo_tests, "snapshot", lambda *a, **kw: {})
    monkeypatch.setattr(repo_tests, "_collection_evidence", lambda *a, **kw: {})
    monkeypatch.setattr(repo_tests, "_environment_of", lambda python: ())
    monkeypatch.setattr(repo_tests.confine, "interpreter_paths", lambda python: ())
    monkeypatch.setattr(repo_tests.confine, "plan", lambda *a: _confined_plan())
    monkeypatch.setattr(repo_tests, "confine_record", lambda plan: {"backend": "fixture"})
    monkeypatch.setattr(repo_tests, "confine_refused", lambda plan: "")

    class Reached(Exception):
        pass

    def run(cmd, **kwargs):
        bootstrap = Path(cmd[5])
        boot = bootstrap.read_text(encoding="utf-8")
        assert "_g6_nonce = " in boot
        assert boot != (repo_tests._COLLECTION_BOOT if collect_only else repo_tests._BOOT)
        args = cmd[6 + (9 if collect_only else 8):]
        assert args[-2:] == ["--", NODE], args
        assert "-q" in args[:-2]
        assert ("--collect-only" in args[:-2]) is collect_only
        raise Reached

    monkeypatch.setattr(repo_tests, "_bounded", run)
    with pytest.raises(Reached):
        repo_tests._run(project, [NODE], roots=(), timeout_s=10, network=False,
                        python=os.fspath(Path(os.sys.executable)), collect_only=collect_only,
                        require_isolation=collect_only)


class _Platform:
    def __init__(self, name):
        self.name = name

    def __getattr__(self, name):
        return getattr(os, name)


@pytest.mark.parametrize("name", ["aux/value.py", "con.py", "nul.c"])
def test_simulated_posix_device_stems_are_ordinary_paths(monkeypatch, name):
    monkeypatch.setattr(bench, "os", _Platform("posix"))
    bench._refuse_device_path(PurePosixPath(name))
    assert bench._inside(name).as_posix() == name


@pytest.mark.parametrize("name", ["aux/value.py", "con.py", "nul.c"])
def test_simulated_windows_device_stems_refused_before_probe_or_consent(tmp_path, monkeypatch, name):
    wf = api.bind(db_dir=tmp_path / "workforce")
    monkeypatch.setattr(bench, "os", _Platform("nt"))
    monkeypatch.setattr(bench, "_probe_tree", lambda *a: pytest.fail("device path reached probe"))
    with pytest.raises(ValueError, match="^" + CHANGED + ":"):
        api.allow_execution(wf, "project", lambda lines: pytest.fail("device path reached consent"),
                            mission_id="absent", files={name: "VALUE = 1\n"})
    assert list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)) == []


def test_simulated_posix_device_tree_is_granted_materialized_and_run(tmp_path, monkeypatch):
    """Keep real capture, grants, probes and writes; simulate platform, git revision and child process.

    On Windows, extended paths let the fixture hold ordinary POSIX device names,
    including the aux directory, without Win32 translating them to devices.
    """
    def host_literal(path):
        absolute = os.fspath(path.absolute())
        if os.name == "nt" and not absolute.startswith("\\\\?\\"):
            return Path("\\\\?\\UNC\\" + absolute[2:] if absolute.startswith("\\\\") else "\\\\?\\" + absolute)
        return Path(absolute)

    wf = api.bind(db_dir=tmp_path / "workforce")
    root = host_literal(api.repository_dir(wf) / "project")
    tree = {"aux/value.py": b"VALUE = 1\n", "con.py": b"VALUE = 2\n", "nul.c": b"VALUE = 3\n",
            "tests/test_policy.py": b"def test_accepts():\n    assert True\n"}
    for name, data in tree.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    real_repo, real_mkdtemp = bench._repo, bench.tempfile.mkdtemp
    monkeypatch.setattr(bench, "os", _Platform("posix"))
    monkeypatch.setattr(bench, "_repo", lambda name, venture: host_literal(real_repo(name, venture)))
    monkeypatch.setattr(bench, "tempfile", SimpleNamespace(
        mkdtemp=lambda **kwargs: os.fspath(host_literal(Path(real_mkdtemp(**kwargs))))))
    monkeypatch.setattr(repo_tests, "_git", lambda source, *args, **kw: b"a" * 40 if args[0] == "rev-parse" else b"")
    asked = []
    grant = api.allow_execution(wf, "project", lambda lines: asked.append(lines) or "Fixture person")
    assert len(asked) == 1
    assert coding.execution_allowed(wf, "project", "a" * 40, grant["digest"])
    copy = host_literal(tmp_path / "copy")
    copy.mkdir()
    bench._materialize(copy, bench._replay_tree(root, {}).items())
    assert bench._digest(copy) == grant["digest"]
    # Execute the ordinary files only at the child adapter boundary.
    monkeypatch.setattr(truth, "_confined", lambda *args: _confined_plan())
    monkeypatch.setattr(truth, "confine_record", lambda plan: {})
    monkeypatch.setattr(truth, "confine_refused", lambda plan: "")

    def run(cmd, repo, env, limit, confined):
        for name, want in [("aux/value.py", 1), ("con.py", 2), ("nul.c", 3)]:
            namespace = {}
            exec(compile((repo / name).read_bytes(), name, "exec"), namespace)
            assert namespace["VALUE"] == want
        result = Path(cmd[cmd.index(truth._ISOLATED_BOOT) + 2])
        result.write_text(json.dumps({"outcomes": {NODE: "passed"}, "collect_errors": [], "control": "failed"}),
                          encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", truth.STARTED)

    monkeypatch.setattr(truth, "_run_owned", run)
    assert truth.run_isolated(NODE, copy)
