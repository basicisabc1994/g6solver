# SPDX-License-Identifier: Apache-2.0
"""FU2 repair 1: fresh missions, literal test selections and platform device names."""
import asyncio
import json
import os
import subprocess
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import pytest

from g6.workforce import api, bench, calls, coding, repo_tests, truth

from .test_wire_learn_fu_repair2 import _mcp_helpers

INPUT = "G6_E_INPUT_VALIDATION"
CHANGED = "G6_E_WORKFORCE_PROBE_CONTENT_CHANGED"
NODE = "tests/test_policy.py::test_accepts"
BAD_NODES = ["-otestpaths=x q::z", "-p x::y", "-q", "[t]ests/test_policy.py::test_accepts",
             "tests/test_policy].py::test_accepts", "tests/*.py::test_accepts", "tests/test_?.py::test_accepts"]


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
    assert coding.execution_allowed(rig.wf, grant["repository"], grant["revision"], grant["digest"])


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
    node = NODE + "[literal*?]"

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
        boot = repo_tests._COLLECTION_BOOT if collect_only else repo_tests._BOOT
        args = cmd[cmd.index(boot) + (10 if collect_only else 9):]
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
