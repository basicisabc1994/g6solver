# SPDX-License-Identifier: Apache-2.0
"""Local inspection, correction, expiry and deletion of the workflow record (design 17.3 "Workflow data and consent"):
all by local code, with no model and no network, and tested before collection is switched on anywhere."""
from __future__ import annotations

import ast
import json
import os
import stat
from datetime import timedelta
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow import record as rec
from tests.workflow.kit import OTHER_TASK, PROJECT, T0, TASK, event, started

MARK = "ZEBRA-MARKER-7731"


def test_fu2r1_unreadable_reply_does_not_claim_no_prior_changes():
    from g6.mcp import workflow

    reply = workflow._unreadable(PROJECT, rec.RecordUnreadable("its receipts cannot be read"))
    card = json.dumps(reply["warning_card"])
    # Review 2 mutant W8: an unreadable part does not mean no part can be read.
    assert reply["warning_card"]["message"].startswith("A part ")
    assert "nothing was changed" not in card
    assert "not a plain file" in card and "receipts.jsonl" in card and "second name" in card
    assert "put it right by hand" in card and "ask again" in card
    assert "Delete that part of the record (g6_workflow_delete), or leave it" in card


def test_fu2r1_not_plain_receipts_stop_an_unheld_corrections_delete_before_any_write(home, tmp_path):
    record = rec.ProjectRecord(PROJECT)
    run = started(record)
    started(record, task=OTHER_TASK, origin="other")
    assert lifecycle.delete(PROJECT, scope="task", ident=OTHER_TASK, by="person", now=T0)["status"] == "deleted"
    target = record.events(run=run)[0].event_id
    _corrections(home, [{"target": target, "action": "annotate", "note": "kept out", "by": "person"},
                        {"action": "delete", "scope": "task", "id": "f" * 64, "by": "person"}])
    before = _snapshot(home)
    backup = tmp_path / "backup-receipts.jsonl"
    os.link(record.root / policy.RECEIPTS, backup)
    try:
        with pytest.raises(OSError):
            lifecycle.apply_corrections(PROJECT, now=T0)
        assert record.annotations(TASK) == ()
        assert _snapshot(home) == before
    finally:
        backup.unlink()


def test_fu2r1_not_plain_receipts_leave_the_existing_export_untouched(home, tmp_path):
    record = rec.ProjectRecord(PROJECT)
    started(record)
    started(record, task=OTHER_TASK, origin="other")
    assert lifecycle.delete(PROJECT, scope="task", ident=OTHER_TASK, by="person", now=T0)["status"] == "deleted"
    inspection = lifecycle.export(PROJECT, now=T0)
    before = _snapshot(home)
    backup = tmp_path / "backup-receipts.jsonl"
    os.link(record.root / policy.RECEIPTS, backup)
    try:
        with pytest.raises(rec.RecordUnreadable):
            lifecycle.export(PROJECT, now=T0)
        assert inspection.exists()
        assert _snapshot(home) == before
    finally:
        backup.unlink()


def test_fu2r1_unreadable_export_reply_after_expiry_names_manual_repair(home, tmp_path, monkeypatch):
    from g6.mcp import workflow

    record = rec.ProjectRecord(PROJECT)
    started(record)
    started(record, task=OTHER_TASK, origin="other")
    assert lifecycle.delete(PROJECT, scope="task", ident=OTHER_TASK, by="person", now=T0)["status"] == "deleted"
    backup = tmp_path / "backup-receipts.jsonl"
    os.link(record.root / policy.RECEIPTS, backup)
    real_expire = lifecycle.expire
    monkeypatch.setattr(workflow, "_project", lambda repo: PROJECT)
    monkeypatch.setattr(workflow, "_self_changes", lambda repo: [])
    monkeypatch.setattr(lifecycle, "expire", lambda project: real_expire(project, now=T0 + timedelta(days=181)))
    try:
        reply = workflow.export("unused")
        assert reply["result"]["status"] == "unreadable"
        assert not (record.root / "tasks" / TASK).exists()
        card = json.dumps(reply["warning_card"])
        assert "nothing was changed" not in card
        assert "not a plain file" in card and "receipts.jsonl" in card and "second name" in card
        assert "put it right by hand" in card and "ask again" in card
        assert "Delete that part of the record (g6_workflow_delete), or leave it" in card
    finally:
        backup.unlink()


@pytest.mark.parametrize("operation", ["expiry", "later_deletion"])
def test_fu4_not_plain_receipts_preserve_earlier_lines_and_block_deletion(home, tmp_path, operation):
    record = rec.ProjectRecord(PROJECT)
    started(record)
    started(record, task=OTHER_TASK, origin="other")
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person", now=T0)["status"] == "deleted"
    path = record.root / policy.RECEIPTS
    before = path.read_bytes()
    backup = tmp_path / "backup-receipts.jsonl"
    os.link(path, backup)
    if operation == "expiry":
        assert lifecycle.expire(PROJECT, now=T0) == {"status": "nothing", "removed": 0}
    else:
        result = lifecycle.delete(PROJECT, scope="task", ident=OTHER_TASK, by="person", now=T0)
        assert (result["status"], result["removed"]) == ("incomplete", 0)
    assert path.read_bytes() == backup.read_bytes() == before
    assert (record.root / "tasks" / OTHER_TASK).is_dir()


