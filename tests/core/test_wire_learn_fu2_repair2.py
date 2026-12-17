# SPDX-License-Identifier: Apache-2.0
"""FU2 repair 2: literal pytest nodes and mission-bound, captured patch consent."""
import asyncio
from types import SimpleNamespace

import pytest

from g6.mcp import mission
from g6.workforce import api, bench, calls, coding, coding_learning, repo_tests, truth

BAD_NODES = ["@x", "-x", " -x", "\u2013x", "\u2014x", "\u2212x", "tests/*.py", "tests/?.py",
             "tests/[ab].py", "a.txt::$DATA", "@a.txt::$DATA", "a.txt:stream", "/test_x.py", "../test_x.py",
             "tests/../test_x.py", "C:/test_x.py", "C:test_x.py", "//host/share/test_x.py",
             "\\\\host\\share\\test_x.py", "C:\\test_x.py", "tests/test_x.py:::test_x", "tests/test_x.py::@x",
             "tests/test_x.py::test_x::bad:name",
             "tests/test_x.py::test_x[*]", "tests//test_x.py", "./tests/test_x.py"]
NODE = "tests/test_x.py::test_x"


@pytest.mark.parametrize("door", ["bench", "bench-in-place", "truth", "in-place", "collection"])
@pytest.mark.parametrize("node", BAD_NODES)
def test_closed_node_grammar_refuses_before_any_runner(tmp_path, monkeypatch, door, node):
    root = tmp_path / "workforce"
    monkeypatch.setitem(bench._BOUND_ROOTS, "fixture", root)
    repo = root / bench.REPOS / "fixture" / "project"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests/test_x.py").write_bytes(b"def test_x(): pass\n")

    def never(*args, **kwargs):
        pytest.fail("invalid node reached scratch, write or runner")

    monkeypatch.setattr(truth.confine, "run_folder", never)
    monkeypatch.setattr(truth, "_run_owned", never)
    monkeypatch.setattr(bench, "_write", never)
    monkeypatch.setattr(repo_tests, "_bounded", never)
    if door.startswith("bench"):
        monkeypatch.setattr(truth, "run_isolated", never)
        monkeypatch.setattr(repo_tests, "run", never)
        op = "run_tests_in_place" if door == "bench-in-place" else "run_tests"
        got = calls._registry_invoke("workforce", op, {"repo": "project", "tests": [NODE, node]},
                                     venture="fixture")
        assert got["ok"] is False and got["error"].startswith("G6_E_INPUT_VALIDATION:"), got
    elif door == "truth":
        assert truth.run_isolated(node, repo) is False
        assert truth.LAST_RUN.get("started") is False
        assert truth.LAST_RUN.get("refused", "").startswith("G6_E_INPUT_VALIDATION:")
    else:
        with pytest.raises(repo_tests.RepoRefused) as caught:
            repo_tests._run(repo, [NODE, node], roots=(), timeout_s=1, network=False,
                            collect_only=door == "collection", require_isolation=door == "collection")
        assert caught.value.code == "G6_E_INPUT_VALIDATION"


def _submit(core, rig, mid, handler=None):
    async def call():
        async with rig.client(handler or core.named) as client:
            return await core.finished(client, core.data(await client.call_tool(
                "g6_mission_submit", {"mission_id": mid, "repo": str(rig.repo)})))
    return asyncio.run(call())


def _grants(wf):
    return list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))


@pytest.fixture
def project(tmp_path, monkeypatch, declared_mcp_grants):
    from . import test_mcp_mission as core

    rig = core.Rig(tmp_path, monkeypatch)
    first = rig.create()["mission_id"]
    second = rig.create()["mission_id"]
    rig.confirm(first)
    rig.confirm(second)
    rig.waiting_for_a_patch()
    (rig.repo / "calc.py").write_bytes(core.FIXED.encode())
    return core, rig, first, second


@pytest.mark.parametrize("door", ["preflight", "recheck", "close"])
def test_identical_patch_grant_never_crosses_missions(project, monkeypatch, door):
    core, rig, first, second = project
    _submit(core, rig, first)
    before = _grants(rig.wf)
    grant = next(g["detail"] for g in before if f"Mission: {first}." in "\n".join(g["detail"]["lines"]))
    assert grant["mission_id"] == first
    assert coding.execution_allowed(rig.wf, grant["repository"], grant["revision"], grant["digest"], mission_id=first)
    assert not coding.execution_allowed(rig.wf, grant["repository"], grant["revision"], grant["digest"],
                                        mission_id=second)
    assert not coding.execution_allowed(rig.wf, grant["repository"], grant["revision"], grant["digest"])
    rig.asked.clear()
    rig.reviewed.clear()
    rig.submitted.clear()
    if door == "preflight":
        got = mission.submission_execution(second, str(rig.repo))
        assert got.get("lines") and f"Mission: {second}." in got["question"]
        _submit(core, rig, second)
        assert len(rig.asked) == 1
        assert len(_grants(rig.wf)) == len(before) + 1
    elif door == "recheck":
        got = mission.submit(second, str(rig.repo), lines=[])
        assert got["completion_state"] == "blocked-escalated"
        assert _grants(rig.wf) == before and rig.reviewed == [] and rig.submitted == []
    else:
        def never(*args, **kwargs):
            pytest.fail("another mission's grant reached replay")
        monkeypatch.setattr(coding_learning.patch_checks, "_observe", never)
        ran = coding_learning.replayer(rig.wf, second)(
            {"module": "calc.py", "function": "double", "input": [3]}, {"calc.py": core.FIXED})
        assert ran["executed"] is False and ran["reason"]


