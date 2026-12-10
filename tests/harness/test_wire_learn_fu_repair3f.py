# SPDX-License-Identifier: Apache-2.0
"""Repair 3 completion step 3: impossible trees never reach the permission dialog."""
import asyncio
import builtins
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.workforce import api, bench, coding, coding_learning as cl
from g6.workforce.decisions import principal

from . import test_wire_learn_fu_repair2 as fu2

world = fu2.world
CHANGED = "G6_E_WORKFORCE_PROBE_CONTENT_CHANGED"
PROBE_PREFIX = "g6_execution_probe_"
DEVICE_TREES = [{name: "VALUE = 1\n"} for name in (
    "CON", "prn.py", "Aux.txt", "NUL", "COM1.py", "com9", "LPT1", "lpt9.txt", "dir/con.py",
    "COM\u00c2\u00b9.py", "lpt\u00c2\u00b2.txt", "COM\u00c2\u00b3", "com0.py", "LPT0")]
BACKSLASH_TREE = {"extra/helper.py": "one", "extra\\helper.py": "two"}
BAD_TREES = [
    *DEVICE_TREES,
    {"extra.py": "one", "EXTRA.py": "two"},
    {"extra/a.py": "one", "EXTRA/b.py": "two"},
    {"extra": "file", "EXTRA/helper.py": "child"},
    BACKSLASH_TREE,
    {"file:stream": "stream"},
]
# LEAD NOTE 2026-12-10 (wire-learn-fu GREEN): step 5 refuses a reserved device stem or Windows spelling lexically, before any probe scratch.
LEXICAL_TREES = [*DEVICE_TREES, BACKSLASH_TREE]


def _evidence(wf):
    return list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))


def _record_probes(monkeypatch):
    made = []
    real_mkdtemp = tempfile.mkdtemp

    def mkdtemp(*args, **kwargs):
        result = real_mkdtemp(*args, **kwargs)
        if kwargs.get("prefix") == PROBE_PREFIX:
            made.append(Path(result))
        return result

    monkeypatch.setattr(tempfile, "mkdtemp", mkdtemp)
    return made


def _no_execution(monkeypatch):
    seen = []

    def ran(*args, **kwargs):
        seen.append(args)
        pytest.fail("a permission preflight executed repository code")

    monkeypatch.setattr(cl.patch_checks, "_observe", ran)
    monkeypatch.setattr(coding.truth, "run_suite", ran)
    return seen


@pytest.mark.skipif(os.name != "nt", reason="Windows device and alias semantics")
@pytest.mark.parametrize("files", BAD_TREES, ids=lambda files: "|".join(files))
def test_impossible_patch_refused_before_person(world, monkeypatch, files):
    wf, mid, standard = world
    monkeypatch.setattr(coding, "frozen", lambda *args: {**standard, "permissions": {"files": list(files)}})
    made = _record_probes(monkeypatch)
    seen = _no_execution(monkeypatch)
    before = _evidence(wf)
    with pytest.raises(ValueError, match=CHANGED):
        api.allow_execution(wf, "project", lambda lines: pytest.fail("impossible tree reached the person"),
                            mission_id=mid, files=files)
    assert _evidence(wf) == before and seen == []
    assert all(not path.exists() for path in made), "a probe directory or file survived refusal"
    if files in LEXICAL_TREES:
        # LEAD NOTE 2026-12-10 (wire-learn-fu GREEN): a device stem or Windows spelling is refused before the probe.
        assert made == [], "a lexically impossible tree reached the probe scratch"
    elif "file:stream" not in files:
        assert made, "the full change was never tested in a scratch directory"


@pytest.mark.skipif(os.name != "nt", reason="Windows device capture")
def test_new_repository_device_refused_before_person(world, monkeypatch):
    wf, _, standard = world
    root = bench._repo(standard["snapshot"], wf.venture_id)
    literal = bench._literal_path(root / "aux")
    literal.write_bytes(b"LITERAL\n")
    monkeypatch.setattr(coding.repo_tests, "_git", lambda source, *args: (
        b"" if args[0] == "status" else standard["baseline_revision"].encode()))
    made = _record_probes(monkeypatch)
    seen = _no_execution(monkeypatch)
    before = _evidence(wf)
    try:
        with pytest.raises(ValueError, match=CHANGED):
            api.allow_execution(wf, standard["snapshot"], lambda lines: pytest.fail("device reached the person"))
        assert _evidence(wf) == before and seen == []
        assert all(not path.exists() for path in made)
    finally:
        literal.unlink()


