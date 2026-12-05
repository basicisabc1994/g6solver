"""Lifecycle follow-up review 3 (at be5fa2e3): findings, each with a passing control beside it.

Self-contained: a real record on disk under a temporary G6_HOME, nothing imported from the checkout's own tests.
"""
import hashlib
import json
import os
from datetime import UTC, datetime, timedelta

import pytest

from g6.harness.workflow import lifecycle, policy, typed_schema, typed_writer
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import session_path

from pathlib import Path

# LEAD NOTE 2026-12-01: the exact Limit sentences the lead ruled for R3-3 and R3-4.
LIMIT_R3_3 = 'Limit: while a run of the project cannot be read, expiry of every session index and accounting file is deferred, and expiry never removes an unreadable run, so the deferral lasts until that run is read again, deleted, or the project is deleted.'
LIMIT_R3_4 = "Limit: a `.lock` file holds no record data; project deletion keeps the lock files at the project's top, and emptying a chain keeps its `.lock`, so each such lock stays as an empty file."



def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc3 project")
TASK, OTHER_TASK = sha("lc3 task one"), sha("lc3 task two")
SESSION = "d" * 64
BASE = sha("baseline")
COMMON = ("w_version", "session_id", "seq", "phase", "invocation_id", "elapsed_ms")
LONG_AGO = datetime(2020, 1, 1, tzinfo=UTC).timestamp()


def sample(kind):
    def value(spec):
        return {"H": "a" * 64, "U": 1, "N": 0.5, "P": 0.5, "B": False, "H[]": ["a" * 64]}.get(
            spec, spec[2:-1].split(",")[0])
    return {key: value(spec) for key, spec in typed_schema.REGISTRY[kind].items()
            if key not in COMMON and not spec.endswith("?")}


def start(record, origin="origin-a", *, task=TASK, at=None):
    return record.start_run(task, "loop_session", origin, baseline_sha256=BASE, at=at)


def send(record, run, *, task=TASK, session=SESSION, **kwargs):
    return typed_writer.append_typed(record, task, run, "hook_observed", session_id=session, phase="unknown",
                                     data=sample("hook_observed"), **kwargs)


def index_path(record, session=SESSION):
    return session_path(record, session)


def usage_path(record, session=SESSION):
    return session_path(record, session).with_name(session + policy.SESSION_ACCOUNTING)


def delete(scope="task", ident=TASK):
    return lifecycle.delete(PROJECT, scope=scope, ident=ident, by="reviewer")


# -- R3-1: one undecodable byte in receipts.jsonl and the next write keeps none of the other receipt lines ------------
def _receipts_with_a_bad_line(record, bad: bytes):
    start(record)
    start(record, "origin-b", task=OTHER_TASK)
    assert delete(ident=OTHER_TASK)["status"] == "deleted"
    kept = lifecycle.receipts(PROJECT)
    assert [row["reason"] for row in kept] == ["deletion_requested"]
    with open(record.root / policy.RECEIPTS, "ab") as handle:       # one damaged line after a good one
        handle.write(bad + b"\n")
    return kept[0]


def test_r3_1a_an_undecodable_receipt_line_does_not_cost_a_deletion_the_other_receipts(home):
    record = ProjectRecord(PROJECT)
    earlier = _receipts_with_a_bad_line(record, b"\xff\xfe not a receipt")
    assert delete()["status"] == "deleted"
    rows = lifecycle.receipts(PROJECT)
    assert earlier in rows, f"the earlier deletion's receipt is gone; left: {rows}"


def test_r3_1b_an_undecodable_receipt_line_does_not_cost_an_expiry_the_other_receipts(home):
    record = ProjectRecord(PROJECT)
    earlier = _receipts_with_a_bad_line(record, b"\xff\xfe not a receipt")
    lifecycle.expire(PROJECT)                       # g6_workflow_export and g6_workflow_correct call this first
    rows = lifecycle.receipts(PROJECT)
    assert earlier in rows, f"the earlier deletion's receipt is gone; left: {rows}"


def test_r3_1_control_a_decodable_bad_line_is_dropped_alone(home):
    record = ProjectRecord(PROJECT)
    earlier = _receipts_with_a_bad_line(record, b"{not a receipt")
    lifecycle.expire(PROJECT)
    assert lifecycle.receipts(PROJECT) == (earlier,)
    assert delete()["status"] == "deleted"
    assert earlier in lifecycle.receipts(PROJECT)


# -- R3-2: a session file that is not a plain file makes a task deletion unfinishable, against "never fail deletion" --
def _session_naming_task(record):
    run = start(record)
    assert send(record, run).status == "written"
    assert json.loads(index_path(record).read_text())["current_task"] == TASK
    return run


