"""Review 2, observations (these pass at 92c52963 and record what the person sees): the two paths the builder named
as still reaching the generic MCP "open elsewhere / in use, ask again" replies, and the check-then-open window.

(a) A regular receipt lock whose open is denied (here: the read-only attribute on a lock file this test creates, no
    ACL change). `_receipt_lock_unopenable` says "regular", `_locked` raises PermissionError, and g6_workflow_export
    replies "A file of the export is open elsewhere ... Ask again after the file is closed"; g6_workflow_correct
    replies "A file of the record is in use ... Ask again". Asking again never succeeds until the file is fixed.
(b) A folder in place of `corrections.lock` (with corrections.json present): `_locked(root / "corrections")` raises,
    and g6_workflow_correct gives the same "in use ... Ask again" reply, forever.
(c) A regular lock replaced by a folder between the check and the open: the export raises once (generic reply), and
    asking again takes the lock-free path and succeeds, so that reply is true there.
"""
import hashlib
import json
import os
import stat

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord
from g6.mcp import workflow


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


TASK = sha("fu2 generic replies task")


def setup(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    project = workflow._project(str(repo))
    record = ProjectRecord(project)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    target = record.events(task=TASK)[0].event_id
    (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"target": target, "action": "annotate", "note": "a note", "by": "person"}]}), encoding="utf-8")
    return str(repo), project, record


def card(reply):
    return json.dumps(reply.get("warning_card"), default=str)


def test_fu2_obs_a_read_only_regular_receipt_lock_gives_the_ask_again_replies_forever(home, tmp_path):
    repo, project, record = setup(tmp_path)
    lock = record.root / (policy.RECEIPTS + policy.LOCK)
    lock.write_bytes(b"")
    os.chmod(lock, stat.S_IREAD)
    try:
        assert not lifecycle._receipt_lock_unopenable(record)        # regular: not the lock-free path
        for _ in range(2):                                           # asking again changes nothing
            exported, corrected = workflow.export(repo), workflow.correct(repo)
            assert exported["result"] == {"status": "incomplete"}
            # FU4-2 (2026-12-01): the reply also names a file or lock in use.
            # LEAD NOTE 2026-12-02 (fu2 review 1, ruling R1-2): the export's next step now fits a busy lock too
            # ("Ask again in a moment."); the reply still names a file or lock in use.
            assert "open or in use elsewhere" in card(exported) and "Ask again" in card(exported)
            assert corrected["result"] == {"status": "incomplete"}
            assert "in use" in card(corrected) and "Ask again" in card(corrected)
        assert record.annotations(TASK) == () and not (record.root / policy.INSPECTION).exists()
        deleted = lifecycle.delete(project, scope="task", ident=TASK, by="person")
        assert (deleted["status"], deleted["removed"]) == ("incomplete", 0)
    finally:
        os.chmod(lock, stat.S_IREAD | stat.S_IWRITE)


def test_fu2_obs_b_a_folder_corrections_lock_gives_the_in_use_reply_forever(home, tmp_path):
    repo, project, record = setup(tmp_path)
    (record.root / ("corrections" + policy.LOCK)).mkdir()
    for _ in range(2):
        corrected = workflow.correct(repo)
        assert corrected["result"] == {"status": "incomplete"}
        assert "in use" in card(corrected) and "Ask again" in card(corrected)
    assert record.annotations(TASK) == ()
    assert workflow.export(repo)["result"]["status"] == "written"   # export does not take that lock


def test_fu2_obs_c_a_lock_replaced_by_a_folder_after_the_check_fails_once_then_works(home, tmp_path, monkeypatch):
    repo, project, record = setup(tmp_path)
    lock = record.root / (policy.RECEIPTS + policy.LOCK)
    lock.write_bytes(b"")
    real = lifecycle._receipt_lock_unopenable
    calls = []

    def check(rec):
        answer = real(rec)
        if len(calls) == 1:                                          # the export's check (the expire's came first)
            lock.unlink()
            lock.mkdir()                                             # replaced between the check and the open
        calls.append(answer)
        return answer
    monkeypatch.setattr(lifecycle, "_receipt_lock_unopenable", check)
    first = workflow.export(repo)
    # FU4-2 (2026-12-01): the reply also names a file or lock in use.
    assert first["result"] == {"status": "incomplete"} and "open or in use elsewhere" in card(first)
    second = workflow.export(repo)
    assert second["result"]["status"] == "written"
