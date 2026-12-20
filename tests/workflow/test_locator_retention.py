# SPDX-License-Identifier: Apache-2.0
"""Storage policy v7 (0.5.1): the improvement store's record locators are a stored kind of the record. A binding
lasts 180 days from its own last write and goes with deletion of the run, task or project it names. The folder is
shared by every project, so a project's expiry or deletion never removes another project's binding, waits for the
lock a concurrent writer holds, and changes nothing it cannot read."""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest

from g6.core.ledger import digest
from g6.core.storage import state_path
from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow import record as rec
from g6.harness.workflow.typed_writer import append_typed
from g6.workforce.receipt_store import _locked
from tests.workflow.kit import OTHER_PROJECT, OTHER_TASK, PROJECT, T0, TASK, at, event, started

RECEIPT, SECOND = "a" * 64, "c" * 64
SESSION, OTHER_SESSION = "d" * 64, "e" * 64
DAYS = policy.RETENTION_DAYS["locators"]


def receipt_path(receipt: str = RECEIPT):
    return state_path(*policy.LOCATOR_FOLDER, policy.locator(policy.RECEIPT_LOCATOR, receipt))


def hint_path(project: str, session: str, task: str, run: str):
    return state_path(*policy.LOCATOR_FOLDER, policy.locator(
        policy.SESSION_LOCATOR, digest(["workflow.session_run", project, session, task, run])))


def bindings(path) -> dict:
    return json.loads(path.read_bytes())["projects"]


def approve(record: rec.ProjectRecord, run: str, receipt: str = RECEIPT, *, task: str = TASK) -> bool:
    return record.append(event(run, "candidate_approval", receipt[:8], project=record.project, task=task,
                               data=dict(result="approved", approval_sha256=receipt, generation=0)))


def hook(record: rec.ProjectRecord, run: str, *, task: str = TASK, session: str = SESSION):
    result = append_typed(record, task, run, "hook_observed", session_id=session, phase="unknown",
                          data=dict(event="prompt", input_schema="valid"))
    assert result.status == "written", result
    return result


def dated(path, project: str, when: datetime) -> None:
    """Give one project's receipt binding the date of its last write (as a binding written then would carry)."""
    stored = json.loads(path.read_bytes())
    stored["projects"][project]["at"] = when.strftime(rec.TIME_FORMAT)
    path.write_text(json.dumps(stored), encoding="utf-8")


def touched(path, when: datetime) -> None:
    os.utime(path, (when.timestamp(), when.timestamp()))


# -- the period -------------------------------------------------------------------------------------------------
def test_a_receipt_binding_is_kept_to_the_last_second_of_its_period_and_then_removed(home):
    record = rec.ProjectRecord(PROJECT)
    run = started(record)
    assert approve(record, run)
    written = bindings(receipt_path())[PROJECT]
    assert set(written) == {"project", "task", "run", "event", "at"}     # each write dates the binding
    dated(receipt_path(), PROJECT, T0)
    kept = lifecycle.expire(PROJECT, now=T0 + timedelta(days=DAYS))
    assert bindings(receipt_path())[PROJECT]["run"] == run, kept
    gone = lifecycle.expire(PROJECT, now=T0 + timedelta(days=DAYS, seconds=1))
    assert not receipt_path().exists()
    assert gone["status"] == "expired" and gone["removed"] >= 1 and "warnings" not in gone, gone


def test_a_session_hint_is_kept_to_the_last_second_from_its_modification_time(home):
    record = rec.ProjectRecord(PROJECT)
    run = started(record)
    hook(record, run)
    hint = hint_path(PROJECT, SESSION, TASK, run)
    assert hint.is_file()
    touched(hint, T0)
    assert lifecycle.expire(PROJECT, now=T0 + timedelta(days=DAYS)).get("warnings") is None
    assert hint.is_file()
    result = lifecycle.expire(PROJECT, now=T0 + timedelta(days=DAYS, seconds=1))
    assert not hint.exists() and "warnings" not in result, result
    hook(record, run)                                         # a later write of that run makes its hint again
    assert hint.is_file()


def test_an_identical_hint_write_marks_the_hint_used(home):
    record = rec.ProjectRecord(PROJECT)
    run = started(record)
    hook(record, run)
    hint = hint_path(PROJECT, SESSION, TASK, run)
    before = hint.read_bytes()
    touched(hint, T0)
    hook(record, run)
    assert hint.read_bytes() == before
    assert hint.stat().st_mtime > (T0 + timedelta(days=1)).timestamp()