def test_r3_2_a_folder_where_a_part_would_be_does_not_leave_the_deletion_unfinished_for_good(home):
    record = ProjectRecord(PROJECT)
    _session_naming_task(record)
    index = index_path(record)
    index.with_name(index.name + policy.PART).mkdir()      # not a plain file: "not read, saved or restored"
    first = delete()
    second = delete()                                       # the reply said: "Ask again to finish the deletion."
    third = delete()
    unfinished = [r["reason"] for r in lifecycle.receipts(PROJECT)]
    statuses = (first["status"], second["status"], third["status"])
    assert "deleted" in statuses and unfinished == ["deletion_requested"], (statuses, unfinished)


def test_r3_2_control_the_same_session_without_the_folder_is_scrubbed_and_the_deletion_finishes(home):
    record = ProjectRecord(PROJECT)
    _session_naming_task(record)
    assert delete()["status"] == "deleted"
    assert not index_path(record).exists()


# -- R3-3: one unreadable run anywhere keeps every session's files past their period, with no end -----------------------
def _old_session_and_a_young_run(record):
    old = start(record, at="2020-01-01T00:00:00Z")
    assert send(record, old, at="2020-01-02T00:00:00Z").status == "written"
    for path in (index_path(record), usage_path(record)):
        os.utime(path, (LONG_AGO, LONG_AGO))       # the session's last own write of the index was in 2020
    young = start(record, "origin-b", task=OTHER_TASK)
    return old, young


def test_r3_3_an_unreadable_young_run_in_another_task_does_not_keep_an_old_session_for_ever(home):
    record = ProjectRecord(PROJECT)
    old, young = _old_session_and_a_young_run(record)
    record.run_chain(OTHER_TASK, young).path.write_bytes(b"{damaged\n")
    for _ in range(2):                              # a second expiry, as a later export would run, changes nothing
        lifecycle.expire(PROJECT)
    assert record.runs(TASK) == ()                  # the old run itself went
    # LEAD NOTE 2026-12-01 (R3-3, lead ruling: a stated Limit, V-9's cost copied into the storage policy): the old
    # session is still kept while the young run is unreadable; the policy must say so, with no end until the run is
    # read again or deleted.
    assert index_path(record).exists()
    doc = " ".join((Path(__file__).resolve().parents[2] / "docs/product_global_specs/workflow_storage_policy.md")
                   .read_text(encoding="utf-8").split())
    assert LIMIT_R3_3 in doc


def test_r3_3_control_with_the_young_run_readable_the_old_session_goes(home):
    record = ProjectRecord(PROJECT)
    _old_session_and_a_young_run(record)
    lifecycle.expire(PROJECT)
    assert record.runs(TASK) == ()
    assert not index_path(record).exists() and not usage_path(record).exists()


# -- R3-4: project deletion leaves the .lock beside each file it removed at the project's top -------------------------
def test_r3_4_project_deletion_removes_the_lock_beside_the_feedback_file(home):
    from g6.harness.workflow.feedback import FeedbackStore

    record = ProjectRecord(PROJECT)
    start(record)
    FeedbackStore(PROJECT).opt("out", by="person", at="2026-11-30T00:00:00Z", via="corrections")
    assert (record.root / (policy.FEEDBACK + policy.LOCK)).exists()
    assert delete(scope="project", ident=PROJECT)["status"] == "deleted"
    left = sorted(p.name for p in record.root.iterdir())
    # LEAD NOTE 2026-12-01 (R3-4, lead ruling: a stated Limit): the top-level lock stays; the storage policy must say
    # so, and its sentences that a lock goes with its file or stays only until project deletion are corrected.
    assert policy.FEEDBACK + policy.LOCK in left, f"left at the project's top: {left}"
    doc = " ".join((Path(__file__).resolve().parents[2] / "docs/product_global_specs/workflow_storage_policy.md")
                   .read_text(encoding="utf-8").split())
    assert LIMIT_R3_4 in doc


def test_r3_4_control_project_deletion_removes_the_feedback_file_and_its_head(home):
    from g6.harness.workflow.feedback import FeedbackStore

    record = ProjectRecord(PROJECT)
    start(record)
    FeedbackStore(PROJECT).opt("out", by="person", at="2026-11-30T00:00:00Z", via="corrections")
    assert delete(scope="project", ident=PROJECT)["status"] == "deleted"
    left = sorted(p.name for p in record.root.iterdir())
    assert policy.FEEDBACK not in left and not any(name.endswith(policy.HEAD) for name in left), left
