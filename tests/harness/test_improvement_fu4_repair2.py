# SPDX-License-Identifier: Apache-2.0
"""Repair 2: every positioned append is discoverable; absence and deletion stay truthful."""
import errno
import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness.workflow import _store, lifecycle, session_store as ss, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord
from tests.workflow.kit import OTHER_PROJECT, OTHER_TASK, PROJECT, TASK, started

SESSION = "d" * 64
OCCURRENCE = "f" * 64


class Cut(BaseException):
    """Stop after the ledger append without running ordinary failure handling."""


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def hook(record, run, task=TASK):
    return tw.append_typed(record, task, run, "hook_observed", session_id=SESSION, phase="unknown",
                           data=dict(event="prompt", input_schema="valid"))


def decision(record, run, kind):
    data = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result=kind, generation=0)
    if kind == "approved":
        data["approval_sha256"] = "a" * 64
    return tw.append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown",
                           occurrence_id=OCCURRENCE, data=data)


@pytest.mark.parametrize("fault", ["cut", "held"])
@pytest.mark.parametrize("kind", ["approved", "declined", "missing", "invalid"])
def test_every_approval_recovers_its_unpublished_position(record, monkeypatch, kind, fault):
    if fault == "held" and os.name != "nt":
        pytest.skip("reader handles block replacement on Windows")
    first = started(record)
    assert hook(record, first).seq == 0
    own_run = started(record, "approval")
    path = ss.session_path(record, SESSION)
    old = path.read_bytes()
    chain = record.run_chain(TASK, own_run).path
    real_replace = os.replace

    def replace(source, destination):
        if Path(destination) == path and b"candidate_approval" in chain.read_bytes():
            raise Cut("after append, before publish")
        return real_replace(source, destination)

    if fault == "cut":
        with monkeypatch.context() as patch:
            patch.setattr(os, "replace", replace)
            with pytest.raises(Cut):
                decision(record, own_run, kind)
    else:
        with path.open("rb"):
            result = decision(record, own_run, kind)
        assert result.missing == ("record_unreadable",)
    assert path.read_bytes() == old
    approvals = [e for e in record.events() if e.kind == "candidate_approval"]
    assert len(approvals) == 1 and approvals[0].data["seq"] == 1
    following = hook(record, first)
    assert following.status == "written" and following.seq == 2, following
    again = hook(record, own_run)
    assert again.status == "written" and again.seq == 3, again
    retry = decision(record, own_run, kind)
    assert retry.status == "duplicate" and retry.seq == 1, retry
    events = [e for e in record.events() if e.data.get("session_id") == SESSION]
    assert sorted(e.data["seq"] for e in events) == [0, 1, 2, 3]
    assert sum(e.kind == "candidate_approval" for e in events) == 1
    assert ss.load_session(record, SESSION, TASK)["next_seq"] == 4
    usage = ss.load_accounting(record, SESSION)
    assert usage["event_count"] == 4
    assert sorted(usage["runs"]) == sorted([[TASK, int(first, 16)], [TASK, int(own_run, 16)]])


class ChainOs:
    """Path-specific lstat/stat seam: no symlink privilege or global os patch is needed."""

    def __init__(self, path, form):
        self.path, self.form = path, form
        self.seen = []

    def __getattr__(self, name):
        return getattr(os, name)

    def lstat(self, path):
        if path != self.path:
            return os.lstat(path)
        self.seen.append("lstat")
        if self.form in ("enoent", "enotdir"):
            raise OSError(errno.ENOENT if self.form == "enoent" else errno.ENOTDIR, "absent name")
        mode = {"dangling": stat.S_IFLNK, "directory": stat.S_IFDIR, "fifo": stat.S_IFIFO}.get(
            self.form, stat.S_IFREG)
        return SimpleNamespace(st_mode=mode | 0o600)

    def stat(self, path):
        if path != self.path:
            return os.stat(path)
        self.seen.append("stat")
        if self.form in ("dangling", "stat_missing"):
            raise FileNotFoundError(errno.ENOENT, "target absent after positive lstat")
        if self.form in ("enoent", "enotdir"):
            raise OSError(errno.ENOENT if self.form == "enoent" else errno.ENOTDIR, "absent target")
        mode = {"directory": stat.S_IFDIR, "fifo": stat.S_IFIFO}.get(self.form, stat.S_IFREG)
        return SimpleNamespace(st_mode=mode | 0o600)


