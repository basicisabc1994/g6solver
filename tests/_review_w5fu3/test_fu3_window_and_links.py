"""Review 3: the changed policy sentences against the code (lock path kinds, the put-right window), and what FU2-1's
always-run check changes for a file whose rows are all valid."""
import hashlib
import json
import os
import stat
import subprocess
import threading
from datetime import UTC, datetime, timedelta

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow._store import RecordLockFailed
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("fu3 window project")
TASK = sha("fu3 window task")
FAR = datetime.now(UTC) + timedelta(days=4000)          # everything is past its period


def setup(lock=None, tmp_path=None):
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    path = record.root / (policy.RECEIPTS + policy.LOCK)
    if lock == "folder":
        path.mkdir()
    elif lock == "junction":
        target = tmp_path / "junction-target"
        target.mkdir()
        subprocess.run(["cmd", "/c", "mklink", "/J", str(path), str(target)], check=True, capture_output=True)
        assert stat.S_ISDIR(path.lstat().st_mode) and not stat.S_ISLNK(path.lstat().st_mode)
    elif lock == "hardlink":
        target = tmp_path / "hard-target.lock"
        target.write_bytes(b"")
        os.link(target, path)
        assert stat.S_ISREG(path.lstat().st_mode)
    return record, path


def export_with_other_at_move(monkeypatch, record, other):
    real = os.replace
    ran = []

    def replace(src, dst, *args, **kwargs):
        if str(dst).endswith(policy.INSPECTION) and str(src).endswith(policy.PART) and not ran:
            ran.append("started")
            thread = threading.Thread(target=lambda: ran.append(other()))
            thread.start()
            thread.join(timeout=30)
            assert not thread.is_alive()
        return real(src, dst, *args, **kwargs)
    monkeypatch.setattr(os, "replace", replace)
    try:
        lifecycle.export(PROJECT)
        return None, ran
    except OSError as raised:
        return raised, ran


# -- FU3-1: the put-right window, for an expiry ------------------------------------------------------------------
# LEAD NOTE 2026-12-01 (ruling FU3-1, stated limit): if the lock file is put right while a lock-free export is going
# on, an expiry started then can likewise make that export fail; asking again works. The code does not change; this
# node asserts the stated limit and the policy sentence that states it.
def test_fu3_1_an_expiry_started_after_the_lock_is_put_right_can_fail_a_live_lock_free_export_as_the_limit_states(
        home, monkeypatch):
    record, lock = setup("folder")

    def put_right_then_expire():
        lock.rmdir()                                                     # the person puts the lock right by hand
        return lifecycle.expire(PROJECT)
    raised, ran = export_with_other_at_move(monkeypatch, record, put_right_then_expire)
    assert isinstance(raised, FileNotFoundError), (raised, ran)
    assert not (record.root / policy.INSPECTION).exists()
    lifecycle.export(PROJECT)                                            # asking again works
    assert (record.root / policy.INSPECTION).exists()
    from pathlib import Path
    text = " ".join((Path(__file__).resolve().parents[2] / "docs/product_global_specs/workflow_storage_policy.md")
                    .read_text(encoding="utf-8").split())
    # FU4-1 (2026-12-01): the window sentence now names expiry
    assert ("If that lock file is put right while such an export or corrections run is going on, a deletion or expiry "
            "started then can finish first, and that export or correction can still show or re-create what it removed; "
            "an expiry started then can also make that export fail; asking again works.") in text


def test_fu3_1_control_without_the_repair_the_expiry_removes_nothing_and_the_export_completes(home, monkeypatch):
    record, _ = setup("folder")
    raised, ran = export_with_other_at_move(monkeypatch, record, lambda: lifecycle.expire(PROJECT))
    assert raised is None and ran[1] == {"status": "nothing", "removed": 0}, ran
    assert (record.root / policy.INSPECTION).exists()


# -- lock path kinds: junction, hard link, read-only regular file ------------------------------------------------
@pytest.mark.skipif(os.name != "nt", reason="junctions are a Windows kind")
def test_fu3_a_junction_at_the_lock_path_counts_as_not_regular(home, tmp_path):
    record, path = setup("junction", tmp_path)
    try:
        assert lifecycle.export(PROJECT).exists()                         # export goes on without the lock
        reply = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")
        assert (reply["status"], reply["removed"]) == ("incomplete", 0)
        assert lifecycle.expire(PROJECT, now=FAR) == {"status": "nothing", "removed": 0}
        assert (record.root / "tasks" / TASK).is_dir()
    finally:
        os.rmdir(path)


def test_fu3_a_hard_link_at_the_lock_path_is_a_regular_file_and_takes_the_lock(home, tmp_path):
    record, _ = setup("hardlink", tmp_path)
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")["status"] == "deleted"
    assert not (record.root / "tasks" / TASK).exists()


def test_fu3_a_read_only_regular_lock_stops_expiry_and_deletion(home):
    record, path = setup()
    path.write_bytes(b"")
    os.chmod(path, stat.S_IREAD)                                          # a file this test created
    try:
        assert lifecycle.expire(PROJECT, now=FAR) == {"status": "nothing", "removed": 0}
        reply = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")
        assert (reply["status"], reply["removed"]) == ("incomplete", 0)
        assert (record.root / "tasks" / TASK).is_dir()
    finally:
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
    assert lifecycle.expire(PROJECT, now=FAR)["status"] == "expired"     # control: put right, expiry works


# -- what the always-run check changes for a file whose rows are all valid ---------------------------------------
@pytest.mark.parametrize("folder_lock", [False, True], ids=["plain", "folder"])
def test_fu3_a_delete_row_whose_check_meets_a_busy_chain_refuses_the_whole_file_in_both_lock_states(
        home, monkeypatch, folder_lock):
    """Observed change: at 92c52963 the folder state applied the annotation and replied incomplete."""
    record, _ = setup("folder" if folder_lock else None)
    target = record.events(task=TASK)[0].event_id
    (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"target": target, "action": "annotate", "note": "a note", "by": "person"},
        {"action": "delete", "scope": "task", "id": sha("held only by a bound entry"), "by": "person"}]}),
        encoding="utf-8")

    def busy(chains, scope, ident):
        raise RecordLockFailed("its lock could not be acquired")      # a bound chain's lock is held elsewhere
    monkeypatch.setattr(lifecycle, "_holds", busy)
    result = lifecycle.apply_corrections(PROJECT)
    assert (result["status"], result["applied"]) == ("refused", 0), result
    assert result["problems"][0].startswith("entry 2: A file of the record is in use")
    assert record.annotations(TASK) == ()