@pytest.mark.parametrize("operation", ["correct", "export"])
def test_lc4_mcp_inspection_lock_error_keeps_the_envelope(monkeypatch, operation):
    from g6.mcp import workflow

    monkeypatch.setattr(workflow, "_project", lambda repo: PROJECT)
    monkeypatch.setattr(lifecycle, "expire", lambda project: None)
    monkeypatch.setattr(workflow, "_self_changes", lambda repo: [])
    def busy(*args, **kwargs):
        raise TimeoutError("private file name")
    monkeypatch.setattr(lifecycle, "apply_corrections" if operation == "correct" else "export", busy)
    reply = getattr(workflow, operation)("unused")
    assert reply["result"]["status"] == "incomplete"
    assert "is open or in use elsewhere" in json.dumps(reply)
    assert "private file name" not in json.dumps(reply)
    if operation == "export":
        # follow-up 2 repair 1 (2026-12-02): reply reworded (ruling R1-1)
        assert "Ask again in a moment." in json.dumps(reply)


@pytest.mark.parametrize("name,kind", [(policy.DECISIONS, "decisions"), (policy.FEEDBACK, "feedback")])
@pytest.mark.parametrize("partial_failure", [False, True])
def test_lc4_expiry_keeps_the_chain_lock_through_removal(monkeypatch, name, kind, partial_failure):
    from contextlib import contextmanager
    from types import SimpleNamespace
    from g6.harness.workflow import _store

    path, held, removals = Path("unused") / name, [], []
    record = SimpleNamespace(root=path.parent)
    @contextmanager
    def locked(target):
        assert not held
        held.append(target)
        try:
            yield
        finally:
            held.pop()
    def ledger(chain):
        assert held == [path]
        return SimpleNamespace(entries=lambda: [{"body": {"at": "2020-01-01T00:00:00Z"}}]), False
    def remove(paths):
        assert held == [path]
        assert path.with_name(path.name + policy.LOCK) not in paths
        removals.append(paths)
        if partial_failure:
            raise lifecycle._RemovalFailed(1)
        return 1
    # LEAD NOTE (w4c fu5, 2026-12-10): presence is now probed by lstat through g6.core.fs_probe; the same
    # predicate moves to that seam (L1). Outcome assertions unchanged.
    real_exists = lifecycle._fs_probe.exists
    monkeypatch.setattr(lifecycle._fs_probe, "exists", lambda p: True if p == path else real_exists(p))
    monkeypatch.setattr(lifecycle, "_safe_tasks", lambda record: ())
    monkeypatch.setattr(lifecycle, "_locked", locked)
    monkeypatch.setattr(_store, "_locked", locked)
    monkeypatch.setattr(_store.Chain, "_ledger", ledger)
    monkeypatch.setattr(lifecycle, "_remove", remove)
    assert lifecycle._expire_chain_files(record, name, kind, T0) == 1
    assert len(removals) == 1 and held == []


