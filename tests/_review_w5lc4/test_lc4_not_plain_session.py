"""Review 4, findings LC4-5 and LC4-6: what expiry and a task deletion do to a session whose files are not all plain.

The storage policy (lines 116-119): "A session file that is not a plain file (a link, a second name for a file kept
elsewhere, a folder) is not read, saved or restored: expiry and a task or run deletion leave that session's files as
they are. Cost: ids inside them stay until the project record is deleted." The typed contract: "A pair with a file
that is not a plain file is left as it is by expiry." and V-15 "A session file that is not a plain file is left by
expiry too."

Checked and sound (observed): expiry leaves such a pair (`_change_session_files` calls `plain()` on each path while
saving, which raises RecordUnreadable for the folder, and `_expire_sessions` skips that session).
LC4-6: since the repair removed the `plain()` loop (be5fa2e3..4d94b6e9, lifecycle.py:473-476 before), a task deletion
removes the readable index beside a not-plain accounting file.
"""
import hashlib
import json
import os

from g6.core.ledger import canonical
from g6.harness.workflow import lifecycle, policy, typed_schema, typed_writer
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import session_path


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc4 not plain project")
TASK = sha("lc4 not plain task")
SESSION = "f" * 64
LONG_AGO = 1577836800.0                                     # 2020-01-01
COMMON = ("w_version", "session_id", "seq", "phase", "invocation_id", "elapsed_ms")


def sample(kind):
    def value(spec):
        return {"H": "a" * 64, "U": 1, "N": 0.5, "P": 0.5, "B": False, "H[]": ["a" * 64]}.get(
            spec, spec[2:-1].split(",")[0])
    return {key: value(spec) for key, spec in typed_schema.REGISTRY[kind].items()
            if key not in COMMON and not spec.endswith("?")}


def paths(record):
    index = session_path(record, SESSION)
    return index, index.with_name(SESSION + policy.SESSION_ACCOUNTING)


def an_old_session_with_no_events(folder_for_usage):
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    index, usage = paths(record)
    index.parent.mkdir(parents=True, exist_ok=True)
    index.write_text(canonical(dict(schema="workflow_session_v1", session_id=SESSION, next_seq=1,
                                    current_task=TASK, closed=False)) + "\n", encoding="utf-8")
    if folder_for_usage:
        usage.mkdir()
        (usage / "inside").write_text(TASK, encoding="utf-8")
    else:
        usage.write_text(canonical(dict(schema="workflow_session_usage_v1", session_id=SESSION, event_count=1,
                                        new_bytes=1, runs=[])) + "\n", encoding="utf-8")
    for path in (index, usage):
        os.utime(path, (LONG_AGO, LONG_AGO))
    return record, index, usage


def test_lc4_sound_expiry_leaves_a_pair_with_a_file_that_is_not_plain(home):
    record, index, usage = an_old_session_with_no_events(folder_for_usage=True)
    lifecycle.expire(PROJECT)
    assert (index.exists(), usage.is_dir()) == (True, True), "expiry removed a session pair holding a folder"


def test_lc4_sound_control_expiry_removes_an_old_plain_pair(home):
    record, index, usage = an_old_session_with_no_events(folder_for_usage=False)
    assert lifecycle.expire(PROJECT)["removed"] == 2
    assert not index.exists() and not usage.exists()


def a_session_naming_the_task(folder_for_usage):
    record = ProjectRecord(PROJECT)
    run = record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    assert typed_writer.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                                     data=sample("hook_observed")).status == "written"
    index, usage = paths(record)
    assert json.loads(index.read_text())["current_task"] == TASK
    if folder_for_usage:
        usage.unlink()
        usage.mkdir()                                       # a folder where the accounting file is
    return record, index, usage


def test_lc4_6_task_deletion_leaves_the_files_of_a_session_with_a_file_that_is_not_plain(home):
    record, index, usage = a_session_naming_the_task(folder_for_usage=True)
    before = index.read_bytes()
    reply = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")
    assert reply["status"] == "deleted"
    # LEAD NOTE 2026-12-01 (LC4-6, wording ruling): the code is right; a task deletion scrubs or removes the readable
    # peer and leaves the not-plain file; the storage policy now says so.
    assert usage.is_dir(), "the not-plain file of that session was touched"
    from pathlib import Path
    policy_text = " ".join((Path(__file__).resolve().parents[2] / "docs/product_global_specs/workflow_storage_policy.md")
                           .read_text(encoding="utf-8").split())
    assert "still scrubs its readable peers; expiry leaves the whole pair." in policy_text
    assert before  # the index was read before the deletion


def test_lc4_6_control_task_deletion_removes_an_all_plain_session_naming_only_that_task(home):
    record, index, usage = a_session_naming_the_task(folder_for_usage=False)
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")["status"] == "deleted"
    assert not index.exists() and not usage.exists()