@pytest.mark.parametrize("stage", ["grant", "review"])
def test_changed_tree_refuses_then_needs_new_grant(project, monkeypatch, stage):
    core, rig, mid, _ = project
    changed = b"def double(x):\n    return 2 * x\n"
    real_allow = api.allow_execution
    real_review = mission.review_reply.review

    # Lead note: [grant] is case (a), an edit BEFORE the grant is recorded (before
    # allow_execution returns). An edit after the grant is case (b), below.
    def edit_before_grant(*args, **kwargs):
        (rig.repo / "calc.py").write_bytes(changed)
        return real_allow(*args, **kwargs)

    def edit_after_review(*args, **kwargs):
        got = real_review(*args, **kwargs)
        (rig.repo / "calc.py").write_bytes(changed)
        return got

    monkeypatch.setattr(api, "allow_execution", edit_before_grant if stage == "grant" else real_allow)
    monkeypatch.setattr(mission.review_reply, "review", edit_after_review if stage == "review" else real_review)
    got = _submit(core, rig, mid)
    assert got["completion_state"] == "blocked-escalated"
    assert "new patch execution grant" in str(got)
    assert rig.submitted == []
    assert mission.submission_execution(mid, str(rig.repo)).get("lines")
    monkeypatch.setattr(api, "allow_execution", real_allow)
    monkeypatch.setattr(mission.review_reply, "review", real_review)
    _submit(core, rig, mid)
    assert rig.submitted == [{"calc.py": changed.decode()}]
    standard = coding.frozen(rig.wf, mid)
    snapshot = bench._repo(standard["snapshot"], rig.wf.venture_id)
    granted = {g["detail"]["digest"] for g in _grants(rig.wf)
               if f"Mission: {mid}." in "\n".join(g["detail"]["lines"])}
    assert bench._tree_digest(bench._replay_tree(snapshot, rig.submitted[0]).items()) in granted


def test_edit_after_grant_submits_captured_patch_with_disclosure(project, monkeypatch):
    # Lead note, case (b): an edit AFTER the grant may end qualified-draft only because
    # the grant covers the captured patch. The reply names the captured patch digest,
    # says it differs from the live tree, and never presents the result as the live tree's.
    core, rig, mid, _ = project
    changed = b"def double(x):\n    return 2 * x\n"
    real_allow = api.allow_execution

    def edit_after_grant(*args, **kwargs):
        got = real_allow(*args, **kwargs)
        (rig.repo / "calc.py").write_bytes(changed)
        return got

    monkeypatch.setattr(api, "allow_execution", edit_after_grant)
    got = _submit(core, rig, mid)
    assert got["completion_state"] == "qualified-draft"
    assert rig.submitted == [{"calc.py": core.FIXED}]
    granted = [g["detail"]["digest"] for g in _grants(rig.wf)
               if f"Mission: {mid}." in "\n".join(g["detail"]["lines"])]
    assert len(granted) == 1
    snapshot = bench._repo(coding.frozen(rig.wf, mid)["snapshot"], rig.wf.venture_id)
    assert bench._tree_digest(bench._replay_tree(snapshot, rig.submitted[0]).items()) == granted[0]
    live = bench._tree_digest(bench._replay_tree(snapshot, {"calc.py": changed.decode()}).items())
    text = str(got)
    assert granted[0] in text
    assert "differs from the live tree" in text
    assert live not in text


def test_submission_uses_captured_files_without_reopening_patch(project, monkeypatch):
    core, rig, mid, _ = project
    real = api.allow_execution
    read_bytes = type(rig.repo).read_bytes
    granted = False

    def allow(*args, **kwargs):
        nonlocal granted
        got = real(*args, **kwargs)
        granted = True
        return got

    def read(path):
        if granted and path == rig.repo / "calc.py":
            pytest.fail("submit reopened granted patch bytes")
        return read_bytes(path)

    monkeypatch.setattr(api, "allow_execution", allow)
    monkeypatch.setattr(type(rig.repo), "read_bytes", read)
    _submit(core, rig, mid)
    assert rig.submitted == [{"calc.py": core.FIXED}]


@pytest.mark.parametrize("refusal", ["unconfirmed", "not-awaiting"])
def test_confirmation_refusal_records_no_grant(project, monkeypatch, refusal):
    core, rig, mid, _ = project
    before = _grants(rig.wf)
    if refusal == "unconfirmed":
        monkeypatch.setattr(type(rig.wf.runtime), "confirmation_pending", lambda *args: True)
    else:
        monkeypatch.setattr(type(rig.wf.runtime), "awaiting", lambda *args: [SimpleNamespace(key="other")])
    got = _submit(core, rig, mid)
    assert got["completion_state"] == "blocked-escalated"
    assert _grants(rig.wf) == before and rig.reviewed == [] and rig.submitted == []