@pytest.mark.parametrize("blocked", ["body", "part"])
def test_expiry_keeps_session_events_exactly_while_their_run_body_stays(monkeypatch, blocked):
    """RV-F2 / M14: a busy body retains its session; a busy sidecar alone does not."""
    from contextlib import nullcontext
    from types import SimpleNamespace
    from tests.workflow.w5_contract_fixture import sample

    root = Path("unused")
    run = "b" * 32
    observed = event(run, "hook_observed", data=sample("hook_observed"))
    session = observed.data["session_id"]
    runs = root / "tasks" / TASK / "runs"
    body = runs / (run + policy.RUN_SUFFIX)
    part = body.with_name(body.name + policy.PART)
    index = root / policy.SESSIONS / (session + policy.SESSION_SUFFIX)
    usage = index.with_name(session + policy.SESSION_ACCOUNTING)
    files = {body: b"run", part: b"stage", index: b"index", usage: b"accounting"}
    record = SimpleNamespace(root=root, tasks=lambda: (TASK,), events=lambda **kw: [observed],
                             annotations=lambda task: (),
                             run_chain=lambda *args: SimpleNamespace(path=body, _ledger=lambda: (
                                 SimpleNamespace(entries=lambda: [{"body": observed.to_body()}]), False)),
                             annotation_chain=lambda task: SimpleNamespace(exists=lambda: False))
    monkeypatch.setattr(lifecycle, "ProjectRecord", lambda project: record)
    monkeypatch.setattr(lifecycle, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(lifecycle, "_safe_tasks", lambda record: (TASK,))
    monkeypatch.setattr(lifecycle, "_through_link", lambda *args: False)
    monkeypatch.setattr(lifecycle, "_run_files", lambda *args: (body, part))
    monkeypatch.setattr(lifecycle, "_session_paths", lambda record: [(session, index)])
    monkeypatch.setattr(lifecycle, "_prune", lambda record: None)
    monkeypatch.setattr(lifecycle, "plain", lambda path: path in files)
    # LEAD NOTE (w4c fu5, 2026-12-10): presence and folder checks are now lstat probes through g6.core.fs_probe;
    # the same files membership and root/runs predicates move to that seam (L2). Outcome assertions unchanged.
    monkeypatch.setattr(lifecycle._fs_probe, "exists", lambda path: path in files)
    monkeypatch.setattr(lifecycle._fs_probe, "is_dir", lambda path, **kw: path in (root, runs))
    monkeypatch.setattr(Path, "glob", lambda path, pattern: [body] if path == runs else [])
    # LEAD NOTE (w4c fu5 ln3): the run listing moved from glob to iterdir (repair 2); same predicate.
    monkeypatch.setattr(Path, "iterdir", lambda path: iter([body] if path == runs else []))
    real_stat = Path.stat
    monkeypatch.setattr(Path, "stat", lambda path, *args, **kw: SimpleNamespace(
                            st_mtime=T0.timestamp(), st_mtime_ns=int(T0.timestamp()) * 1_000_000_000)
                        if path == index or path == usage else real_stat(path, *args, **kw))
    monkeypatch.setattr(Path, "lstat", lambda path: SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=0))
    monkeypatch.setattr(Path, "read_bytes", lambda path: files[path])
    monkeypatch.setattr(lifecycle, "write_whole", lambda path, text: files.__setitem__(path, text.encode()))

    def unlink(path):
        if path == (body if blocked == "body" else part):
            raise PermissionError("fixture file is in use")
        del files[path]
    monkeypatch.setattr(Path, "unlink", unlink)

    reply = lifecycle.expire(PROJECT, now=T0 + timedelta(days=181))
    assert (body in files) is (blocked == "body")
    assert (index in files, usage in files) == ((True, True) if blocked == "body" else (False, False))
    assert reply["removed"] == (0 if blocked == "body" else 3)
    if blocked == "body":
        assert files[index] == b"index" and files[usage] == b"accounting"
        assert reply["status"] == "nothing"
        # LEAD NOTE (w4c fu5 ln4): positive proof that the run was listed and its body's removal refused: expiry
        # names that run file, not the runs folder.
        assert reply.get("unknown") == 1 and reply.get("warnings") == [{
            "code": "G6_E_WORKFLOW_RECORD_UNREADABLE",
            "message": "Part of expiry is unknown; the unreadable part was skipped.",
            "next_step": "Check access to the workflow record and retry expiry.",
            "part": {"name": "run file", "root": "workflow record", "path": f"tasks/{TASK}/runs/{body.name}"}}]
    else:
        assert reply["receipt"]["reason"] == "expired" and reply["receipt"]["removed"] == 3