def test_a_binding_written_before_v7_ages_from_its_file_and_still_guards(home):
    """Ruling P2: a 0.5.0 locator (no date, and the older single-project form) still loads and still refuses."""
    record = rec.ProjectRecord(PROJECT)
    run = started(record)
    assert approve(record, run)
    path = receipt_path()
    binding = {k: v for k, v in bindings(path)[PROJECT].items() if k != "at"}
    path.write_text(json.dumps(binding), encoding="utf-8")   # the legacy single-project form, undated
    with pytest.raises(rec.ApprovalExists):
        record.append(event(run, "candidate_approval", "second",
                            data=dict(result="approved", approval_sha256=RECEIPT, generation=0)))
    touched(path, T0)
    lifecycle.expire(PROJECT, now=T0 + timedelta(days=DAYS))
    assert path.is_file()
    lifecycle.expire(PROJECT, now=T0 + timedelta(days=DAYS, seconds=1))
    assert not path.exists()


# -- deletion -------------------------------------------------------------------------------------------------------
def _populate() -> dict:
    """Two tasks of PROJECT, each with an approval and a hint; OTHER_PROJECT shares the first receipt."""
    record, other = rec.ProjectRecord(PROJECT), rec.ProjectRecord(OTHER_PROJECT)
    first, second = started(record, "one"), started(record, "two", task=OTHER_TASK)
    hook(record, first)
    hook(record, second, task=OTHER_TASK, session=OTHER_SESSION)
    assert approve(record, first) and approve(record, second, SECOND, task=OTHER_TASK)
    elsewhere = started(other, "three")
    hook(other, elsewhere)
    assert approve(other, elsewhere)
    return dict(first=first, second=second, elsewhere=elsewhere, theirs=bindings(receipt_path())[OTHER_PROJECT],
                their_hint=hint_path(OTHER_PROJECT, SESSION, TASK, elsewhere).read_bytes())


@pytest.mark.parametrize("scope", ["run", "task", "project"])
def test_deleting_a_scope_removes_the_bindings_that_name_it_and_only_those(home, scope):
    made = _populate()
    ident = {"run": made["first"], "task": TASK, "project": ""}[scope]
    result = lifecycle.delete(PROJECT, scope=scope, ident=ident, by="P", now=T0 + timedelta(days=1))
    assert result["status"] == "deleted", result
    assert PROJECT not in bindings(receipt_path())
    assert not hint_path(PROJECT, SESSION, TASK, made["first"]).exists()
    kept = scope != "project"
    assert (PROJECT in bindings(receipt_path(SECOND))) if kept else not receipt_path(SECOND).exists()
    assert hint_path(PROJECT, OTHER_SESSION, OTHER_TASK, made["second"]).exists() is kept
    # another project's binding and hint are never changed
    assert bindings(receipt_path())[OTHER_PROJECT] == made["theirs"]
    assert hint_path(OTHER_PROJECT, SESSION, TASK, made["elsewhere"]).read_bytes() == made["their_hint"]


@pytest.mark.parametrize("door", ["delete", "corrections"])
def test_a_binding_alone_makes_its_run_a_deletion_target(home, door):
    """A run already gone from the record is still deleted from the locators that name it."""
    record = rec.ProjectRecord(PROJECT)
    run = started(record)
    assert approve(record, run)
    for path in record.run_chain(TASK, run).files():
        if path.exists() and not path.name.endswith(policy.LOCK):
            path.unlink()
    if door == "delete":
        result = lifecycle.delete(PROJECT, scope="run", ident=run, by="P", now=T0)
        assert result["status"] == "deleted" and result["removed"] == 1, result
    else:
        (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
            {"action": "delete", "scope": "run", "id": run, "by": "P"}]}), encoding="utf-8")
        result = lifecycle.apply_corrections(PROJECT, now=T0)
        assert result["status"] == "applied" and result["applied"] == 1, result
    assert not receipt_path().exists()


# -- other projects ---------------------------------------------------------------------------------------------
def test_expiry_never_removes_another_projects_binding_even_past_its_period(home):
    made = _populate()
    path = receipt_path()
    for project in (PROJECT, OTHER_PROJECT):
        dated(path, project, T0)
    theirs = bindings(path)[OTHER_PROJECT]
    their_hint = hint_path(OTHER_PROJECT, SESSION, TASK, made["elsewhere"])
    touched(their_hint, T0)
    lifecycle.expire(PROJECT, now=T0 + timedelta(days=DAYS + 1))
    assert bindings(path) == {OTHER_PROJECT: theirs}
    assert their_hint.read_bytes() == made["their_hint"]
    lifecycle.expire(OTHER_PROJECT, now=T0 + timedelta(days=DAYS + 1))
    assert not path.exists() and not their_hint.exists()


def test_rewriting_a_shared_locator_keeps_an_undated_binding_on_its_own_clock(home):
    made = _populate()
    path = receipt_path()
    stored = json.loads(path.read_bytes())
    del stored["projects"][OTHER_PROJECT]["at"]                       # as a binding written before v7
    path.write_text(json.dumps(stored), encoding="utf-8")
    touched(path, T0 + timedelta(days=3))
    lifecycle.delete(PROJECT, scope="run", ident=made["first"], by="P", now=T0 + timedelta(days=4))
    theirs = bindings(path)[OTHER_PROJECT]
    assert theirs.pop("at") == at(days=3)
    assert theirs == {k: v for k, v in made["theirs"].items() if k != "at"}