@pytest.mark.parametrize("form", ["dangling", "directory", "fifo", "stat_missing", "enoent", "enotdir"])
def test_only_lstat_of_the_chain_can_prove_absence(monkeypatch, form):
    path = Path("synthetic-chain.jsonl")
    seam = ChainOs(path, form)
    monkeypatch.setattr(tw, "os", seam)
    if form in ("enoent", "enotdir"):
        assert tw._ordinary_stat(path) is None
    else:
        with pytest.raises(_store.RecordUnreadable) as error:
            tw._ordinary_stat(path)
        assert error.value.code == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    assert seam.seen[0] == "lstat"


@pytest.mark.parametrize("form", ["dangling", "directory", "fifo", "stat_missing", "enoent", "enotdir"])
def test_post_reservation_chain_absence_or_unknown_keeps_truthful_position(record, monkeypatch, form):
    run = started(record)
    assert hook(record, run).seq == 0
    path = ss.session_path(record, SESSION)
    seam = ChainOs(record.run_chain(TASK, run).path, form)
    reserve = tw.reserve_sequence

    def reserved(*args, **kwargs):
        seq = reserve(*args, **kwargs)
        monkeypatch.setattr(tw, "os", seam)
        return seq

    monkeypatch.setattr(tw, "reserve_sequence", reserved)
    result = hook(record, run)
    missing = form in ("enoent", "enotdir")
    assert result.status == "missing"
    assert result.missing == (("envelope_invalid",) if missing else ("record_unreadable",))
    assert ss.load_session(record, SESSION, TASK)["next_seq"] == (1 if missing else 2)
    assert ss.load_accounting(record, SESSION)["event_count"] == (1 if missing else 2)
    assert json.loads(path.read_bytes())["index"]["next_seq"] == (1 if missing else 2)
    assert [e.data["seq"] for e in record.events() if e.kind == "hook_observed"] == [0]


def test_task_deletion_with_damaged_state_is_incomplete_until_repaired(record):
    run = started(record)
    assert hook(record, run).seq == 0
    path = ss.session_path(record, SESSION)
    good = path.read_bytes()
    path.write_bytes(b'{"schema":')
    result = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert result["status"] == "incomplete", result
    assert path.exists(), "the damaged owned file must remain visible as unfinished work"
    assert lifecycle.receipts(PROJECT)[0]["reason"] == "deletion_unfinished"
    path.write_bytes(good)
    finished = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert finished["status"] == "deleted", finished
    assert not path.exists() and not record.run_chain(TASK, run).path.exists()
    assert lifecycle.receipts(PROJECT)[0]["reason"] == "deletion_requested"


def test_damaged_state_cannot_exclude_a_task_binding_without_an_event(record):
    run = started(record)
    started(record, "other", task=OTHER_TASK)
    assert hook(record, run).seq == 0
    ss.bind_current_task(record, SESSION, OTHER_TASK)
    path = ss.session_path(record, SESSION)
    good = path.read_bytes()
    path.write_bytes(b"damaged state")
    result = lifecycle.delete(PROJECT, scope="task", ident=OTHER_TASK, by="P")
    assert result["status"] == "incomplete", result
    assert lifecycle.receipts(PROJECT)[0]["reason"] == "deletion_unfinished"
    path.write_bytes(good)
    assert lifecycle.delete(PROJECT, scope="task", ident=OTHER_TASK, by="P")["status"] == "deleted"
    assert ss.load_session(record, SESSION, TASK)["current_task"] == TASK