@pytest.mark.parametrize("operation", ["correct", "export"])
@pytest.mark.parametrize("error", [OSError, lifecycle._RemovalFailed])
def test_inspection_cleanup_failure_does_not_escape_after_corrections(monkeypatch, operation, error):
    from contextlib import nullcontext
    from types import SimpleNamespace

    root, applied, written = Path("unused"), [], []
    target = event("b" * 32, "loop_round", data={"round": 1})
    record = SimpleNamespace(root=root, project=PROJECT, events=lambda **kw: [target],
                             annotations=lambda task, **kw: (),  # ADAPTED: accept the projection's retention clock.
                             annotation_chain=lambda task: SimpleNamespace(path=root / "annotations.jsonl"),
                             annotate=lambda note: applied.append(note) or True)
    monkeypatch.setattr(lifecycle, "ProjectRecord", lambda project: record)
    monkeypatch.setattr(lifecycle, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(lifecycle, "plain", lambda path: True)
    monkeypatch.setattr(lifecycle, "admit", lambda path: None)
    # LEAD NOTE (w4c fu5, 2026-12-10): presence is now probed through g6.core.fs_probe (L3). Asserts unchanged.
    monkeypatch.setattr(lifecycle._fs_probe, "exists", lambda path: True)
    monkeypatch.setattr(lifecycle, "_safe_tasks", lambda record: ())
    monkeypatch.setattr(lifecycle, "receipts", lambda project: ())
    monkeypatch.setattr(lifecycle, "write_whole", lambda path, text: written.append(path))
    monkeypatch.setattr(lifecycle, "_read_corrections", lambda path: ([{
        "action": "annotate", "target": target.event_id, "note": "a note", "by": "P"}], []))

    def drop(record, now=None):
        if now is None:
            raise error(0)
        return 0
    monkeypatch.setattr(lifecycle, "_drop_export", drop)

    if operation == "correct":
        reply = lifecycle.apply_corrections(PROJECT)
        assert len(applied) == 1 and reply["status"] == "applied" and reply["applied"] == 1
        assert len(reply["problems"]) == 1
        assert "expiry or the next export" in reply["problems"][0]
    else:
        assert lifecycle.export(PROJECT) == root / policy.INSPECTION
        assert written == [root / policy.INSPECTION, root / policy.RECORD_MD]


@pytest.mark.parametrize("boundary", ["head_failure", "head_stop", "body_failure", "body_stop", "last_stop",
                                    "part_unlink_failure", "part_unlink_stop", "stage_append_failure", "stage_append_stop"])
def test_kept_chain_interruption_never_loses_other_entries(monkeypatch, boundary):
    """Real ledger hashes, injected storage operations; no pytest temporary directory is needed."""
    from contextlib import nullcontext
    from g6.harness.workflow import _store
    from g6.core.ledger import ChainLedger
    class Stop(BaseException):
        pass
    path = Path("unused") / "feedback.jsonl"
    chain = _store.Chain(path, head=True)
    part = path.with_name(path.name + policy.PART)
    files = {}
    failed = []
    original_read = Path.read_text
    def ledger(target, **kwargs):
        result = ChainLedger()
        for entry in files.get(str(target), []):
            result.append(entry["kind"], entry["id"], entry["body"])
        append = result.append
        def write(kind, ident, body):
            if target == part and boundary.startswith("stage_append") and not failed:
                failed.append(True)
                raise OSError if boundary.endswith("failure") else Stop
            result._path = None
            append(kind, ident, body)
            files[str(target)] = result.entries()
            result._path = target
        result.append = write
        # The production recovery uses the backing path to know which body it read.
        result._path = target
        return result
    initial = ChainLedger()
    rows = [("opt", "keep", {"choice": "out"}), ("x", "gone", {"task": TASK}),
            ("x", "other", {"task": OTHER_TASK})]
    if boundary == "last_stop":
        rows = [rows[0], rows[2], rows[1]]
    for row in rows:
        initial.append(*row)
    files[str(path)] = initial.entries()
    files[str(chain.head)] = initial.head() + "\n"
    if boundary.startswith("part_unlink"):
        files[str(part)] = initial.entries()[:1]
    monkeypatch.setattr(_store, "ChainLedger", ledger)
    monkeypatch.setattr(_store, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(_store, "plain", lambda path: str(path) in files)
    # LEAD NOTE (w4c fu5, 2026-12-10): the store's name and temp-name presence is now an lstat probe bound in
    # _store as named_exists; the same predicate moves to that seam (L4). Outcome assertions unchanged.
    exists = _store.named_exists
    monkeypatch.setattr(_store, "named_exists", lambda p: str(p) in files if str(p).startswith("unused") else exists(p))
    monkeypatch.setattr(Path, "read_text", lambda p, **kw: files[str(p)] if str(p) in files else original_read(p, **kw))
    def unlink(p):
        if p == part and boundary.startswith("part_unlink") and not failed:
            failed.append(True)
            raise OSError if boundary.endswith("failure") else Stop
        files.pop(str(p))
    monkeypatch.setattr(Path, "unlink", unlink)
    def head(p, text):
        if boundary == "head_failure" and not failed:
            failed.append(True)
            raise OSError
        files[str(p)] = text
        if boundary == "head_stop" and not failed:
            failed.append(True)
            raise Stop
    def move(source, target):
        if boundary != "head_failure" and not failed:
            failed.append(True)
            raise OSError if boundary == "body_failure" else Stop
        files[str(target)] = files.pop(str(source))
    monkeypatch.setattr(_store, "_replace", head)
    monkeypatch.setattr(os, "replace", move)
    with pytest.raises(OSError if boundary.endswith("failure") else Stop):
        chain.keep(lifecycle._unbound("task", TASK))
    after = chain.entries()
    assert [e["id"] for e in after] in ([e["id"] for e in initial.entries()], ["keep", "other"])
    # A second request completes any staged move before it writes or removes more.
    chain.keep(lifecycle._unbound("task", TASK))
    assert [e["id"] for e in chain.entries()] == ["keep", "other"]
    assert chain.append("x", "later", {"task": OTHER_TASK})
    assert [e["id"] for e in chain.entries()] == ["keep", "other", "later"]


@pytest.mark.parametrize("damage", ["index_folder", "lock_folder"])
def test_project_deletion_removes_session_directory_damage(home, damage):
    from g6.harness.workflow import session_store
    record = rec.ProjectRecord(PROJECT)
    started(record)
    session = "a" * 64
    index = session_store.session_path(record, session)
    index.parent.mkdir(parents=True, exist_ok=True)
    if damage == "index_folder":
        index.mkdir()
        (index / "inside").write_bytes(b"held data")
    else:
        index.write_text(json.dumps(dict(schema="workflow_session_v1", session_id=session,
                                        next_seq=0, current_task=TASK, closed=False)))
        index.with_name(index.name + policy.LOCK).mkdir()
    assert lifecycle.delete(PROJECT, scope="project", by="P")["status"] == "deleted"
    assert {p.name for p in record.root.iterdir()} <= {policy.RECEIPTS, policy.RECEIPTS + policy.LOCK}


@pytest.mark.parametrize("failed", [False, True, "normal_stop"])
def test_preserving_scrub_and_failed_stage_leave_the_existing_part(monkeypatch, failed):
    import io
    from types import SimpleNamespace
    from g6.harness.workflow import _store
    path = Path("unused") / ("a" * 64 + ".json")
    part = path.with_name(path.name + policy.PART)
    files = {str(path): b"before"}
    if failed != "normal_stop":
        files[str(part)] = b"unreadable existing part"
    opened, clocks = [], {}
    class Stop(BaseException):
        pass
    # LEAD NOTE (w4c fu5, 2026-12-10): presence is now an lstat probe bound in _store and session_store as
    # named_exists; the same predicate moves to both seams (L5a, L5b). Seamfix: the lifecycle copy (L5c) was
    # dropped (no lifecycle probe is reached here); L5b fakes the legacy peer present and the [False] branch
    # now asserts its discard.
    from g6.harness.workflow import session_store as _session_store
    def unused_exists(original):
        return lambda p: str(p) in files if str(p).startswith("unused") else original(p)
    original_read, original_stat = Path.read_bytes, Path.stat
    original_mkdir, original_unlink = Path.mkdir, Path.unlink
    monkeypatch.setattr(_store, "named_exists", unused_exists(_store.named_exists))
    monkeypatch.setattr(_session_store, "named_exists", unused_exists(_session_store.named_exists))
    monkeypatch.setattr(lifecycle, "plain", lambda p: str(p) in files)
    monkeypatch.setattr(Path, "read_bytes", lambda p: files[str(p)] if str(p).startswith("unused") else original_read(p))
    monkeypatch.setattr(Path, "stat", lambda p, *a, **kw: SimpleNamespace(
                            st_mtime=T0.timestamp(), st_mtime_ns=int(T0.timestamp()) * 1_000_000_000 + 100)
                        if str(p).startswith("unused") else original_stat(p, *a, **kw))
    monkeypatch.setattr(Path, "mkdir", lambda p, *a, **kw: None if str(p).startswith("unused")
                        else original_mkdir(p, *a, **kw))
    monkeypatch.setattr(Path, "unlink", lambda p, *a, **kw: files.pop(str(p)) if str(p).startswith("unused")
                        else original_unlink(p, *a, **kw))
    # LEAD NOTE (fu4 repair 1 completion): the publication's clock is found by listing the session folder.
    from g6.harness.workflow import session_store
    original_iterdir = Path.iterdir
    monkeypatch.setattr(Path, "iterdir", lambda p: [Path(key) for key in sorted(files) if Path(key).parent == p]
                        if str(p).startswith("unused") else original_iterdir(p))
    monkeypatch.setattr(session_store, "plain", lambda p: str(p) in files)
    def create(p, *args):
        opened.append(str(p))
        files[str(p)] = b""
        return 9
    class Handle(io.BytesIO):
        def fileno(self):
            return 9
        def close(self):
            if self.closed:
                return
            files[opened[-1]] = self.getvalue()
            super().close()
    monkeypatch.setattr(os, "open", create)
    monkeypatch.setattr(os, "fdopen", lambda *args: Handle())
    monkeypatch.setattr(os, "fsync", lambda *args: None)
    monkeypatch.setattr(os, "utime", lambda p, *, ns: clocks.__setitem__(str(p), ns[1]))
    def move(source, target):
        if failed is True:
            raise OSError
        if failed == "normal_stop":
            assert clocks.get(str(source)) == int(T0.timestamp()) * 1_000_000_000 + 100
        files[str(target)] = files.pop(str(source))
        if failed == "normal_stop":
            raise Stop  # The file is already moved: no later utime can rescue its clock.
    monkeypatch.setattr(os, "replace", move)
    if failed == "normal_stop":
        with pytest.raises(Stop):
            lifecycle._change_session_files([path], [(path, "after")])
        assert files[str(path)] == b"after"
    elif failed:
        with pytest.raises(OSError):
            _store._replace_bytes(path, b"after", preserve_part=True)
    else:
        # LEAD NOTE (fu4, one atomic session state): a retained session's scrub now publishes its single
        # <session>.state.json; the unreadable legacy part beside it must still be left exactly as it was.
        state = path.with_name("a" * 64 + policy.SESSION_STATE)
        files[str(state)] = b"before"
        lifecycle._change_session_files([state], [(state, "after")])
        assert files[str(state)] == b"after"
        assert str(path) not in files  # LEAD NOTE (w4c fu5 seamfix): the legacy peer is discarded (L5b)
    if failed != "normal_stop":
        assert files[str(part)] == b"unreadable existing part"
    assert not (set(opened) & set(files))


def test_strip_counts_a_whole_removed_file_without_counting_its_entries_twice(monkeypatch):
    """Real absence, not a seam: chain.path does not exist, so _strip's presence probe answers False."""
    from types import SimpleNamespace
    path = Path("unused") / policy.FEEDBACK
    chain = SimpleNamespace(path=path, keep=lambda predicate: 2)
    # LEAD NOTE (w4c fu5 seamfix): chain.path is really absent, so _strip's fs_probe.exists answers False
    # unaided; the redundant presence patch (L6) was dropped. Outcome assertions unchanged.
    assert lifecycle._strip("task", TASK, [(policy.FEEDBACK, chain)]) == (0, 1, [])


def test_incomplete_mcp_deletion_reports_progress_and_remaining_work(monkeypatch):
    # D-1: the reply must carry the lifecycle's truthful unfinished wording, keeping its result codes.
    import asyncio
    from contextlib import nullcontext
    from g6.mcp import consent, consent_transport, workflow
    result = {"status": "incomplete", "removed": 2,
              "why": "Removed 2 record files or bound entries; session files and the receipt remain unfinished."}
    async def accepted(*args):
        return "accept", {"confirm": "delete", "name": "person"}, None
    monkeypatch.setattr(workflow, "_project", lambda repo: PROJECT)
    monkeypatch.setattr(consent, "elicit", accepted)
    monkeypatch.setattr(consent_transport, "consent_form", nullcontext)
    monkeypatch.setattr(lifecycle, "delete", lambda *args, **kwargs: result)
    monkeypatch.setattr(workflow, "_reply", lambda project, operation, value, words, guidance: (value, words))
    value, words = asyncio.run(workflow.delete("synthetic", None, scope="project"))
    assert value is result and words == result["why"]


def _folder(home) -> Path:
    return home / "workflow" / PROJECT


def _two_runs(home) -> tuple[rec.ProjectRecord, str, str]:
    record = rec.ProjectRecord(PROJECT)
    first = started(record, "session-a")
    for number in (1, 2, 3):
        record.append(event(first, "loop_round", str(number), seconds=10 * number, data={"round": number}))
    record.append(event(first, "loop_ended", seconds=40, data={"ending": "clean"}))
    second = started(record, "session-b", seconds=100)
    record.append(event(second, "loop_round", "1", seconds=110, data={"round": 1}))
    return record, first, second


def _corrections(home, rows, *, raw: bytes | None = None) -> Path:
    path = _folder(home) / "corrections.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw if raw is not None else json.dumps(
        {"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": rows}, indent=1).encode())
    return path


