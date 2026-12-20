# SPDX-License-Identifier: Apache-2.0
"""Repair 3 completion step 4: real frozen scope refusals retain stable codes.

Only the suite and preflight adapters are stood in, only while freezing. Consent,
scope checks, grants, scratch probes and the MCP door use their real implementations.
"""
import asyncio
import hashlib
import os
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

import pytest

from g6.workforce import api, bench, coding, objective, service, truth

from . import test_wire_learn_fu_repair2 as fu2

BASE = fu2.BASE
PATCH = fu2.PATCH.decode()
CHANGED = "G6_E_WORKFORCE_PROBE_CONTENT_CHANGED"
OUTSIDE = "G6_E_INPUT_VALIDATION"
REFUSALS = [(name, CHANGED) for name in ("POLICY.py", "policy.py.", "policy.py ", "policy.py::$DATA")]
REFUSALS.append(("outside.py", OUTSIDE))


def _commit(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "policy.py").write_bytes(BASE)
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    for args in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "fixture")):
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test", "-c",
                        "commit.gpgsign=false", "-c", "core.autocrlf=false", "-C", str(root), *args],
                       env=env, check=True, capture_output=True, timeout=60)


@contextmanager
def _freeze_suite_stood_in():
    live = [True]

    def run_suite(*args, **kwargs):
        assert live[0], "the suite stand-in was called after the freeze"
        return {"ran": True, "started": True, "why": "", "collect_errors": [], "collect_skipped": [], "seconds": 0.0,
                "outcomes": {"policy.py::TestStoodIn::test_accepts": "passed"}}

    def preflight(*args, **kwargs):
        assert live[0], "the preflight stand-in was called after the freeze"
        return {}

    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(truth, "run_suite", run_suite)
            patch.setattr(objective, "preflight", preflight)
            yield run_suite, preflight
    finally:
        live[0] = False


def _evidence(wf):
    return list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED, limit=100_000))


def _freeze(wf, repo):
    api.allow_execution(wf, repo, lambda lines: "Fixture person", reason="freeze setup")
    real = truth.run_suite, objective.preflight, coding.frozen
    with _freeze_suite_stood_in() as stand_ins:
        mid = api.create_coding_mission(wf, "preserve accepts", repo, module="policy.py",
                                       function="accepts")["mission_id"]
    assert (truth.run_suite, objective.preflight, coding.frozen) == real
    for stood_in in stand_ins:
        with pytest.raises(AssertionError, match="called after the freeze"):
            stood_in()
    standard = coding.frozen(wf, mid)
    assert standard["permissions"]["files"] == ["policy.py"]
    return mid, standard


@pytest.fixture
def frozen_world(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.delenv(bench.ENV_DB_DIR, raising=False)
    wf = api.bind()
    root = api.repository_dir(wf) / "project"
    _commit(root)
    mid, standard = _freeze(wf, root.name)
    return wf, mid, standard


def _tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(root).parts}


@contextmanager
def _watch_execution():
    """Observe real calls without replacing execution, capture, probe or grant code."""
    executed, scratch = [], []
    targets = {function.__code__ for function in (truth.run_suite, objective.preflight,
                                                coding.patch_checks._observe, coding.repo_tests.run)}
    previous, thread_previous = sys.getprofile(), threading.getprofile()

    def observe(frame, event, arg):
        if event == "call" and frame.f_code in targets:
            executed.append(frame.f_code.co_name)
        if (event == "return" and frame.f_code is tempfile.mkdtemp.__code__
                and frame.f_locals.get("prefix") == "g6_execution_probe_" and arg is not None):
            scratch.append(Path(arg))

    try:
        sys.setprofile(observe)
        threading.setprofile(observe)
        yield executed, scratch
    finally:
        sys.setprofile(previous)
        threading.setprofile(thread_previous)
    assert executed == [], "grant preflight executed repository code"
    assert all(not path.exists() for path in scratch), "a grant probe left scratch content"


def _no_consent(lines):
    pytest.fail("a refused frozen-scope patch reached the person")


@pytest.mark.parametrize("surface", ["grant", "producer"])
@pytest.mark.parametrize(("name", "code"), REFUSALS)
def test_real_frozen_scope_refuses_with_stable_code(frozen_world, name, code, surface):
    wf, mid, standard = frozen_world
    source = api.repository_dir(wf) / standard["repository"]
    snapshot = bench._repo(standard["snapshot"], wf.venture_id)
    before, source_tree, frozen_tree = _evidence(wf), _tree(source), _tree(snapshot)
    with _watch_execution():
        with pytest.raises(ValueError, match="^" + code + ":"):
            if surface == "grant":
                api.allow_execution(wf, standard["repository"], _no_consent, mission_id=mid, files={name: PATCH})
            else:
                coding.check_submission(standard, {"files": {name: PATCH}})
    assert _evidence(wf) == before
    assert _tree(source) == source_tree and _tree(snapshot) == frozen_tree
    assert coding.frozen(wf, mid) == standard