@pytest.mark.parametrize("change", ["bind", "append", "close"])
def test_withdrawal_preserves_a_later_writer_and_subtracts_only_its_charge(record, monkeypatch, change):
    first = started(record)
    other = started(record, "other", task=OTHER_TASK)
    assert hook(record, first).seq == 0
    own_run = started(record, "withdraw")
    chain = record.run_chain(TASK, own_run).path
    reserve = tw.reserve_sequence
    later = {}

    def reserved(*args, **kwargs):
        seq = reserve(*args, **kwargs)
        charged = ss.load_accounting(record, SESSION)
        chain.unlink()
        # Model another lock owner between reservation and withdrawal; use the same real stores.
        with monkeypatch.context() as patch:
            patch.setattr(tw, "reserve_sequence", reserve)
            if change == "bind":
                ss.bind_current_task(record, SESSION, OTHER_TASK)
            elif change == "append":
                result = hook(record, other, OTHER_TASK)
                assert result.status == "written" and result.seq == 2
            else:
                ss.close_session(record, SESSION, TASK)
        later.update(state=ss.load_session(record, SESSION, TASK), usage=ss.load_accounting(record, SESSION),
                     charged=charged)
        return seq

    original = ss.load_accounting(record, SESSION)
    monkeypatch.setattr(tw, "reserve_sequence", reserved)
    result = hook(record, own_run)
    assert result.missing == ("envelope_invalid",), result
    state, usage = ss.load_session(record, SESSION, TASK), ss.load_accounting(record, SESSION)
    assert state["current_task"] == later["state"]["current_task"]
    assert state["closed"] == later["state"]["closed"]
    assert state["next_seq"] == (3 if change == "append" else 1)
    assert usage["event_count"] == later["usage"]["event_count"] - 1
    own_charge = later["charged"]["new_bytes"] - original["new_bytes"]
    assert usage["new_bytes"] == later["usage"]["new_bytes"] - own_charge
    assert [TASK, int(own_run, 16)] not in usage["runs"]
    assert [TASK, int(first, 16)] in usage["runs"]
    if change == "append":
        assert [OTHER_TASK, int(other, 16)] in usage["runs"]
        assert sorted(e.data["seq"] for e in record.events() if e.data.get("session_id") == SESSION) == [0, 2]


def test_every_session_append_leaves_a_locator_before_the_ledger_write(record, monkeypatch):
    run = started(record)
    observed = []

    # Observe at the actual ledger boundary, including ordinary typed events.
    real_append = _store._Open.append

    def append(opened, kind, ident, body):
        if body["data"].get("session_id") == SESSION:
            observed.append(record.session_approval_runs(SESSION))
            assert (TASK, run) in observed[-1]
        return real_append(opened, kind, ident, body)

    monkeypatch.setattr(_store._Open, "append", append)
    assert hook(record, run).status == "written"
    assert observed == [((TASK, run),)]


def test_withdrawal_never_recreates_a_removed_session(record, monkeypatch):
    run = started(record)
    assert hook(record, run).seq == 0
    path = ss.session_path(record, SESSION)
    reserve = tw.reserve_sequence

    def reserved(*args, **kwargs):
        seq = reserve(*args, **kwargs)
        record.run_chain(TASK, run).path.unlink()
        path.unlink()  # A deletion already removed this session's authority.
        return seq

    monkeypatch.setattr(tw, "reserve_sequence", reserved)
    assert hook(record, run).missing == ("envelope_invalid",)
    assert not path.exists()


@pytest.mark.parametrize("form", ["malformed", "foreign", "unrelated", "no_event"])
def test_locator_without_matching_chain_evidence_never_reserves_a_position(record, form):
    from g6.core.storage import state_path

    run = started(record)
    if form == "unrelated":
        assert tw.append_typed(record, TASK, run, "hook_observed", session_id="e" * 64, phase="unknown",
                               data=dict(event="prompt", input_schema="valid")).status == "written"
    locator = dict(project=PROJECT, task=TASK, run=run, session=SESSION)
    if form == "foreign":
        locator["project"] = OTHER_PROJECT
    folder = state_path("improvement", "record_approvals")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "untrusted.json").write_text(
        "{" if form == "malformed" else json.dumps({"projects": {PROJECT: locator}}), encoding="utf-8")
    assert ss.reserve_sequence(record, SESSION, TASK) == 0
    assert ss.load_session(record, SESSION, TASK)["next_seq"] == 1
    assert ss.load_accounting(record, SESSION)["event_count"] == 1