def _snapshot(home) -> dict:
    return {str(p.relative_to(home)): p.read_bytes() for p in sorted(home.rglob("*"))
            if p.is_file() and not p.name.endswith(".lock")}


def test_export_writes_inspection_json_without_a_model_or_network(home):
    _two_runs(home)
    path = lifecycle.export(PROJECT, now=T0 + timedelta(hours=1))
    assert path == (_folder(home) / "inspection.json").resolve() and path.is_file()
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not list(_folder(home).glob("*.part"))
    names = {node.module if isinstance(node, ast.ImportFrom) else alias.name
             for node in ast.walk(ast.parse(Path(lifecycle.__file__).read_text(encoding="utf-8")))
             if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
    assert not {n for n in names if n and n.split(".")[0] in {"socket", "urllib", "http", "httpx", "requests",
                                                              "anthropic", "openai"}}
    assert not {n for n in names if n and (n.startswith("g6.core.llm") or n.startswith("g6.core.host_models"))}


def test_export_lists_runs_rounds_and_rework_with_observed_and_derived_entries_apart(home):
    record, first, second = _two_runs(home)
    target = record.events(run=first)[2].event_id
    _corrections(home, [{"target": target, "action": "annotate", "note": "this round was a retry", "by": "A person"}])
    assert lifecycle.apply_corrections(PROJECT, now=T0 + timedelta(hours=1))["applied"] == 1
    shown = json.loads(lifecycle.export(PROJECT, now=T0 + timedelta(hours=2)).read_text(encoding="utf-8"))
    assert shown["schema"] == lifecycle.INSPECTION_SCHEMA and shown["policy_version"] == policy.POLICY_VERSION
    assert shown["project"] == PROJECT and shown["expires_at"] > shown["written_at"]
    (task,) = shown["tasks"]
    assert task["task"] == TASK and [run["run"] for run in task["runs"]] == [first, second]
    one = task["runs"][0]
    assert one["rounds"] == 3 and one["rework_rounds"] == 2 and task["runs"][1]["rework_rounds"] == 0
    assert [e["kind"] for e in one["observed"]] == ["run_started", "loop_round", "loop_round", "loop_round", "loop_ended"]
    assert [e.get("repeat", False) for e in one["observed"]] == [False, False, True, True, False]
    assert {e["provenance"] for e in one["observed"]} == {"host_observed"}
    (note,) = one["derived"]
    assert note["provenance"] == "attributed_label" and note["kind"] == "annotation" and note["data"]["target"] == target
    assert all("provenance" in e and "at" in e and "event_id" in e for run in task["runs"] for e in run["observed"])


def test_correction_appends_and_never_overwrites_a_host_event(home):
    record, first, _ = _two_runs(home)
    before = {p: b for p, b in _snapshot(home).items() if "runs" in p}
    target = record.events(run=first)[1]
    _corrections(home, [{"target": target.event_id, "action": "annotate", "note": "wrong count", "by": "A person"}])
    result = lifecycle.apply_corrections(PROJECT, now=T0 + timedelta(hours=1))
    assert result["status"] == "applied" and result["applied"] == 1 and result["problems"] == []
    assert {p: b for p, b in _snapshot(home).items() if "runs" in p} == before      # run chains byte-identical
    assert rec.ProjectRecord(PROJECT).events(run=first)[1] == target
    (note,) = rec.ProjectRecord(PROJECT).annotations(TASK)
    assert note.provenance == "attributed_label" and note.data == {"target": target.event_id, "note": "wrong count",
                                                                   "by": "A person"}
    again = lifecycle.apply_corrections(PROJECT, now=T0 + timedelta(hours=2))        # the same file, read twice
    assert again["applied"] == 0 and again["already"] == 1
    assert len(rec.ProjectRecord(PROJECT).annotations(TASK)) == 1


def test_supersession_keeps_the_superseded_event_readable(home):
    record, first, _ = _two_runs(home)
    target = record.events(run=first)[4]
    _corrections(home, [{"target": target.event_id, "action": "supersede", "note": "it ended contested", "by": "P"}])
    assert lifecycle.apply_corrections(PROJECT, now=T0 + timedelta(hours=1))["applied"] == 1
    assert target in rec.ProjectRecord(PROJECT).events(run=first)
    shown = json.loads(lifecycle.export(PROJECT, now=T0 + timedelta(hours=2)).read_text(encoding="utf-8"))
    run = shown["tasks"][0]["runs"][0]
    old = next(e for e in run["observed"] if e["event_id"] == target.event_id)
    assert old["data"] == {"ending": "clean"} and old["superseded_by"] == run["derived"][0]["event_id"]
    assert run["derived"][0]["kind"] == "supersession"


def _bad_files(target: str) -> dict[str, tuple[bytes, str]]:
    row = {"target": target, "action": "annotate", "note": MARK, "by": "P"}
    good = json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [row]}, indent=1)
    return {
        "bad json": (good.replace('"action"', '"action" oops').encode(), "line 6"),
        "half saved": (good[: len(good) // 2].encode(), "line "),
        "crlf bad json": (good.replace('"action"', '"action" oops').replace("\n", "\r\n").encode(), "line 6"),
        "bom bad json": (b"\xef\xbb\xbf" + good.replace('"by"', 'by').encode(), "line "),
        "not utf-8": (good.encode("utf-16"), "UTF-8"),
        "too large": (json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [row] * 20000}).encode(),
                      "too large"),
        "wrong schema": (good.replace("corrections.v1", "corrections.v9").encode(), "schema"),
        "not a list": (json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": row}).encode(), "list"),
        "unknown action": (good.replace("annotate", "erase").encode(), "entry 1"),
        "unknown target": (good.replace(target, "f" * 64).encode(), "entry 1"),
        "extra field": (good.replace('"by"', '"path": "x", "by"').encode(), "entry 1"),
        "long note": (good.replace(MARK, MARK * 20).encode(), "entry 1"),
        "no name": (good.replace('"by": "P"', '"by": " "').encode(), "entry 1"),
        "second entry bad": (json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
            row, {**row, "action": "erase"}]}).encode(), "entry 2"),
    }