@pytest.mark.parametrize("existing", [False, True], ids=["new", "existing"])
def test_ordinary_tree_is_probed_before_one_question_and_one_grant(world, monkeypatch, existing):
    wf, mid, standard = world
    root = bench._repo(standard["snapshot"], wf.venture_id)
    (root / "extra").mkdir()
    (root / "extra" / "helper.py").write_bytes(b"HELPER = 1\n")
    tree = {"policy.py": fu2.BASE, "extra/helper.py": b"HELPER = 1\n"}
    standard = {**standard, "baseline_digest": fu2._expected(tree), "permissions": {"files": ["policy.py"]}}
    monkeypatch.setattr(coding, "frozen", lambda *args: standard)
    monkeypatch.setattr(coding.repo_tests, "_git", lambda source, *args: (
        b"" if args[0] == "status" else standard["baseline_revision"].encode()))
    made = _record_probes(monkeypatch)
    seen = _no_execution(monkeypatch)
    writes, asked = [], []
    real_open = builtins.open

    def opening(path, mode="r", *args, **kwargs):
        if mode == "xb":
            writes.append(os.fspath(path))
            if os.name == "nt":
                assert os.fspath(path).startswith("\\\\?\\")
        return real_open(path, mode, *args, **kwargs)

    def approve(lines):
        assert made and all(not path.exists() for path in made), "probe cleanup must precede consent"
        assert writes, "the probe must use exclusive materialization"
        assert _evidence(wf) == []
        asked.append(lines)
        return "Ada"

    monkeypatch.setattr(builtins, "open", opening)
    kwargs = {"mission_id": mid, "files": {"policy.py": fu2.PATCH.decode()}} if existing else {}
    if existing:
        tree["policy.py"] = fu2.PATCH
    grant = api.allow_execution(wf, "project" if existing else standard["snapshot"], approve, **kwargs)
    assert grant["digest"] == fu2._expected(tree)
    assert len(asked) == len(_evidence(wf)) == 1 and seen == []
    assert all(not path.exists() for path in made)
    assert len(writes) == len(tree) * len(made), "every probe must materialize the full tree"


def test_cleanup_failure_refuses_before_person(world, monkeypatch):
    wf, mid, standard = world
    monkeypatch.setattr(coding, "frozen", lambda *args: {**standard, "permissions": {"files": ["policy.py"]}})
    made = _record_probes(monkeypatch)
    seen = _no_execution(monkeypatch)
    real_rmdir = os.rmdir
    refused = []

    def rmdir(path, *args, **kwargs):
        if any(Path(path) == bench._literal_path(root) for root in made):
            refused.append(Path(path))
            raise OSError("injected probe directory deletion failure")
        return real_rmdir(path, *args, **kwargs)

    monkeypatch.setattr(os, "rmdir", rmdir)
    before = _evidence(wf)
    try:
        with pytest.raises(ValueError, match=CHANGED):
            api.allow_execution(wf, "project", lambda lines: pytest.fail("failed cleanup reached the person"),
                                mission_id=mid, files={"policy.py": fu2.PATCH.decode()})
        assert refused and _evidence(wf) == before and seen == []
        assert all(list(path.iterdir()) == [] for path in made if path.exists()), "probe files survived cleanup"
    finally:
        # The injected refusal leaves an empty root. Remove it with the real operation.
        for path in made:
            if path.exists():
                real_rmdir(path)


def test_bare_record_route_cannot_record_unprobed_terms(world, monkeypatch):
    wf, _, standard = world
    seen = _no_execution(monkeypatch)
    before = _evidence(wf)
    with pytest.raises(ValueError, match=CHANGED):
        coding.allow_execution(wf, {"repository": "project", "revision": standard["baseline_revision"],
                                    "digest": standard["baseline_digest"], "lines": ["unprobed"]},
                               reason="test", decided_by="Ada", principal=principal("Ada", channel="approver"))
    assert _evidence(wf) == before and seen == []


@pytest.mark.parametrize("fault", ["exclusive_collision", "ordinary_open", "identity", "create_error"])
def test_probe_fault_refuses_before_person_and_removes_scratch(world, monkeypatch, fault):
    wf, mid, standard = world
    monkeypatch.setattr(coding, "frozen", lambda *args: {**standard, "permissions": {"files": ["policy.py"]}})
    made = _record_probes(monkeypatch)
    seen = _no_execution(monkeypatch)
    real_open, real_fstat = builtins.open, os.fstat
    ordinary_fds = set()
    injected = []

    def opening(path, mode="r", *args, **kwargs):
        # builtins.open here is only materialization; baseline capture uses io.open.
        if mode == "xb" and fault in {"exclusive_collision", "create_error"}:
            injected.append(fault)
            if fault == "exclusive_collision":
                raise FileExistsError("injected O_EXCL collision")
            raise OSError("injected file creation failure")
        if mode == "rb" and fault == "ordinary_open":
            injected.append(fault)
            raise OSError("injected ordinary open failure")
        stream = real_open(path, mode, *args, **kwargs)
        ordinary_fds.discard(stream.fileno())
        if mode == "rb":
            ordinary_fds.add(stream.fileno())
        return stream

    def fstat(fd):
        actual = real_fstat(fd)
        if fd in ordinary_fds and fault == "identity":
            injected.append(fault)
            return SimpleNamespace(st_dev=actual.st_dev, st_ino=actual.st_ino + 1)
        return actual

    monkeypatch.setattr(builtins, "open", opening)
    monkeypatch.setattr(os, "fstat", fstat)
    before = _evidence(wf)
    with pytest.raises(ValueError, match=CHANGED):
        api.allow_execution(wf, "project", lambda lines: pytest.fail("failed probe reached the person"),
                            mission_id=mid, files={"policy.py": fu2.PATCH.decode()})
    assert injected and made
    assert _evidence(wf) == before and seen == []
    assert all(not path.exists() for path in made)