def test_real_in_scope_grant_asks_and_records_exactly_once(frozen_world):
    wf, mid, standard = frozen_world
    before, asked = _evidence(wf), []

    def approve(lines):
        asked.append(lines)
        assert _evidence(wf) == before
        assert scratch and all(not path.exists() for path in scratch), "probe cleanup must precede consent"
        return "Fixture person"

    with _watch_execution() as (_, scratch):
        granted = api.allow_execution(wf, standard["repository"], approve, mission_id=mid, files={"policy.py": PATCH})
    expected = hashlib.sha256(b"policy.py\0" + PATCH.encode() + b"\0").hexdigest()
    assert granted["digest"] == expected and granted["revision"] == standard["baseline_revision"]
    assert len(asked) == 1 and len(_evidence(wf)) == len(before) + 1
    assert scratch, "the real full-tree probe did not run"
    coding.check_submission(standard, {"files": {"policy.py": PATCH}})


@pytest.fixture
def mcp_world(tmp_path, monkeypatch, declared_mcp_grants):
    core = fu2._mcp_helpers()
    from g6.mcp import mission

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.delenv(bench.ENV_DB_DIR, raising=False)
    monkeypatch.setenv("G6_MCP_SENSITIVE", "workforce.mission")
    root = tmp_path / "project"
    _commit(root)
    wf = api.bind()
    repo = mission.register(wf, str(root))
    mid, standard = _freeze(wf, repo)
    (root / "policy.py").write_bytes(PATCH.encode())
    return core, root, wf, mid, standard


def test_real_mcp_in_scope_grant_asks_and_records_exactly_once(mcp_world, monkeypatch):
    core, root, wf, mid, standard = mcp_world
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-4): confirmed through the MCP door, then at its patch step.
    # What a confirmation starts runs tests, so here it only reads the status.
    monkeypatch.setattr(coding, "advance", lambda wf, mid: service.status(wf, mid))

    async def confirm():
        async with core.Client(core.build_server(), elicitation_handler=core.named) as client:
            return await core.finished(client, core.data(await client.call_tool("g6_mission_confirm",
                                                                                {"mission_id": mid})))

    assert asyncio.run(confirm())["ok"] is True
    fu2._awaiting_patch(monkeypatch, wf, mid)
    before, asked = _evidence(wf), []

    async def approve(message, response_type, params, context):
        asked.append(message)
        assert _evidence(wf) == before
        assert scratch and all(not path.exists() for path in scratch), "probe cleanup must precede the MCP dialog"
        return response_type(value="Fixture person")

    async def call():
        async with core.Client(core.build_server(), elicitation_handler=approve) as client:
            return await fu2._submit_grant(core, client, mid, root)

    with _watch_execution() as (_, scratch):
        got = asyncio.run(call())
    assert got.get("mission_id") == mid, got
    assert len(asked) == 1 and len(_evidence(wf)) == len(before) + 1
    assert scratch and standard["baseline_revision"] in asked[0]
    assert coding.frozen(wf, mid) == standard


@pytest.mark.skipif(os.name != "nt", reason="Windows literal alias capture")
def test_real_mcp_frozen_alias_refuses_before_dialog(mcp_world, monkeypatch):
    """Preserve the MCP pre-consent capture guard with a real frozen tree and no capture double."""
    core, root, wf, mid, standard = mcp_world
    # restated (lead ruling, 0.5.1): R2 refuses an unconfirmed mission before the capture guard, so the mission is
    # confirmed through the MCP door first, as in the in-scope grant case; a confirmation here only reads the status.
    monkeypatch.setattr(coding, "advance", lambda wf, mid: service.status(wf, mid))

    async def confirm():
        async with core.Client(core.build_server(), elicitation_handler=core.named) as client:
            return await core.finished(client, core.data(await client.call_tool("g6_mission_confirm",
                                                                                {"mission_id": mid})))

    assert asyncio.run(confirm())["ok"] is True
    assert not wf.runtime.confirmation_pending(mid)
    snapshot = bench._repo(standard["snapshot"], wf.venture_id)
    literal_alias = bench._literal_path(snapshot / "policy.py.")
    before = _evidence(wf)

    async def no_dialog(*args, **kwargs):
        pytest.fail("a frozen alias reached the MCP consent dialog")

    async def call():
        async with core.Client(core.build_server(), elicitation_handler=no_dialog) as client:
            return await fu2._submit_grant(core, client, mid, root)

    literal_alias.write_bytes(b"ALIAS_MUST_NOT_BE_EXECUTED\n")
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 4, CRLF checkout): the invariant is "unchanged by the
    # refused call". A Windows checkout may store the frozen snapshot with CRLF line endings (the same class
    # as the known Windows-clone CRLF defect owed in 0.5.0), so compare with the snapshot's exact bytes read
    # just before the call instead of the LF fixture constant.
    snapshot_bytes = (snapshot / "policy.py").read_bytes()
    assert snapshot_bytes
    try:
        with _watch_execution():
            got = asyncio.run(call())
        assert got["completion_state"] == "blocked-escalated", got
        assert got["warning_card"]["code"] == CHANGED, got
        assert _evidence(wf) == before
        assert (snapshot / "policy.py").read_bytes() == snapshot_bytes
        assert coding.frozen(wf, mid) == standard
    finally:
        literal_alias.unlink()