@pytest.mark.parametrize("case", sorted(_bad_files("0" * 64)))
def test_invalid_corrections_file_changes_nothing_and_names_the_line(home, case):
    record, first, _ = _two_runs(home)
    raw, names = _bad_files(record.events(run=first)[1].event_id)[case]
    assert case != "too large" or len(raw) > 2_000_000
    _corrections(home, None, raw=raw)
    before = _snapshot(home)
    result = lifecycle.apply_corrections(PROJECT, now=T0 + timedelta(hours=1))
    assert result["status"] == "refused" and result["applied"] == 0 and result["problems"]
    assert any(names in problem for problem in result["problems"]), result["problems"]
    assert MARK not in json.dumps(result) and "oops" not in json.dumps(result)     # the file is never echoed
    assert _snapshot(home) == before and rec.ProjectRecord(PROJECT).annotations(TASK) == ()


def test_valid_corrections_with_a_bom_and_crlf_are_applied(home):
    record, first, _ = _two_runs(home)
    row = {"target": record.events(run=first)[1].event_id, "action": "annotate", "note": "ok", "by": "P"}
    text = json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [row]}, indent=1).replace("\n", "\r\n")
    _corrections(home, None, raw=b"\xef\xbb\xbf" + text.encode())
    assert lifecycle.apply_corrections(PROJECT, now=T0 + timedelta(hours=1))["applied"] == 1


