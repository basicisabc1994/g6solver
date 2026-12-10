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


@pytest.mark.parametrize("boot", ["_ISOLATED_BOOT", "_SUITE_BOOT"])
def test_child_source_inventory_is_unknown_when_unstatable(monkeypatch, boot):
    from g6.workforce import truth

    tree = ast.parse(getattr(truth, boot))
    call = next(node for node in ast.walk(tree) if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name) and node.func.id == "_g6_source_dir")
    expression = ast.Expression(ast.Call(func=copy.deepcopy(call.func),
                                       args=[ast.Name(id="watched", ctx=ast.Load())], keywords=[]))
    namespace = {"watched": Path("synthetic-source-directory")}
    exec(truth._SOURCE_PROBE, namespace)

    def denied(*args, **kwargs):
        raise OSError(errno.EACCES, "injected child source metadata failure")

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", denied)
        with pytest.raises(OSError) as error:
            eval(compile(ast.fix_missing_locations(expression), "child source probe", "eval"), namespace)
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
    ('src/g6/_agentic/ledger.py', 'target', 'exists', 0, 164),
    ('src/g6/_allowance/store.py', 'path', 'exists', 0, 246),
    ('src/g6/_context_engine/_engine.py', 'folder', 'is_dir', 0, 214),
    ('src/g6/_context_engine/_engine.py', 'before', 'exists', 0, 263),
    ('src/g6/_context_engine/_engine.py', "store.index_path('sqlite', staged)", 'exists', 0, 287),
    ('src/g6/_context_engine/_engine.py', 'path', 'exists', 0, 295),
    ('src/g6/_context_engine/_engine.py', 'path', 'is_file', 0, 680),
    ('src/g6/_context_engine/_lexical.py', 'self.path', 'exists', 0, 76),
    ('src/g6/_context_engine/_lexical.py', 'self.path', 'exists', 1, 104),
    ('src/g6/_context_engine/_refresh.py', "f / '.git'", 'exists', 0, 58),
    ('src/g6/_context_engine/_refresh.py', 'before', 'exists', 0, 185),
    ('src/g6/_context_engine/_refresh.py', 'path', 'exists', 0, 256),
    ('src/g6/_context_engine/_registry.py', 'self.path', 'exists', 0, 223),
    ('src/g6/_context_engine/_registry.py', 'path', 'exists', 0, 601),
    ('src/g6/_context_engine/_registry.py', 'folder', 'is_dir', 0, 842),
    ('src/g6/_context_engine/_walk.py', "folder / '.git'", 'exists', 0, 157),
    ('src/g6/_context_engine/_walk.py', 'real', 'is_dir', 0, 199),
    ('src/g6/abstraction/server.py', 'path', 'exists', 0, 155),
    ('src/g6/agents/_runtime/cli.py', 'Path(named)', 'is_file', 0, 94),
    ('src/g6/agents/_runtime/gate.py', "place / '.git'", 'exists', 0, 74),
    ('src/g6/agents/_runtime/model.py', 'resolved', 'is_dir', 0, 169),
    ('src/g6/agents/_runtime/model.py', "place / '.git'", 'exists', 0, 198),
    ('src/g6/agents/agent_codex/adapter.py', 'last', 'is_file', 0, 193),
    ('src/g6/algebra/sage.py', 'Path(named)', 'is_file', 0, 69),
    ('src/g6/algorithm_design/autonomous.py', 'path', 'is_file', 0, 239),
    ('src/g6/algorithm_design/autonomous.py', 'p', 'is_file', 0, 250),
    ('src/g6/allowance.py', 'path', 'exists', 0, 169),
    ('src/g6/cli/__init__.py', 'p', 'is_dir', 0, 61),
    ('src/g6/cli/doctor.py', 'home', 'is_dir', 0, 69),
    ('src/g6/cli/doctor.py', 'p', 'exists', 0, 73),
    ('src/g6/cli/doctor.py', 'record()', 'exists', 0, 311),
    ('src/g6/cli/doctor.py', "folder / '.git'", 'exists', 0, 195),
    ('src/g6/cli/doctor.py', 'root.joinpath(*parts)', 'is_file', 0, 396),
    ('src/g6/cli/doctor.py', 'path', 'is_file', 0, 421),
    ('src/g6/cli/hook_install.py', 'receipt', 'exists', 0, 292),
    ('src/g6/cli/setup.py', 'target', 'exists', 0, 174),
    ('src/g6/code/_roots.py', 'file', 'exists', 0, 212),
    ('src/g6/code/_roots.py', 'real', 'is_file', 0, 327),
    ('src/g6/code/_roots.py', 'real', 'is_dir', 0, 329),
    ('src/g6/code/_roots.py', 'real', 'exists', 0, 331),
    ('src/g6/code/_roots.py', 'real', 'exists', 1, 355),
    ('src/g6/code/_roots.py', 'real', 'is_dir', 1, 355),
    ('src/g6/code/_roots.py', 'real.parent', 'is_dir', 0, 357),
    ('src/g6/code/_roots.py', 'entry', 'is_dir', 0, 479),
    ('src/g6/code/_roots.py', 'entry', 'is_file', 0, 482),
    ('src/g6/code/adapt_webpage/checks.py', 'path', 'is_file', 0, 163),
    ('src/g6/code/component_creator/block.py', 'found', 'is_file', 0, 117),
    ('src/g6/code/component_creator/render.py', 'target', 'exists', 0, 225),
    ('src/g6/code/swe_diagnostics/read.py', 'real', 'exists', 0, 120),
    ('src/g6/code/swe_diagnostics/read.py', 'real', 'is_file', 0, 122),
    ('src/g6/coding_agent_gate/references.py', 'target', 'is_file', 0, 202),
    ('src/g6/coding_agent_gate/references.py', 'target', 'is_dir', 0, 202),
    ('src/g6/coding_agent_gate/references.py', 'target', 'is_dir', 1, 205),
    ('src/g6/cogarch/cog_arch_actr/memory.py', 'self.path', 'is_file', 0, 109),
    ('src/g6/cogarch/cog_arch_aixi/block.py', 'path', 'is_file', 0, 140),
    ('src/g6/cogarch/cog_arch_aixi/block.py', 'path', 'is_file', 1, 169),
    ('src/g6/cogarch/cog_arch_gps/block.py', 'path', 'is_file', 0, 198),
    ('src/g6/cogarch/cog_arch_gps/block.py', 'path', 'is_file', 1, 231),
    ('src/g6/core/refusals.py', 'path', 'is_file', 0, 147),
    ('src/g6/core/skills.py', "found / 'SKILL.md'", 'is_file', 0, 63),
    ('src/g6/core/skills.py', 'd', 'is_dir', 0, 97),
    ('src/g6/core/skills.py', "directory / 'SKILL.md'", 'is_file', 0, 110),
    ('src/g6/core/snapshots.py', 'p', 'is_file', 0, 45),
    ('src/g6/core/snapshots.py', 'home', 'is_dir', 0, 80),
    ('src/g6/core/snapshots.py', 'target', 'exists', 0, 86),
    ('src/g6/core/snapshots.py', 'folder', 'is_dir', 0, 94),
    ('src/g6/core/snapshots.py', 'child', 'is_dir', 0, 128),
    ('src/g6/core/snapshots.py', 'target', 'exists', 1, 137),
    ('src/g6/core/snapshots.py', 'home', 'is_dir', 1, 139),
    ('src/g6/core/vault.py', 'path', 'exists', 0, 95),
    ('src/g6/datalog/sessions.py', 'path', 'exists', 0, 52),
    ('src/g6/distill/acceptance_gate.py', "state_path('distill', 'acceptance_gate_reports', f'{digest(data)}.json')", 'exists', 0, 859),
    ('src/g6/distill/acceptance_gate.py', 'path', 'exists', 0, 876),
    ('src/g6/distill/acceptance_gate.py', 'path', 'exists', 1, 922),
    ('src/g6/distill/acceptance_gate.py', 'archived', 'exists', 0, 1092),
    ('src/g6/distill/acceptance_gate.py', 'path', 'exists', 2, 1364),
    ('src/g6/distill/acceptance_gate.py', 'path', 'exists', 3, 1433),
    ('src/g6/distill/findings.py', 'report', 'is_file', 0, 71),
    ('src/g6/distill/held_out/oracle.py', 'workspace', 'is_dir', 0, 92),
    ('src/g6/distill/held_out/registration_gate.py', 'path', 'exists', 0, 105),
    ('src/g6/distill/inactive_identity.py', 'archived', 'exists', 0, 77),
    ('src/g6/distill/ledger.py', 'path', 'exists', 0, 104),
    ('src/g6/distill/ledger.py', 'path', 'exists', 1, 298),
    ('src/g6/distill/ledger.py', 'chain.path', 'exists', 0, 313),
    ('src/g6/distill/ledger.py', 'path', 'exists', 2, 331),
    ('src/g6/distill/ledger.py', 'path', 'exists', 3, 368),
    ('src/g6/distill/ledger.py', 'folder', 'exists', 0, 386),
    ('src/g6/distill/ledger.py', 'target', 'exists', 0, 427),
    ('src/g6/distill/ledger.py', 'path.parent', 'exists', 0, 495),
    ('src/g6/distill/ledger.py', 'obj', 'exists', 0, 744),
    ('src/g6/harness/codex_hooks.py', 'report', 'is_file', 0, 119),
    ('src/g6/harness/completion_defaults.py', 'marker', 'exists', 0, 257),
    ('src/g6/harness/completion_hook.py', 'known', 'exists', 0, 358),
    ('src/g6/harness/completion_hook.py', 'known', 'exists', 1, 377),
    ('src/g6/harness/completion_hook.py', 'run / TURN_ENDED', 'exists', 0, 385),
    ('src/g6/harness/completion_hook.py', "session / 'task.json'", 'is_file', 0, 429),
    ('src/g6/harness/completion_hook.py', "run / 'state.json'", 'is_file', 0, 481),
    ('src/g6/harness/completion_loop.py', 'where', 'is_dir', 0, 513),
    ('src/g6/harness/completion_loop.py', 'item', 'is_file', 0, 513),
    ('src/g6/harness/completion_loop.py', 'tree', 'is_file', 0, 621),
    ('src/g6/harness/completion_loop.py', 'where / critic_file(i)', 'is_file', 0, 1160),
    ('src/g6/harness/completion_loop.py', 'where / mine', 'is_file', 0, 1173),
    ('src/g6/harness/completion_loop.py', 'path', 'is_file', 0, 1255),
    ('src/g6/harness/completion_loop.py', 'path', 'is_file', 1, 1273),
    ('src/g6/harness/completion_loop.py', 'path', 'is_file', 2, 1731),
    ('src/g6/harness/completion_loop.py', 'path', 'is_file', 3, 1873),
    ('src/g6/harness/completion_loop.py', 'owing', 'is_dir', 0, 1928),
    ('src/g6/harness/confirmed_checks.py', "state_path('scenarios', one.question_sha256 + '.json')", 'exists', 0, 128),
    ('src/g6/harness/improvement.py', 'self.path', 'exists', 0, 113),
    ('src/g6/harness/improvement.py', 'self.head', 'exists', 0, 113),
    ('src/g6/harness/improvement.py', 'self.head', 'exists', 1, 119),
    ('src/g6/harness/improvement.py', 'self.path', 'exists', 1, 124),
    ('src/g6/harness/improvement.py', 'self.path', 'exists', 2, 128),
    ('src/g6/harness/improvement.py', "workspace / 'store.jsonl'", 'is_file', 0, 245),
    ('src/g6/harness/investigator.py', 'path', 'exists', 0, 392),
    ('src/g6/harness/investigator.py', 'path', 'is_dir', 0, 474),
    ('src/g6/harness/investigator.py', 'path', 'is_file', 0, 476),
    ('src/g6/harness/investigator.py', 'manifest', 'is_file', 0, 1254),
    ('src/g6/harness/investigator.py', 'workspace / side / probe.path', 'exists', 0, 1285),
    ('src/g6/harness/investigator.py', 'path', 'is_file', 1, 1289),
    ('src/g6/harness/library_review_gate.py', 'lock', 'exists', 0, 62),
    ('src/g6/harness/outcome_history.py', 'self.root / rel', 'is_file', 0, 240),
    ('src/g6/harness/outcome_history.py', 'path', 'exists', 0, 350),
    ('src/g6/harness/outcome_history.py', 'marker', 'exists', 0, 365),
    ('src/g6/harness/outcome_history.py', 'path', 'is_file', 0, 365),
    ('src/g6/harness/outcome_history.py', 'path', 'is_file', 1, 492),
    ('src/g6/harness/outcome_history.py', 'change.repo / rel', 'is_file', 0, 548),
    ('src/g6/harness/patch_review.py', 'root / rel', 'is_dir', 0, 491),
    ('src/g6/harness/patch_review.py', 'path', 'is_file', 0, 555),
    ('src/g6/harness/patch_review.py', 'path', 'is_file', 1, 1238),
    ('src/g6/harness/patch_review.py', 'path', 'exists', 0, 1252),
    ('src/g6/harness/patch_review.py', "root / i.partition('::')[0]", 'exists', 0, 1450),
    ('src/g6/harness/patch_review.py', 'path', 'is_file', 2, 2033),
    ('src/g6/harness/premortem_store.py', 'path', 'exists', 0, 44),
    ('src/g6/harness/probe_custody.py', 'checked', 'exists', 0, 78),
    ('src/g6/harness/probe_custody.py', "path.with_suffix('.sha256')", 'exists', 0, 155),
    ('src/g6/harness/protected_inventory.py', 'current', 'exists', 0, 64),
    ('src/g6/harness/protected_inventory.py', 'path', 'exists', 0, 78),
    ('src/g6/harness/protected_inventory.py', 'path', 'is_dir', 0, 78),
    ('src/g6/harness/protected_inventory.py', 'base / destination.relative', 'exists', 0, 279),
    ('src/g6/harness/protected_inventory.py', 'inventory.root / p', 'is_dir', 0, 459),
    ('src/g6/harness/protected_inventory.py', 'root / name', 'is_dir', 0, 517),
    ('src/g6/harness/question_store.py', 'self.path', 'exists', 0, 345),
    ('src/g6/harness/question_store.py', 'self.head', 'exists', 0, 345),
    ('src/g6/harness/question_store.py', 'self.head', 'exists', 1, 359),
    ('src/g6/harness/question_store.py', 'self.path', 'exists', 1, 384),
    ('src/g6/harness/signal_admission.py', 'target', 'exists', 0, 146),
    ('src/g6/harness/verification_search.py', 'path', 'exists', 0, 401),
    ('src/g6/harness/verification_search.py', 'path', 'exists', 1, 403),
    ('src/g6/harness/verification_search.py', 'path', 'is_dir', 0, 403),
    ('src/g6/harness/verification_search.py', 'path', 'is_file', 0, 491),
    ('src/g6/harness/verification_templates.py', 'path', 'is_file', 0, 579),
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
    ('src/g6/harness/workflow/lifecycle.py', 'record.run_chain(t, ident).path', 'exists', 0, 765),
    ('src/g6/harness/workflow/lifecycle.py', 'record.root', 'is_dir', 1, 846),
    ('src/g6/harness/workflow/lifecycle.py', "folder / 'runs'", 'is_dir', 0, 879),
    ('src/g6/harness/workflow/lifecycle.py', 'paths[0]', 'exists', 0, 892),
    ('src/g6/harness/workflow/lifecycle.py', 'path', 'exists', 2, 943),
    ('src/g6/harness/workflow/lifecycle.py', 'path', 'exists', 3, 1162),
    ('src/g6/harness/workflow/lifecycle.py', 'record.root', 'is_dir', 2, 1163),
    ('src/g6/integrations/database/backends.py', 'self.path', 'exists', 0, 158),
    ('src/g6/integrations/database/backends.py', 'parent', 'exists', 0, 161),
    ('src/g6/integrations/database/config.py', 'file', 'is_file', 0, 190),
    ('src/g6/integrations/database/duckdb_backend.py', 'self.path', 'exists', 0, 70),
    ('src/g6/integrations/database/duckdb_backend.py', 'self.path.parent', 'exists', 0, 71),
    ('src/g6/integrations/hat_orchestrator/state.py', 'path', 'exists', 0, 77),
    ('src/g6/integrations/hat_orchestrator/state.py', 'path', 'exists', 1, 100),
    ('src/g6/integrations/hat_orchestrator/state.py', 'path', 'exists', 2, 118),
    ('src/g6/integrity/__init__.py', 'target', 'is_file', 0, 112),
    ('src/g6/knowledge/ctx_colbert/persistent.py', 'self.path', 'exists', 0, 92),
    ('src/g6/knowledge/ctx_colbert/persistent.py', 'self.path', 'exists', 1, 236),
    ('src/g6/knowledge/ctx_colbert/rungs.py', 'repo', 'is_dir', 0, 95),
    ('src/g6/knowledge/ctx_colbert/rungs.py', 'ref', 'is_file', 0, 102),
    ('src/g6/knowledge/ctx_colbert/rungs.py', 'snapshots', 'is_dir', 0, 106),
    ('src/g6/knowledge/ctx_colbert/rungs.py', 'p', 'is_dir', 0, 106),
    ('src/g6/knowledge/ctx_colbert/rungs.py', 'snapshot', 'is_dir', 0, 108),
    ('src/g6/knowledge/ctx_colbert/rungs.py', 'f', 'is_file', 0, 110),
    ('src/g6/knowledge/ctx_contexthub/hub.py', 'folder', 'is_dir', 0, 179),
    ('src/g6/knowledge/ctx_contexthub/hub.py', 'path', 'is_file', 0, 316),
    ('src/g6/knowledge/ctx_contexthub/hub.py', 'path', 'is_file', 1, 466),
    ('src/g6/knowledge/ctx_contexthub/hub.py', 'path', 'is_file', 2, 513),
    ('src/g6/knowledge/ctx_contexthub/hub.py', 'folder', 'is_dir', 1, 528),
    ('src/g6/knowledge/knowledge_indexer/index.py', 'self.path', 'exists', 0, 186),
    ('src/g6/knowledge/knowledge_indexer/index.py', 'self.path', 'exists', 1, 246),
    ('src/g6/knowledge/knowledge_indexer/index.py', 'self.path', 'exists', 2, 293),
    ('src/g6/knowledge/knowledge_indexer/index.py', 'self.path', 'exists', 3, 339),
    ('src/g6/knowledge/knowledge_indexer/index.py', 'self.path', 'exists', 4, 368),
    ('src/g6/lean/runner.py', 'Path(named)', 'is_file', 0, 56),
    ('src/g6/lean/runner.py', "elan / 'toolchains'", 'is_dir', 0, 71),
    ('src/g6/learning/bundle.py', 'bp', 'is_dir', 0, 141),
    ('src/g6/learning/bundle.py', "bp / 'manifest.json'", 'is_file', 0, 143),
    ('src/g6/learning/dataset_builder.py', 'p', 'is_file', 0, 32),
    ('src/g6/learning/strategy.py', 'self.root', 'is_dir', 0, 189),
    ('src/g6/mcp/corpus_build.py', 'PATH', 'exists', 0, 719),
    ('src/g6/mcp/distill_backend.py', 'self._stop_path(key)', 'exists', 0, 129),
    ('src/g6/mcp/distill_backend.py', 'self._stop_path(folder)', 'exists', 0, 416),
    ('src/g6/mcp/distill_backend.py', 'self._stop_path(folder)', 'exists', 1, 437),
    ('src/g6/mcp/improve.py', 'root / SETTINGS_FILE', 'is_file', 0, 197),
    ('src/g6/mcp/improve.py', 'root / CYCLE_LOG', 'is_file', 0, 197),
    ('src/g6/mcp/improve.py', 'root / RUNNER_LOCK', 'is_dir', 0, 197),
    ('src/g6/mcp/improve.py', 'root / CYCLE_LOG', 'is_file', 1, 217),
    ('src/g6/mcp/improve.py', 'Path(python)', 'is_file', 0, 239),
    ('src/g6/mcp/improve.py', 'root / SETTINGS_FILE', 'is_file', 1, 253),
    ('src/g6/mcp/improve.py', 'path', 'is_dir', 0, 480),
    ('src/g6/mcp/improve.py', 'root / SETTINGS_FILE', 'is_file', 2, 733),
    ('src/g6/mcp/improve.py', 'Path(str(path))', 'is_file', 0, 740),
    ('src/g6/mcp/improve.py', 'page', 'is_file', 0, 1245),
    ('src/g6/mcp/registrations.py', 'plugins', 'is_dir', 0, 492),
    ('src/g6/mcp/review_loop.py', 'known', 'is_file', 0, 47),
    ('src/g6/mcp/workflow.py', 'Path(repo)', 'is_dir', 0, 381),
    ('src/g6/mcp/workflow.py', 'root / SETTINGS_FILE', 'is_file', 0, 416),
    ('src/g6/mcp/workflow.py', 'root / CYCLE_LOG', 'is_file', 0, 416),
    ('src/g6/mcp/workflow.py', 'path', 'is_file', 0, 418),
    ('src/g6/mcp/workflow.py', 'path', 'is_file', 1, 420),
    ('src/g6/mcp/workflow.py', 'log', 'is_file', 0, 425),
    ('src/g6/media/_av.py', 'wav', 'is_file', 0, 158),
    ('src/g6/media/_inspect.py', 'path', 'is_file', 0, 80),
    ('src/g6/media/_types.py', 'path', 'exists', 0, 373),
    ('src/g6/media/_types.py', 'path', 'is_file', 0, 375),
    ('src/g6/media/_types.py', 'path', 'exists', 1, 400),
    ('src/g6/media/_types.py', 'path', 'is_file', 1, 401),
    ('src/g6/media/_types.py', 'path', 'exists', 2, 432),
    ('src/g6/media/_types.py', 'path', 'is_file', 2, 434),
    ('src/g6/media/_types.py', 'path', 'is_file', 3, 447),
    ('src/g6/media/_wav.py', 'path', 'is_file', 0, 217),
    ('src/g6/media/adapt_blender/runner.py', 'folder', 'is_dir', 0, 65),
    ('src/g6/media/adapt_blender/runner.py', 'folder', 'is_dir', 1, 78),
    ('src/g6/media/adapt_blender/runner.py', 'nxt', 'is_file', 0, 87),
    ('src/g6/media/adapt_blender/runner.py', 'blend', 'is_file', 0, 113),
    ('src/g6/media/adapt_blender/runner.py', 'result_file', 'is_file', 0, 129),
    ('src/g6/media/adapt_blender/runner.py', 'made', 'is_file', 0, 139),
    ('src/g6/media/adapt_diagrams/dot.py', 'made', 'is_file', 0, 285),
    ('src/g6/media/adapt_visualisation/block.py', 'path', 'is_file', 0, 179),
    ('src/g6/media/adapt_voice/engines.py', 'out', 'is_file', 0, 74),
    ('src/g6/metaharness/api.py', 'home', 'is_dir', 0, 831),
    ('src/g6/metaharness/artifacts.py', 'path', 'exists', 0, 35),
    ('src/g6/metaharness/artifacts.py', 'path', 'is_file', 0, 42),
    ('src/g6/metaharness/artifacts.py', 'folder', 'exists', 0, 53),
    ('src/g6/metaharness/artifacts.py', 'path', 'is_file', 1, 61),
    ('src/g6/metaharness/artifacts.py', "path.parent / 'admission.json'", 'is_file', 0, 61),
    ('src/g6/metaharness/artifacts.py', 'target', 'exists', 0, 79),
    ('src/g6/metaharness/artifacts.py', 'folder', 'is_dir', 0, 85),
    ('src/g6/metaharness/coding.py', 'path', 'is_dir', 0, 35),
    ('src/g6/metaharness/declarative.py', 'folder', 'exists', 0, 96),
    ('src/g6/metaharness/declarative.py', 'root', 'is_dir', 0, 110),
    ('src/g6/metaharness/domain.py', 'Path(found)', 'is_file', 0, 429),
    ('src/g6/metaharness/executor.py', 'p', 'is_file', 0, 165),
    ('src/g6/metaharness/lora.py', 'Path(self.base_model)', 'is_dir', 0, 50),
    ('src/g6/metaharness/runner.py', 'Path(str(path))', 'is_file', 0, 178),
    ('src/g6/metaharness/runner.py', 'root', 'is_dir', 0, 557),
    ('src/g6/metaharness/runner.py', 'path', 'is_file', 0, 672),
    ('src/g6/metaharness/runner.py', 'path', 'is_file', 1, 735),
    ('src/g6/metaharness/schema.py', "root / 'main.py'", 'is_file', 0, 335),
    ('src/g6/metaharness/schema.py', 'p', 'is_file', 0, 406),
    ('src/g6/metaharness/surface.py', 'Path(path)', 'is_file', 0, 135),
    ('src/g6/ml/adapt_pytorch/kept.py', 'meta_path', 'is_file', 0, 66),
    ('src/g6/ml/adapt_pytorch/kept.py', 'weights_path', 'is_file', 0, 66),
    ('src/g6/ml/adapt_pytorch/kept.py', 'p', 'exists', 0, 76),
    ('src/g6/ml/adapt_pytorch/kept.py', 'folder', 'is_dir', 0, 98),
    ('src/g6/model_checking/tlc.py', 'jar', 'is_file', 0, 192),
    ('src/g6/model_checking/tlc.py', 'Path(named)', 'is_file', 0, 207),
    ('src/g6/prolog/runner.py', 'Path(named)', 'is_file', 0, 71),
    ('src/g6/safety_engine/weakening.py', 'base', 'is_dir', 0, 202),
    ('src/g6/self_maintenance/controller.py', 'path', 'is_dir', 0, 104),
    ('src/g6/self_maintenance/controller.py', "path / '.git'", 'exists', 0, 104),
    ('src/g6/self_maintenance/envelope.py', 'root', 'is_dir', 0, 893),
    ('src/g6/self_maintenance/envelope.py', 'root', 'is_dir', 1, 1185),
    ('src/g6/self_maintenance/envelope.py', 'root', 'is_dir', 2, 1196),
    ('src/g6/self_training/persistence.py', 'self._scorecard_path', 'exists', 0, 96),
    ('src/g6/self_training/persistence.py', 'self._audit_log', 'exists', 0, 189),
    ('src/g6/self_training/persistence.py', 'self._audit_log', 'exists', 1, 206),
    ('src/g6/self_training/rubrics.py', 'directory', 'is_dir', 0, 154),
    ('src/g6/skills/install.py', 'anchor', 'exists', 0, 102),
    ('src/g6/skills/install.py', 'current', 'exists', 0, 107),
    ('src/g6/skills/install.py', 'source', 'is_dir', 0, 114),
    ('src/g6/skills/install.py', 'path', 'is_dir', 0, 122),
    ('src/g6/skills/install.py', 'record', 'is_file', 0, 139),
    ('src/g6/skills/install.py', 'path', 'is_dir', 1, 158),
    ('src/g6/skills/install.py', 'folder', 'is_dir', 0, 177),
    ('src/g6/skills/install.py', 'path', 'is_file', 0, 191),
    ('src/g6/skills/install.py', 'target', 'is_dir', 0, 262),
    ('src/g6/skills/install.py', 'path', 'is_dir', 2, 310),
    ('src/g6/skills/install.py', 'path', 'exists', 0, 337),
    ('src/g6/skills/install.py', 'path', 'is_dir', 3, 342),
    ('src/g6/skills/install.py', "staging / 'new'", 'exists', 0, 352),
    ('src/g6/skills/install.py', "staging / 'old'", 'exists', 0, 355),
    ('src/g6/skills/install.py', 'staging', 'exists', 0, 377),
    ('src/g6/skills/install.py', 'staging', 'exists', 1, 379),
    ('src/g6/skills/install.py', 'staging', 'exists', 2, 381),
    ('src/g6/skills/install.py', 'pending', 'exists', 0, 431),
    ('src/g6/skills/install.py', 'target', 'exists', 0, 462),
    ('src/g6/skills/install.py', 'incoming', 'exists', 0, 463),
    ('src/g6/skills/install.py', 'backup', 'exists', 0, 471),
    ('src/g6/skills/install.py', 'target', 'exists', 1, 477),
    ('src/g6/skills/install.py', 'backup', 'exists', 1, 491),
    ('src/g6/skills/install.py', 'backup', 'exists', 2, 493),
    ('src/g6/skills/install.py', 'target', 'exists', 2, 494),
    ('src/g6/skills/install.py', 'incoming', 'exists', 1, 495),
    ('src/g6/skills/install.py', 'root', 'exists', 0, 547),
    ('src/g6/skills/install.py', 'pending', 'exists', 1, 566),
    ('src/g6/skills/install.py', 'target', 'exists', 3, 613),
    ('src/g6/skills/install.py', 'pending', 'exists', 2, 613),
    ('src/g6/skills/install.py', 'target', 'exists', 4, 621),
    ('src/g6/skills/install.py', 'pending', 'exists', 3, 624),
    ('src/g6/skills/install.py', 'p', 'is_dir', 0, 662),
    ('src/g6/skills/install.py', 'target', 'exists', 5, 677),
    ('src/g6/solver/history.py', 'path', 'exists', 0, 116),
    ('src/g6/sources/australian_legal_corpus/block.py', 'here', 'exists', 0, 158),
    ('src/g6/sources/australian_legal_corpus/block.py', 'p', 'exists', 0, 570),
    ('src/g6/sources/australian_legal_corpus/block.py', 'own', 'exists', 0, 575),
    ('src/g6/sources/australian_legal_corpus/block.py', 'folder', 'exists', 0, 577),
    ('src/g6/sources/australian_legal_corpus/block.py', 'folder / store.MANIFEST', 'exists', 0, 578),
    ('src/g6/sources/australian_legal_corpus/block.py', 'p', 'exists', 1, 590),
    ('src/g6/sources/australian_legal_corpus/store.py', 'path', 'is_file', 0, 77),
    ('src/g6/sources/australian_legal_corpus/store.py', 'self.path', 'is_file', 0, 215),
    ('src/g6/sources/ctx_git/config.py', 'file', 'exists', 0, 156),
    ('src/g6/sources/ctx_git/config.py', 'real', 'exists', 0, 459),
    ('src/g6/sources/ctx_git/config.py', 'real', 'is_dir', 0, 459),
    ('src/g6/sources/ctx_git/config.py', 'real.parent', 'is_dir', 0, 461),
    ('src/g6/sources/ctx_git/runner.py', 'path', 'is_file', 0, 307),
    ('src/g6/workforce/_collection_effects.py', 'path', 'is_dir', 0, 2490),
    ('src/g6/workforce/bench.py', 'repo', 'is_dir', 0, 436),
    ('src/g6/workforce/bench.py', 'p', 'is_file', 0, 446),
    ('src/g6/workforce/bench.py', 'path', 'is_file', 0, 457),
    ('src/g6/workforce/bench.py', 'p', 'is_file', 1, 472),
    ('src/g6/workforce/bench.py', 'path', 'is_file', 1, 483),
    ('src/g6/workforce/coding.py', 'path', 'is_file', 0, 316),
    ('src/g6/workforce/coding.py', 'p', 'is_file', 0, 592),
    ('src/g6/workforce/coding.py', 'path', 'is_dir', 0, 729),
    ('src/g6/workforce/coding.py', 'path', 'is_file', 1, 758),
    ('src/g6/workforce/coding.py', 'path', 'exists', 0, 957),
    ('src/g6/workforce/coding.py', 'snapshot / path', 'is_file', 0, 1387),
    ('src/g6/workforce/patch_checks.py', 'output', 'is_file', 0, 215),
    ('src/g6/workforce/receipt_store.py', 'directory', 'is_dir', 0, 111),
    ('src/g6/workforce/receipt_store.py', 'path', 'is_file', 0, 199),
    ('src/g6/workforce/repo_tests.py', 'repo / on_disk', 'exists', 0, 997),
    ('src/g6/workforce/repo_tests.py', "repo / _on_disk(rel)[0] / '.git'", 'exists', 0, 1018),
    ('src/g6/workforce/repo_tests.py', 'folder', 'is_dir', 0, 1030),
    ('src/g6/workforce/repo_tests.py', 'given', 'is_dir', 0, 1136),
    ('src/g6/workforce/repo_tests.py', 'path', 'is_dir', 0, 1219),
    ('src/g6/workforce/repo_tests.py', 'disk[rel]', 'is_file', 0, 1316),
    ('src/g6/workforce/repo_tests.py', 'disk[rel]', 'is_file', 1, 1319),
    ('src/g6/workforce/repo_tests.py', 'repo / _on_disk(rel)[0]', 'exists', 0, 1362),
    ('src/g6/workforce/repo_tests.py', 'path', 'is_file', 0, 1368),
    ('src/g6/workforce/repo_tests.py', 'disk[rel]', 'is_file', 2, 1411),
    ('src/g6/workforce/repo_tests.py', 'path', 'is_file', 1, 1475),
    ('src/g6/workforce/repo_tests.py', "'/proc/self/fd'", 'is_dir', 0, 1844),
    ('src/g6/workforce/repo_tests.py', 'path', 'is_file', 2, 2117),
    ('src/g6/workforce/repo_tests.py', 'path', 'exists', 0, 2118),
    ('src/g6/workforce/repo_tests.py', 'path', 'is_dir', 1, 2516),
    ('src/g6/workforce/repo_tests.py', "path / '.git'", 'exists', 0, 2517),
    ('src/g6/workforce/repo_tests.py', 'path', 'is_file', 3, 2520),
    ('src/g6/workforce/repo_tests.py', 'path', 'exists', 1, 2521),
    ('src/g6/workforce/repo_tests.py', 'top', 'is_dir', 0, 2614),
    ('src/g6/workforce/repo_tests.py', 'path', 'is_file', 4, 2707),
    ('src/g6/workforce/repo_tests.py', 'cfg', 'is_file', 0, 2774),
    ('src/g6/workforce/repo_tests.py', 'exe', 'is_file', 0, 2792),
    ('src/g6/workforce/repo_tests.py', "root / f'{top}.py'", 'is_file', 0, 2874),
    ('src/g6/workforce/repo_tests.py', "folder / '__init__.py'", 'is_file', 0, 2874),
    ('src/g6/workforce/repo_tests.py', 'folder', 'is_dir', 1, 2875),
    ('src/g6/workforce/repo_tests.py', 'path', 'is_file', 5, 3065),
    ('src/g6/workforce/repo_tests.py', 'path', 'is_dir', 2, 3083),
    ('src/g6/workforce/repo_tests.py', "directory / 'conftest.py'", 'exists', 0, 3467),
    ('src/g6/workforce/repo_tests.py', 'path', 'is_file', 6, 3476),
    ('src/g6/workforce/repo_tests.py', 'Path(executable)', 'is_file', 0, 3541),
    ('src/g6/workforce/repo_tests.py', "repo / one.partition('::')[0]", 'exists', 0, 3721),
    ('src/g6/workforce/repo_tests.py', "repo / 'src'", 'is_dir', 0, 3726),
    ('src/g6/workforce/repo_tests.py', 'path', 'is_file', 7, 3749),
    ('src/g6/workforce/repo_tests.py', "repo.joinpath(*disk[:end]) / 'pyvenv.cfg'", 'is_file', 0, 3971),
    ('src/g6/workforce/repo_tests.py', 'change.repo / _on_disk(rel)[0]', 'exists', 0, 4040),
    ('src/g6/workforce/repo_tests.py', 'full', 'exists', 0, 4047),
    ('src/g6/workforce/repo_tests.py', "looked(rel) / 'entry_points.txt'", 'is_file', 0, 4128),
    ('src/g6/workforce/repo_tests.py', "Path(top) / name / 'pyvenv.cfg'", 'is_file', 0, 4152),
    ('src/g6/workforce/repo_tests.py', '_joined(copy, resolved)', 'is_dir', 0, 4289),
    ('src/g6/workforce/repo_tests.py', 'source', 'is_file', 0, 4310),
    ('src/g6/workforce/repo_tests.py', 'source', 'is_dir', 0, 4313),
    ('src/g6/workforce/repo_tests.py', 'here / name', 'is_file', 0, 4319),
    ('src/g6/workforce/repo_tests.py', 'repo / rel', 'is_file', 0, 4430),
    ('src/g6/workforce/repo_tests.py', 'root', 'is_dir', 0, 4465),
    ('src/g6/workforce/repo_tests.py', 'root', 'is_dir', 1, 4467),
    ('src/g6/workforce/repo_tests.py', 'source', 'is_file', 1, 4564),
    ('src/g6/workforce/repo_tests.py', 'repo / _in(rel)', 'is_dir', 0, 4573),
    ('src/g6/workforce/repo_tests.py', 'here / name', 'is_file', 1, 4584),
    ('src/g6/workforce/repo_tests.py', 'Path(folder) / name', 'is_dir', 0, 4622),
    ('src/g6/workforce/repo_tests.py', 'target', 'is_file', 0, 4685),
    ('src/g6/workforce/repo_tests.py', 'target', 'is_file', 1, 4710),
    ('src/g6/workforce/service.py', "Path(db_dir) / 'venture.db'", 'exists', 0, 148),
    ('src/g6/workforce/store.py', 'path', 'is_file', 0, 104),
    ('src/g6/workforce/trace.py', 'marker', 'is_file', 0, 680),
    ('src/g6/workforce/trace.py', 'marker', 'is_dir', 0, 685),
    ('src/g6/workforce/trace.py', "gitdir / 'commondir'", 'is_file', 0, 694),
    ('src/g6/workforce/trace.py', 'loose', 'is_file', 0, 706),
    ('src/g6/workforce/trace.py', 'packed', 'is_file', 0, 710),
    ('src/g6/workforce/truth.py', "repo / nodeid.split('::')[0]", 'exists', 0, 344),
    ('src/g6/workforce/truth.py', 'Path(repo) / SUITE_DIR', 'is_dir', 0, 417),
    ('src/g6/workforce/verify.py', "Path(workdir) / '.git'", 'exists', 0, 75),
    ('src/g6/workforce/verify.py', "workdir / '.git'", 'exists', 0, 89),
    ('src/g6/workforce/verify.py', 'path', 'is_file', 0, 189),
    ('src/g6/workforce/verify.py', 'b', 'exists', 0, 368),
    ('src/g6/workforce/verify.py', 'a', 'exists', 0, 368),
    ('src/g6/workforce/verify.py', 'original', 'is_dir', 0, 383),
    ('src/g6/workforce/verify.py', 'workdir', 'is_dir', 0, 383),
    ('src/g6/workforce/verify.py', 'a', 'exists', 1, 446),
    ('src/g6/workforce/verify.py', 'b', 'exists', 1, 446),
    ('src/g6/workforce/verify.py', 'a', 'exists', 2, 446),
    ('src/g6/workforce/verify.py', 'path', 'is_file', 1, 504),
    ('src/g6/workforce/verify.py', 'path', 'exists', 0, 553),
    ('src/g6/workforce/wakes.py', 'found', 'is_file', 0, 119),
    ('src/g6/workspace/_coordination.py', 'path', 'exists', 0, 71),
    ('src/g6/workspace/_coordination.py', 'path', 'is_file', 0, 71),
    ('src/g6/workspace/_coordination.py', 'path', 'exists', 1, 227),
    ('src/g6/workspace/_coordination.py', 'folder', 'is_dir', 0, 317),
    ('src/g6/workspace/_coordination.py', 'path', 'is_file', 1, 343),
    ('src/g6/workspace/_files.py', 'bookkeeping_path(self.bookkeeping, MARKER)', 'is_file', 0, 241),
    ('src/g6/workspace/_files.py', 'real', 'exists', 0, 278),
    ('src/g6/workspace/_files.py', 'self.root', 'is_dir', 0, 294),
    ('src/g6/workspace/_files.py', 'folder', 'is_dir', 0, 330),
    ('src/g6/workspace/_files.py', 'entry', 'is_file', 0, 334),
    ('src/g6/workspace/_files.py', 'self.root', 'is_dir', 1, 340),
    ('src/g6/workspace/_files.py', "self.root / '.git'", 'exists', 0, 342),
    ('src/g6/workspace/_files.py', 'marker', 'exists', 0, 375),
    ('src/g6/workspace/_files.py', 'self.root', 'is_dir', 2, 504),
    ('src/g6/workspace/_files.py', 'path', 'exists', 0, 541),
    ('src/g6/workspace/_files.py', 'self.root', 'is_dir', 3, 579),
    ('src/g6/workspace/_files.py', 'staging', 'exists', 0, 614),
    ('src/g6/workspace/_files.py', 'self.root', 'exists', 0, 622),
    ('src/g6/workspace/align_prompt_library/library.py', 'self.path', 'exists', 0, 246),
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