# -- concurrent writers ---------------------------------------------------------------------------------------------
def test_expiry_waits_for_a_writer_holding_the_receipt_lock_and_keeps_what_it_wrote(home, monkeypatch):
    record, other = rec.ProjectRecord(PROJECT), rec.ProjectRecord(OTHER_PROJECT)
    run = started(record)
    assert approve(record, run)
    dated(receipt_path(), PROJECT, T0)
    elsewhere = started(other)
    entered, release = threading.Event(), threading.Event()
    write = rec.ProjectRecord._write

    def paused(chain, candidate):
        if candidate.project == OTHER_PROJECT and candidate.kind == "candidate_approval":
            entered.set()                     # holds the receipt locator's lock, its pending binding written
            assert release.wait(10)
        return write(chain, candidate)

    monkeypatch.setattr(rec.ProjectRecord, "_write", staticmethod(paused))
    writer = threading.Thread(target=approve, args=(other, elsewhere))
    writer.start()
    assert entered.wait(10)
    done = {}
    sweep = threading.Thread(target=lambda: done.update(lifecycle.expire(PROJECT, now=T0 + timedelta(days=DAYS + 1))))
    sweep.start()
    time.sleep(0.3)
    assert sweep.is_alive()                   # the sweep waits for the writer's lock
    release.set()
    writer.join(10)
    sweep.join(10)
    assert not writer.is_alive() and not sweep.is_alive()
    final = bindings(receipt_path())
    assert list(final) == [OTHER_PROJECT] and final[OTHER_PROJECT]["run"] == elsewhere and "event" in final[OTHER_PROJECT]
    assert done["removed"] >= 1 and "warnings" not in done, done


def test_a_hint_used_while_expiry_waits_on_its_run_is_kept(home):
    record = rec.ProjectRecord(PROJECT)
    run = started(record)
    hook(record, run)
    hint = hint_path(PROJECT, SESSION, TASK, run)
    touched(hint, T0)
    held, release = threading.Event(), threading.Event()

    def writer():
        with _locked(record.run_chain(TASK, run).path):    # a writer appending to the run holds its lock
            held.set()
            assert release.wait(10)
            touched(hint, T0 + timedelta(days=100))          # and marks its hint used before the append
    thread = threading.Thread(target=writer)
    thread.start()
    assert held.wait(10)
    done = []
    sweep = threading.Thread(target=lambda: done.append(
        lifecycle._expire_locators(record, T0 + timedelta(days=DAYS + 1))))
    sweep.start()
    time.sleep(0.3)
    assert sweep.is_alive() and hint.exists()
    release.set()
    thread.join(10)
    sweep.join(10)
    assert done == [0] and hint.is_file()


# -- fail closed --------------------------------------------------------------------------------------------------
def test_an_unreadable_locator_naming_the_project_leaves_deletion_unfinished_and_expiry_unknown(home):
    record = rec.ProjectRecord(PROJECT)
    run = started(record)
    assert approve(record, run)
    damaged = receipt_path(SECOND)
    damaged.write_text("{" + PROJECT, encoding="utf-8")
    foreign = receipt_path("f" * 64)
    foreign.write_text("{" + OTHER_PROJECT, encoding="utf-8")
    expired = lifecycle.expire(PROJECT, now=datetime.now(UTC) + timedelta(days=DAYS + 1))
    assert any(w["part"]["name"] == "approval locators" for w in expired["warnings"]), expired
    assert not receipt_path().exists()                    # what could be read was still swept
    assert damaged.read_text(encoding="utf-8") == "{" + PROJECT
    again = rec.ProjectRecord(PROJECT)
    second = started(again, "again")
    assert approve(again, second)
    result = lifecycle.delete(PROJECT, scope="project", by="P")
    assert result["status"] == "incomplete" and result["code"] == rec.CODE, result
    assert "approval locators" in result["why"]
    assert damaged.read_text(encoding="utf-8") == "{" + PROJECT
    damaged.unlink()                                      # put right by hand: asking again finishes the deletion
    assert lifecycle.delete(PROJECT, scope="project", by="P")["status"] == "deleted"
    assert foreign.read_text(encoding="utf-8") == "{" + OTHER_PROJECT and not receipt_path().exists()


def test_a_locator_folder_that_is_not_a_folder_stops_deletion(home):
    record = rec.ProjectRecord(PROJECT)
    run = started(record)
    folder = state_path(*policy.LOCATOR_FOLDER)
    folder.parent.mkdir(parents=True, exist_ok=True)
    folder.write_text("", encoding="utf-8")
    result = lifecycle.delete(PROJECT, scope="run", ident=run, by="P", now=T0)
    assert result["status"] == "incomplete", result
    assert folder.is_file()