def test_no_corrections_file_is_not_an_error(home):
    assert lifecycle.apply_corrections(PROJECT)["status"] == "absent"
    assert not home.exists()


def test_delete_run_removes_its_file_and_its_export_and_leaves_a_receipt_with_only_receipt_fields(home):
    record, first, second = _two_runs(home)
    lifecycle.export(PROJECT, now=T0 + timedelta(hours=1))
    result = lifecycle.delete(PROJECT, scope="run", ident=first, by="A person", now=T0 + timedelta(hours=2))
    assert result["status"] == "deleted" and result["removed"] >= 1
    assert rec.ProjectRecord(PROJECT).runs(TASK) == (second,)
    assert not (_folder(home) / "inspection.json").exists()
    assert not list(_folder(home).rglob(f"{first}*"))
    (receipt,) = lifecycle.receipts(PROJECT)
    assert tuple(receipt) == policy.RECEIPT_FIELDS and result["receipt"] == receipt
    assert receipt["scope"] == "run" and receipt["reason"] == "deletion_requested"
    text = json.dumps(receipt)
    assert first not in text and TASK not in text and "A person" not in text and str(home) not in text


def test_delete_task_and_project_leave_nothing_but_the_receipt(home):
    record, first, second = _two_runs(home)
    other = started(record, "session-c", task=OTHER_TASK, seconds=200)
    target = record.events(run=first)[1].event_id
    _corrections(home, [{"target": target, "action": "annotate", "note": MARK, "by": "P"}])
    lifecycle.apply_corrections(PROJECT, now=T0 + timedelta(hours=1))
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="P", now=T0 + timedelta(hours=2))["status"] == "deleted"
    assert rec.ProjectRecord(PROJECT).tasks() == (OTHER_TASK,) and rec.ProjectRecord(PROJECT).runs(OTHER_TASK) == (other,)
    assert not (_folder(home) / "tasks" / TASK).exists()
    assert lifecycle.delete(PROJECT, scope="project", by="P", now=T0 + timedelta(hours=3))["status"] == "deleted"
    left = sorted(p.name for p in _folder(home).rglob("*") if p.is_file() and not p.name.endswith(".lock"))
    assert left == ["receipts.jsonl"]
    assert MARK.encode() not in (_folder(home) / "receipts.jsonl").read_bytes()
    assert [r["scope"] for r in lifecycle.receipts(PROJECT)] == ["task", "project"]