@pytest.mark.parametrize("valid", [False, True], ids=["stream", "ordinary"])
def test_record_route_itself_probes_captured_terms(world, monkeypatch, valid):
    wf, _, standard = world
    tree = {"policy.py" if valid else "file:stream": fu2.BASE}
    terms = {"repository": "project", "revision": standard["baseline_revision"],
             "digest": fu2._expected(tree), "lines": ["recording test"], "_tree": iter(tree.items())}
    made = _record_probes(monkeypatch)
    seen = _no_execution(monkeypatch)

    def record():
        return coding.allow_execution(wf, terms, reason="test", decided_by="Ada",
                                      principal=principal("Ada", channel="approver"))

    if valid:
        record()
        assert len(_evidence(wf)) == 1
        assert "_tree" not in _evidence(wf)[0]["detail"]
    else:
        with pytest.raises(ValueError, match=CHANGED):
            record()
        assert _evidence(wf) == []
    # LEAD NOTE 2026-12-10 (wire-learn-fu GREEN): the stream spelling is refused lexically, before any probe scratch.
    assert (made if valid else made == []) and all(not path.exists() for path in made) and seen == []


@pytest.mark.skipif(os.name != "nt", reason="Windows aux baseline capture")
def test_aux_capture_refuses_before_any_alias_read(world, monkeypatch):
    wf, _, standard = world
    root = bench._repo(standard["snapshot"], wf.venture_id)
    literal = bench._literal_path(root / "aux")
    literal.write_bytes(b"LITERAL\n")
    real_read = bench._ReplaySource.read_bytes
    reads = []

    def read(path):
        # All content reads, including a device read, must follow the checked open.
        stream = path.open("rb")
        try:
            reads.append(path)
            if path.name == "aux":
                return b"ALIAS_MUST_NOT_BE_READ"
            return stream.read()
        finally:
            stream.close()

    monkeypatch.setattr(bench._ReplaySource, "read_bytes", read)
    real_rglob = Path.rglob
    monkeypatch.setattr(Path, "rglob", lambda path, *args, **kwargs: (
        iter(sorted(real_rglob(path, *args, **kwargs), key=lambda p: p.name != "aux"))
        if path == root else real_rglob(path, *args, **kwargs)))
    try:
        with pytest.raises(ValueError, match=CHANGED):
            bench._replay_tree(root, {})
        assert reads == []
    finally:
        monkeypatch.setattr(bench._ReplaySource, "read_bytes", real_read)
        literal.unlink()


@pytest.mark.usefixtures("declared_mcp_grants")
def test_existing_mcp_door_refuses_before_dialog(world, monkeypatch):
    core = fu2._mcp_helpers()
    from g6.mcp import mission

    wf, _, standard = world
    root = bench._repo(standard["snapshot"], wf.venture_id)
    # Registration/Git are metadata adapters here; the real grant preflight sees a stream entry.
    monkeypatch.setattr(api, "bind", lambda: wf)
    monkeypatch.setattr(mission.repo_tests, "checked_repo", lambda repo: root)
    monkeypatch.setattr(mission.repo_tests, "_git", lambda source, *args: (
        b"" if args[0] == "status" else standard["baseline_revision"].encode()))
    monkeypatch.setattr(mission.repo_tests, "change", lambda *args: type("Change", (), {"files": []})())
    monkeypatch.setattr(mission, "_open_coding", lambda *args: [])
    monkeypatch.setattr(mission, "register", lambda *args: standard["snapshot"])
    # A literal stream filename cannot be made on Windows; inject only the capture boundary.
    monkeypatch.setattr(Path, "rglob", lambda path, pattern: iter([root / "file:stream"]) if path == root else iter([]))
    monkeypatch.setattr(bench._ReplaySource, "read_bytes", lambda path: b"STREAM\n")
    monkeypatch.setattr(coding, "content_digest", lambda source: fu2._expected({"file:stream": b"STREAM\n"}))
    monkeypatch.setenv("G6_MCP_SENSITIVE", "workforce.mission")
    made = _record_probes(monkeypatch)
    seen = _no_execution(monkeypatch)
    before = _evidence(wf)

    async def fail_dialog(*args, **kwargs):
        pytest.fail("an impossible tree reached the MCP dialog")

    async def call():
        async with core.Client(core.build_server(), elicitation_handler=fail_dialog) as client:
            return await core.finished(client, core.data(await client.call_tool("g6_mission_create", {
                "repo": str(root), "objective": "preserve accepts", "module": "policy.py", "function": "accepts"})))

    got = asyncio.run(call())
    assert got["completion_state"] == "blocked-escalated"
    assert got["warning_card"]["code"] == CHANGED
    assert _evidence(wf) == before and seen == []
    assert all(not path.exists() for path in made)
