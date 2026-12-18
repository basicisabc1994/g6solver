# SPDX-License-Identifier: Apache-2.0
"""Unreadable metadata cannot establish absence, reset history, or consume a position."""
import ast
import copy
import errno
import os
from functools import lru_cache
from pathlib import Path

import pytest

from g6.harness.workflow import _store, lifecycle, policy, session_store as ss, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord
from tests.workflow.kit import PROJECT, TASK, started

SESSION = "d" * 64
OCCURRENCE = "f" * 64


class Cut(BaseException):
    """A process cut after the ledger append, before publication."""


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def hook(record, run):
    return tw.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                           data=dict(event="prompt", input_schema="valid"))


def decision(record, run, kind):
    data = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result=kind, generation=0)
    if kind == "approved":
        data["approval_sha256"] = "a" * 64
    return tw.append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown",
                           occurrence_id=OCCURRENCE, data=data)


def positions(record):
    return sorted(e.data["seq"] for e in record.events() if e.data.get("session_id") == SESSION)


def fail_lstat(patch, watched, fault="eacces"):
    lstat = os.lstat

    def denied(path, *args, **kwargs):
        if Path(path) == watched:
            if fault == "sharing":
                raise PermissionError(errno.EACCES, "injected sharing violation", str(path), 32)
            if fault == "permission":
                raise PermissionError(errno.EACCES, "injected permission error")
            raise OSError(errno.EACCES, "injected metadata failure")
        return lstat(path, *args, **kwargs)

    patch.setattr(os, "lstat", denied)


def forbid_session_writes(patch, record, state):
    replace, append = os.replace, record.append

    def no_publication(source, destination, *args, **kwargs):
        if Path(destination) == state:
            pytest.fail("an unreadable preflight published session state")
        return replace(source, destination, *args, **kwargs)

    def no_append(event):
        if event.data.get("session_id") == SESSION:
            pytest.fail("an unreadable preflight appended a session event")
        return append(event)

    patch.setattr(os, "replace", no_publication)
    patch.setattr(record, "append", no_append)


@pytest.mark.parametrize("kind", ["declined", "approved", "missing", "invalid"])
@pytest.mark.parametrize("fault", ["eacces", "permission", "sharing"])
def test_hinted_chain_unreadable_takes_no_position_and_recovers(record, monkeypatch, kind, fault):
    first = started(record)
    assert hook(record, first).seq == 0
    own = started(record, "approval")
    state = ss.session_path(record, SESSION)
    chain = record.run_chain(TASK, own).path
    replace = os.replace

    def cut(source, destination):
        if Path(destination) == state and b"candidate_approval" in chain.read_bytes():
            raise Cut
        return replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", cut)
        with pytest.raises(Cut):
            decision(record, own, kind)
    assert positions(record) == [0, 1]
    assert ss.load_session(record, SESSION, TASK)["next_seq"] == 1
    watched = (state, chain, record.run_chain(TASK, first).path)
    before = {path: path.read_bytes() for path in watched}
    with monkeypatch.context() as patch:
        fail_lstat(patch, chain, fault)
        forbid_session_writes(patch, record, state)
        refused = hook(record, first)
        assert refused.status == "missing" and refused.missing == ("record_unreadable",), refused
        assert {path: path.read_bytes() for path in watched} == before
    assert positions(record) == [0, 1]
    assert hook(record, first).seq == 2
    assert hook(record, first).seq == 3
    assert positions(record) == [0, 1, 2, 3]


@pytest.mark.parametrize("fault", ["eacces", "permission", "sharing"])
def test_unreadable_state_refuses_without_append_or_publication_then_recovers(record, monkeypatch, fault):
    run = started(record)
    assert hook(record, run).seq == 0
    assert hook(record, run).seq == 1
    state = ss.session_path(record, SESSION)
    chain = record.run_chain(TASK, run).path
    before = {path: path.read_bytes() for path in (state, chain)}
    with monkeypatch.context() as patch:
        fail_lstat(patch, state, fault)
        forbid_session_writes(patch, record, state)
        result = hook(record, run)
        assert result.missing == ("record_unreadable",), result
        assert {path: path.read_bytes() for path in (state, chain)} == before
    assert positions(record) == [0, 1]
    assert hook(record, run).seq == 2
    assert positions(record) == [0, 1, 2]