def test_delete_refuses_what_it_cannot_name(home):
    _two_runs(home)
    before = _snapshot(home)
    for kwargs in ({"scope": "everything", "by": "P"}, {"scope": "run", "ident": "f" * 32, "by": "P"},
                   {"scope": "run", "ident": "../x", "by": "P"}, {"scope": "task", "ident": "f" * 64, "by": "P"},
                   {"scope": "task", "ident": TASK, "by": "  "}, {"scope": "project", "ident": "x", "by": "P"}):
        result = lifecycle.delete(PROJECT, now=T0, **kwargs)
        assert result["status"] == "refused" and result["removed"] == 0, kwargs
    assert _snapshot(home) == before


def test_delete_does_not_touch_reviews_questions_or_consent_ledger(home):
    _two_runs(home)
    kept = {}
    for name in ("reviews/job.json", f"questions/{TASK}.jsonl", "cloud_consent/events.jsonl", "loop/session/state.json",
                 f"workflow/{'e' * 64}/receipts.jsonl"):
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("kept", encoding="utf-8")
        kept[name] = path
    lifecycle.delete(PROJECT, scope="project", by="P", now=T0)
    assert all(path.read_text(encoding="utf-8") == "kept" for path in kept.values())


def test_expire_removes_only_records_past_retention(home):
    record, first, second = _two_runs(home)
    days = policy.RETENTION_DAYS["events"]
    assert days == 180
    early = lifecycle.expire(PROJECT, now=T0 + timedelta(days=days - 1))
    assert early["removed"] == 0 and rec.ProjectRecord(PROJECT).runs(TASK) == (first, second)
    fresh = started(record, "session-late", days=days)                      # a run with recent activity stays
    late = lifecycle.expire(PROJECT, now=T0 + timedelta(days=days + 1))
    assert late["removed"] >= 2 and rec.ProjectRecord(PROJECT).runs(TASK) == (fresh,)
    assert [r["reason"] for r in lifecycle.receipts(PROJECT)] == ["expired"]
    assert tuple(lifecycle.receipts(PROJECT)[0]) == policy.RECEIPT_FIELDS


def test_expire_removes_old_annotations_and_old_receipts(home):
    record, first, _ = _two_runs(home)
    _corrections(home, [{"target": record.events(run=first)[1].event_id, "action": "annotate", "note": "n", "by": "P"}])
    lifecycle.apply_corrections(PROJECT, now=T0)
    lifecycle.expire(PROJECT, now=T0 + timedelta(days=181))
    assert not (_folder(home) / "tasks" / TASK).exists()
    assert len(lifecycle.receipts(PROJECT)) == 1
    lifecycle.expire(PROJECT, now=T0 + timedelta(days=181 + policy.RETENTION_DAYS["receipts"] + 1))
    assert lifecycle.receipts(PROJECT) == ()


def test_expired_export_is_removed_at_next_use(home):
    _two_runs(home)
    path = lifecycle.export(PROJECT, now=T0)
    lifecycle.apply_corrections(PROJECT, now=T0 + timedelta(days=policy.RETENTION_DAYS["exports"] - 1))
    assert path.exists()
    lifecycle.apply_corrections(PROJECT, now=T0 + timedelta(days=policy.RETENTION_DAYS["exports"] + 1))
    assert not path.exists()
    path.write_text("{not an export", encoding="utf-8")          # an export G6 cannot date is not kept
    lifecycle.expire(PROJECT, now=T0)
    assert not path.exists()


def test_unreadable_record_is_reported_not_exported_as_empty(home):
    record, first, _ = _two_runs(home)
    run_file = _folder(home) / "tasks" / TASK / "runs" / f"{first}.jsonl"
    run_file.write_bytes(run_file.read_bytes()[:-30])
    with pytest.raises(rec.RecordUnreadable):
        lifecycle.export(PROJECT, now=T0)
    assert not (_folder(home) / "inspection.json").exists()
    assert lifecycle.delete(PROJECT, scope="run", ident=first, by="P", now=T0)["status"] == "deleted"   # still removable
    assert lifecycle.export(PROJECT, now=T0).is_file()
