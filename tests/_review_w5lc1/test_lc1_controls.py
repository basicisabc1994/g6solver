"""Lifecycle follow-up review 1: controls. Each of these PASSES at c0e8ed2c, on real files."""
import json

import pytest

from g6.harness.workflow import lifecycle, policy, typed_writer
from g6.harness.workflow.session_store import SessionRefused, reserve_sequence

from tests._review_w5lc1.lc1kit import (OTHER_TASK, PROJECT, SESSION, TASK, data_files, index_path, names_anywhere,
                                        new_record, read, sample, send, start, unlink_refused, usage_path)


def _delete(scope="task", ident=TASK, **kwargs):
    return lifecycle.delete(PROJECT, scope=scope, ident=ident, by="reviewer", **kwargs)


def _shared(record):
    """One session with an event in each of two tasks."""
    run, other = start(record), start(record, "origin-b", task=OTHER_TASK)
    assert send(record, run).status == "written"
    assert send(record, other, task=OTHER_TASK).status == "written"
    return run, other


@pytest.mark.parametrize("scope", ["task", "run"])
def test_c1_a_deletion_scrubs_a_shared_session_and_the_session_goes_on(home, scope):
    record = new_record()
    run, other = _shared(record)
    before = read(usage_path(record))
    reply = _delete(scope=scope, ident=TASK if scope == "task" else run)
    assert reply["status"] == "deleted" and reply["removed"] == 1 and reply["receipt"]["removed"] == 1
    assert names_anywhere(record.root, run, str(int(run, 16))) == []
    if scope == "task":
        assert names_anywhere(record.root, TASK) == []
        assert read(index_path(record))["current_task"] == OTHER_TASK
    after = read(usage_path(record))
    assert after["runs"] == [[OTHER_TASK, int(other, 16)]]
    assert (after["event_count"], after["new_bytes"]) == (before["event_count"], before["new_bytes"])
    later = send(record, other, task=OTHER_TASK)
    assert later.status == "written" and later.seq == 2          # issued positions are kept, none is used twice
    assert len(lifecycle.receipts(PROJECT)) == 1


@pytest.mark.parametrize("scope", ["task", "run"])
@pytest.mark.parametrize("stuck", ["index", "usage"])
def test_c2_an_unfinished_deletion_keeps_the_pair_and_is_finished_by_asking_again(home, monkeypatch, scope, stuck):
    record = new_record()
    run = start(record)
    assert send(record, run).status == "written"
    ident = TASK if scope == "task" else run
    name = (index_path(record) if stuck == "index" else usage_path(record)).name
    pair = (index_path(record).read_bytes(), usage_path(record).read_bytes())
    with unlink_refused(monkeypatch, name):
        first = _delete(scope=scope, ident=ident)
    assert first["status"] == "incomplete" and first["removed"] == 1 and "session files" in first["why"]
    assert (index_path(record).read_bytes(), usage_path(record).read_bytes()) == pair      # together or not at all
    assert [row["removed"] for row in lifecycle.receipts(PROJECT)] == [1]
    second = _delete(scope=scope, ident=ident)
    assert second["status"] == "deleted" and second["removed"] == 2
    assert not index_path(record).exists() and not usage_path(record).exists()
    assert [row["removed"] for row in lifecycle.receipts(PROJECT)] == [3]
    snapshot = {name: (record.root / name).read_bytes() for name in data_files(record.root)}
    third = _delete(scope=scope, ident=ident)
    assert third == {"status": "refused", "removed": 0, "why": f"no such {scope} in this project's record"}
    assert {name: (record.root / name).read_bytes() for name in data_files(record.root)} == snapshot


@pytest.mark.parametrize("which", ["index", "usage"])
def test_c3_a_scope_named_only_by_a_stale_part_is_a_target_once(home, which):
    record = new_record()
    run, other = _shared(record)
    committed = index_path(record) if which == "index" else usage_path(record)
    stale = committed.with_name(committed.name + policy.PART)
    assert send(record, run).status == "written"                    # TASK is the current task again
    stale.write_bytes(committed.read_bytes())                       # a write that stopped before its rename
    assert _delete()["status"] == "deleted"                         # scrubs the pair and removes the part
    assert not stale.exists() and names_anywhere(record.root, TASK) == []
    assert _delete()["status"] == "refused"
    # now only a part names the task: put one back and ask again
    body = read(committed)
    if which == "index":
        body["current_task"] = TASK
    else:
        body["runs"] = sorted([*body["runs"], [TASK, int(run, 16)]])
    stale.write_text(json.dumps(body), encoding="utf-8")
    again = _delete()
    assert again["status"] == "deleted" and not stale.exists() and names_anywhere(record.root, TASK) == []
    assert _delete()["status"] == "refused"
    assert read(usage_path(record))["runs"] == [[OTHER_TASK, int(other, 16)]]


def test_c4_a_deletion_with_the_record_off_still_scrubs_and_leaves_its_receipt(home, monkeypatch):
    record = new_record()
    run, other = _shared(record)
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    reply = _delete()
    assert reply["status"] == "deleted" and names_anywhere(record.root, TASK, run) == []
    assert read(usage_path(record))["runs"] == [[OTHER_TASK, int(other, 16)]]
    assert len(lifecycle.receipts(PROJECT)) == 1
    assert send(record, other, task=OTHER_TASK).status == "off"


def test_c5_bare_reservations_stop_at_the_ordinary_bound_and_the_close_still_fits(home, monkeypatch):
    monkeypatch.setattr(typed_writer, "MAX_EVENTS", 104)
    monkeypatch.setattr(typed_writer, "RESERVE_EVENTS", 100)
    record = new_record()
    run = start(record)
    assert send(record, run).status == "written"                    # position 0
    assert [reserve_sequence(record, SESSION, TASK) for _ in range(3)] == [1, 2, 3]     # up to the bound of 4
    before = (index_path(record).read_bytes(), usage_path(record).read_bytes())
    with pytest.raises(SessionRefused) as refused:
        reserve_sequence(record, SESSION, TASK)
    assert refused.value.code == "storage_limit"
    assert (index_path(record).read_bytes(), usage_path(record).read_bytes()) == before   # refused before either write
    close = send(record, run, kind="session_close", data=sample(
        "session_close", turn_count=0, entry_count=0, event_count=2, inventories_complete=True, meter_complete=True))
    assert close.status == "written" and "sequence_gap" in close.missing


def test_c6_deleting_a_damaged_run_scrubs_it_and_the_session_can_write_again(home):
    record = new_record()
    run, other = _shared(record)
    record.run_chain(TASK, run).path.write_bytes(b"{not json\n")
    assert send(record, other, task=OTHER_TASK).missing == ("record_unreadable",)       # V-10, as the contract says
    assert _delete(scope="run", ident=run)["status"] == "deleted"
    assert read(usage_path(record))["runs"] == [[OTHER_TASK, int(other, 16)]]
    assert send(record, other, task=OTHER_TASK).status == "written"


def test_c7_a_task_deletion_leaves_another_tasks_session_and_files_as_they_were(home):
    record = new_record()
    start(record)
    other = start(record, "origin-b", task=OTHER_TASK)
    assert send(record, other, task=OTHER_TASK).status == "written"
    kept = {name: (record.root / name).read_bytes() for name in data_files(record.root) if TASK not in name}
    assert _delete()["status"] == "deleted"
    now = {name: (record.root / name).read_bytes() for name in data_files(record.root)
           if name != policy.RECEIPTS}
    assert now == kept