@pytest.mark.parametrize("error", [errno.ENOENT, errno.ENOTDIR])
@pytest.mark.parametrize("reader", ["plain", "chain", "tasks", "runs", "state"])
def test_explicit_missing_names_still_mean_absent(record, monkeypatch, error, reader):
    path = record.root / "missing"
    if reader == "tasks":
        path = record.root / "tasks"
    elif reader == "runs":
        path = record._task_dir(TASK) / "runs"
    elif reader == "state":
        path = ss.session_path(record, SESSION)
    lstat = os.lstat

    def absent(candidate, *args, **kwargs):
        if Path(candidate) == path:
            raise OSError(error, "injected explicit absence")
        return lstat(candidate, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", absent)
        if reader == "plain":
            assert _store.plain(path) is False
        elif reader == "chain":
            assert _store.Chain(path).entries() == []
        elif reader == "tasks":
            assert record.tasks() == ()
        elif reader == "runs":
            assert record._run_ids(TASK) == []
        else:
            assert ss._read_state(path, SESSION) is None


@pytest.mark.parametrize("reader", ["tasks", "runs"])
def test_unreadable_record_inventory_is_unknown(record, monkeypatch, reader):
    run = started(record)
    folder = record.root / "tasks" if reader == "tasks" else record.run_chain(TASK, run).path.parent
    with monkeypatch.context() as patch:
        fail_lstat(patch, folder)
        with pytest.raises(_store.RecordUnreadable):
            record.tasks() if reader == "tasks" else record._run_ids(TASK)


@pytest.mark.parametrize("legacy", [policy.SESSION_SUFFIX, policy.SESSION_ACCOUNTING])
def test_strict_legacy_cleanup_cannot_claim_an_unreadable_peer_absent(record, monkeypatch, legacy):
    run = started(record)
    assert hook(record, run).seq == 0
    state = ss.session_path(record, SESSION)
    peer = state.with_name(SESSION + legacy)
    peer.write_bytes(b"obsolete")
    with monkeypatch.context() as patch:
        fail_lstat(patch, peer)
        with pytest.raises(OSError, match="obsolete session removal unfinished"):
            ss._discard_legacy(state, SESSION, strict=True)
    assert peer.read_bytes() == b"obsolete"


@pytest.mark.parametrize("scope", ["task", "run"])
def test_deletion_of_unstatable_scope_is_incomplete(record, monkeypatch, scope):
    run = started(record)
    assert hook(record, run).seq == 0
    path = record._task_dir(TASK) if scope == "task" else record.run_chain(TASK, run).path
    chain = record.run_chain(TASK, run).path
    before = chain.read_bytes()
    with monkeypatch.context() as patch:
        fail_lstat(patch, path)
        result = lifecycle.delete(PROJECT, scope=scope, ident=TASK if scope == "task" else run, by="fixture")
        assert result["status"] == "incomplete", result
    assert chain.read_bytes() == before


def test_store_contains_no_suppressing_lexists():
    assert "os.path.lexists" not in Path(_store.__file__).read_text(encoding="utf-8")


def test_observed_chain_cannot_reset_during_the_core_loader_probe(record, monkeypatch):
    """After positive metadata, a later denied core-loader probe must propagate too."""
    run = started(record)
    assert hook(record, run).seq == 0
    chain = record.run_chain(TASK, run)
    stat = Path.stat

    def denied(path, *args, **kwargs):
        if path == chain.path and isinstance(path, _store._RequiredLedgerPath):
            raise PermissionError(errno.EACCES, "injected second probe failure")
        return stat(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "stat", denied)
        with pytest.raises(_store.RecordUnreadable):
            chain.entries()
    assert positions(record) == [0]
    assert hook(record, run).seq == 1


def test_initially_absent_chain_rechecks_metadata_without_suppressing_eacces(record, monkeypatch):
    chain = record.run_chain(TASK, "a" * 32)
    lstat = os.lstat

    def denied(path, *args, **kwargs):
        if path == chain.path and isinstance(path, _store._CheckedLedgerPath):
            raise PermissionError(errno.EACCES, "injected later name probe failure")
        return lstat(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", denied)
        with pytest.raises(_store.RecordUnreadable):
            chain._ledger()


def test_unreadable_obsolete_peer_never_replaces_published_authority(record, monkeypatch):
    run = started(record)
    assert hook(record, run).seq == 0
    state = ss.session_path(record, SESSION)
    peer = state.with_name(SESSION + policy.SESSION_SUFFIX)
    peer.write_bytes(b"obsolete")
    before = state.read_bytes()
    with monkeypatch.context() as patch:
        fail_lstat(patch, peer)
        assert ss.load_session(record, SESSION, TASK)["next_seq"] == 1
    assert state.read_bytes() == before
    assert peer.read_bytes() == b"obsolete"


@pytest.mark.parametrize("module,function,argument", [
    (_store, "_replace_bytes", "part"),
    (_store, "_atomic_state_bytes", "part"),
    (_store, "keep", "part"),
    (_store, "keep", "path"),
    (ss, "_discard_legacy", "legacy"),
    (ss, "_published", "p"),
], ids=["preserved-temp", "atomic-temp", "rewrite-temp", "empty-rewrite", "strict-legacy", "optional-legacy"])
def test_auxiliary_workflow_probe_never_claims_unreadable_absence(monkeypatch, module, function, argument):
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    body = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == function)
    probes = [node for node in ast.walk(body) if isinstance(node, ast.Call) and (
        isinstance(node.func, ast.Name) and node.func.id == "named_exists"
        or isinstance(node.func, ast.Attribute) and ast.unparse(node.func) == "os.path.lexists")]
    call = copy.deepcopy(next(node for node in probes if ast.unparse(node.args[0]) == argument))
    call.args[0] = ast.Name(id="watched", ctx=ast.Load())
    watched = Path("synthetic-unstatable-peer")

    def denied(path, *args, **kwargs):
        assert Path(path) == watched
        raise OSError(errno.EACCES, "injected auxiliary metadata failure")

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", denied)
        with pytest.raises(OSError) as error:
            eval(compile(ast.fix_missing_locations(ast.Expression(call)), function, "eval"),
                 {**vars(module), "watched": watched})
        assert error.value.errno == errno.EACCES


@lru_cache(maxsize=None)
def _site_calls(file):
    """Isolate each actual probe expression without importing optional component runtimes.

    This exercises the site's real callable, with only its path argument replaced.
    Restoring a suppressing probe at any frozen site makes that site's EACCES
    assertion fail. Product-level recovery is tested separately above.
    """
    root = Path(__file__).resolve().parents[2]
    tree = ast.parse((root / file).read_text(encoding="utf-8"))
    found = []
    for node in sorted(ast.walk(tree), key=lambda n: (getattr(n, "lineno", 0), getattr(n, "col_offset", 0))):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        method = node.func.attr
        if method not in {"exists", "lexists", "isfile", "isdir", "is_file", "is_dir"}:
            continue
        receiver = ast.unparse(node.func.value)
        if receiver in {"os.path", "_fs_probe"}:
            target = ast.unparse(node.args[0])
        else:
            target = receiver
        kind = {"lexists": "exists", "isfile": "is_file", "isdir": "is_dir"}.get(method, method)
        found.append((target, kind, node))
    return found


# Frozen original sites: file, argument, kind, identical-call ordinal, original line.
_CONVERTED_SITES = (
    ('src/g6/harness/improvement.py', 'self.path', 'exists', 0, 113),
    ('src/g6/harness/improvement.py', 'self.head', 'exists', 0, 113),
    ('src/g6/harness/improvement.py', 'self.head', 'exists', 1, 119),
    ('src/g6/harness/improvement.py', 'self.path', 'exists', 1, 124),
    ('src/g6/harness/improvement.py', 'self.path', 'exists', 2, 128),
    ('src/g6/harness/improvement.py', "workspace / 'store.jsonl'", 'is_file', 0, 245),
    ('src/g6/harness/workflow/adapters.py', 'report', 'is_file', 0, 275),
    ('src/g6/harness/workflow/evidence.py', 'path', 'is_file', 0, 34),
    ('src/g6/harness/workflow/evidence.py', "base / '__init__.py'", 'is_file', 0, 116),
    ('src/g6/harness/workflow/evidence.py', "base / '__init__.py'", 'is_file', 1, 119),
    ('src/g6/harness/workflow/evidence.py', 'candidate', 'is_file', 0, 129),
    ('src/g6/harness/workflow/evidence.py', "folder / 'conftest.py'", 'is_file', 0, 151),
    ('src/g6/harness/workflow/evidence.py', 'initializer', 'is_file', 0, 198),
    ('src/g6/harness/workflow/evidence.py', 'initializer', 'is_file', 1, 686),
    ('src/g6/harness/workflow/lifecycle.py', 'path', 'exists', 0, 155),
    ('src/g6/harness/workflow/lifecycle.py', 'path', 'exists', 1, 234),
    ('src/g6/harness/workflow/lifecycle.py', 'chain.path', 'exists', 0, 291),
    ('src/g6/harness/workflow/lifecycle.py', 'folder', 'is_dir', 0, 375),
    ('src/g6/harness/workflow/lifecycle.py', 'p', 'exists', 0, 531),
    ('src/g6/harness/workflow/lifecycle.py', 'index', 'exists', 0, 537),
    ('src/g6/harness/workflow/lifecycle.py', 'root', 'exists', 0, 686),
    ('src/g6/harness/workflow/lifecycle.py', 'record.root', 'is_dir', 0, 723),
    ('src/g6/harness/workflow/lifecycle.py', 'p', 'is_file', 0, 756),
    ('src/g6/harness/workflow/lifecycle.py', "record.root / 'tasks' / ident", 'exists', 0, 760),
    ('src/g6/harness/workflow/lifecycle.py', 'record.root', 'is_dir', 1, 846),
    ('src/g6/harness/workflow/lifecycle.py', "folder / 'runs'", 'is_dir', 0, 879),
    ('src/g6/harness/workflow/lifecycle.py', 'paths[0]', 'exists', 0, 892),
    ('src/g6/harness/workflow/lifecycle.py', 'path', 'exists', 2, 943),
    ('src/g6/harness/workflow/lifecycle.py', 'path', 'exists', 3, 1162),
    ('src/g6/harness/workflow/lifecycle.py', 'record.root', 'is_dir', 2, 1163),
)


@pytest.mark.parametrize("site", _CONVERTED_SITES, ids=lambda s: f"{s[0]}:{s[4]}:{s[2]}:{s[3]}")
def test_each_converted_probe_refuses_eacces_instead_of_claiming_absence(monkeypatch, site):
    from g6.core import fs_probe

    file, argument, kind, ordinal, _ = site
    matches = [node for target, method, node in _site_calls(file) if (target, method) == (argument, kind)]
    call = copy.deepcopy(matches[ordinal])
    if ast.unparse(call.func.value) in {"os.path", "_fs_probe"}:
        call.args[0] = ast.Name(id="watched", ctx=ast.Load())
    else:
        call.func.value = ast.Name(id="watched", ctx=ast.Load())
    expression = compile(ast.fix_missing_locations(ast.Expression(call)), file, "eval")
    watched = Path("synthetic-unstatable-name")

    def evaluate():
        return eval(expression, {"watched": watched, "os": os, "_fs_probe": fs_probe})

    def fault(number):
        def fail(path, *args, **kwargs):
            assert Path(path) == watched
            raise OSError(number, "injected metadata failure")
        return fail

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", fault(errno.EACCES))
        with pytest.raises(OSError) as error:
            evaluate()
        assert error.value.errno == errno.EACCES
        for absent in (errno.ENOENT, errno.ENOTDIR):
            patch.setattr(os, "lstat", fault(absent))
            assert evaluate() is False


def test_lifecycle_run_chain_path_has_no_exists_probe():
    file = "src/g6/harness/workflow/lifecycle.py"
    root = Path(__file__).resolve().parents[2]
    tree = ast.parse((root / file).read_text(encoding="utf-8"))
    owners = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and any(
        isinstance(part, ast.Assign) and ast.unparse(part.value) == "record.run_chain(task, ident).path"
        for part in ast.walk(node))]
    assert len(owners) == 1, "the run-chain path assignment must have one enclosing function"
    owner = owners[0]
    probes = [(target, node.lineno) for target, kind, node in _site_calls(file)
              if kind == "exists" and owner.lineno <= node.lineno <= owner.end_lineno and (
                  target == "path" or any(
                      isinstance(part, ast.Attribute) and part.attr == "path"
                      and isinstance(part.value, ast.Call)
                      and ast.unparse(part.value.func) == "record.run_chain"
                      for part in ast.walk(ast.parse(target, mode="eval"))))]
    assert not probes, f"run-chain path must have no exists probe in {owner.name}: {probes}"
