# Review 1 of W4a (the session frame). Review tests only: each finding has one failing test and a passing control.
import dataclasses
import hashlib
import importlib
import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

H, J, K = "a" * 64, "b" * 64, "c" * 64
TREE = Path(__file__).resolve().parents[2]
STORED = ("written", "duplicate")


def sf():
    return importlib.import_module("g6.harness.session_frame")


@pytest.fixture
def home(tmp_path, monkeypatch):
    root = tmp_path / "home"
    monkeypatch.setenv("G6_HOME", str(root))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.delenv("G6_PROTECTED_MONITOR", raising=False)
    monkeypatch.delenv("G6_LEARNING", raising=False)
    return root


def bind(host="HOST-ONE", task="TASK-ONE", phase="repair"):
    # LEAD NOTE 2026-11-30 (R-D13, D-13): a frame is given its attachments at binding; without them it takes no
    # snapshot and writes no protected event, so the nodes that scan bind with the empty declaration.
    frame = sf().bind(host, TREE, task, "base", client="codex", phase=phase, attachments=())
    assert frame is not None, "fixture: the real workflow binding failed"
    return frame


def stored(frame, kind=None):
    events = [e for e in frame.boundary.record.events() if "w_version" in e.data]
    return [e for e in events if kind is None or e.kind == kind]


def manifest(content=J, scope=H):
    from g6.harness.protected_inventory import ManifestEntry, ProtectedManifest
    return ProtectedManifest(scope, (ManifestEntry("g6/pinned.py", 0o100644, 4, content),), "complete")


def scans(monkeypatch, value):
    monkeypatch.setattr(sf().Frame, "_scan", lambda self: value)


# ---------------------------------------------------------------------------------------------------------------
# F1. A finish is written for a start that the record did not store.
# ---------------------------------------------------------------------------------------------------------------
def _fail_first_append(monkeypatch, kind):
    from g6.harness.workflow import record as rec
    real, failed = rec.ProjectRecord.append, []

    def flaky(self, event):
        if event.kind == kind and not failed:
            failed.append(event.event_id)
            raise OSError("simulated disk failure")
        return real(self, event)

    monkeypatch.setattr(rec.ProjectRecord, "append", flaky)
    return failed


def test_f1_control_entry_has_one_start_and_one_matching_finish(home):
    frame = bind()
    with frame.entry("stop", H, J) as observed:
        pass
    starts, finishes = stored(frame, "entry_started"), stored(frame, "entry_finished")
    assert len(starts) == len(finishes) == 1
    assert finishes[0].data["start_event"] == starts[0].event_id == observed.start.event_id


def test_f1_no_finish_for_a_start_that_was_not_stored(home, monkeypatch):
    frame = bind()
    failed = _fail_first_append(monkeypatch, "entry_started")
    with frame.entry("stop", H, J) as observed:
        pass
    assert failed, "fixture: the start's append was not reached"
    assert observed.start.status == "missing"
    starts = {e.event_id for e in stored(frame, "entry_started")}
    assert starts == set(), "fixture: the start was stored after all"
    dangling = [e.data["start_event"] for e in stored(frame, "entry_finished") if e.data["start_event"] not in starts]
    assert dangling == [], "an entry_finished names a start_event that is not in the record"


# ---------------------------------------------------------------------------------------------------------------
# F2. An operator stop (ExecutionInterrupted, stopped=True) is recorded as a budget timeout.
# ---------------------------------------------------------------------------------------------------------------
def test_f2_control_keyboard_interrupt_is_cancelled_and_timeout_is_timeout(home):
    frame = bind()
    with pytest.raises(KeyboardInterrupt):
        with frame.entry("stop", H, J) as first:
            raise KeyboardInterrupt
    with pytest.raises(TimeoutError):
        with frame.entry("stop", H, J) as second:
            raise TimeoutError("late")
    assert (first.status, first.code) == ("cancelled", "stopped")
    assert (second.status, second.code) == ("timeout", "budget")


def test_f2_operator_stop_is_cancelled_not_a_budget_timeout(home):
    from g6.core.component_process import ExecutionInterrupted
    frame = bind()
    error = ExecutionInterrupted("an operator stop", stopped=True)
    with pytest.raises(ExecutionInterrupted) as caught:
        with frame.entry("stop", H, J) as observed:
            raise error
    assert caught.value is error
    finish = stored(frame, "entry_finished")[-1]
    assert (finish.data["status"], finish.data["code"]) == ("cancelled", "stopped")
    assert (observed.status, observed.code) == ("cancelled", "stopped")


# ---------------------------------------------------------------------------------------------------------------
# F3. A protected breach is forgotten by the next prompt of the same host session when its task text differs.
# ---------------------------------------------------------------------------------------------------------------
def _breach(monkeypatch, task):
    before = manifest()
    scans(monkeypatch, before)
    frame = bind(task=task)
    assert frame.snapshot("before").snapshot.status == "written"
    assert frame.learning_allowed() is True, "fixture: learning was never allowed"
    changed = manifest(content=K)
    scans(monkeypatch, changed)
    seen = frame.snapshot("after")
    assert seen.breach is not None and seen.breach.status == "written"
    assert seen.difference.kinds == ("bytes",)
    assert frame.learning_allowed() is False
    return frame


def test_f3_control_another_hook_of_the_same_task_stays_held(home, monkeypatch):
    first = _breach(monkeypatch, "TASK-A")
    again = bind(task="TASK-A")
    assert again.boundary.run == first.boundary.run
    again.snapshot("before")
    assert again.learning_allowed() is False


def test_f3_control_deleting_the_saved_manifest_does_not_clear_the_hold(home, monkeypatch):
    first = _breach(monkeypatch, "TASK-A")
    first._state_path().unlink()
    again = bind(task="TASK-A")
    again.snapshot("before")
    assert again.learning_allowed() is False


def test_f3_breach_is_not_cleared_by_a_hook_of_the_same_session_with_other_task_text(home, monkeypatch):
    first = _breach(monkeypatch, "TASK-A")
    other = bind(task="TASK-B")                       # the same host session id, the next prompt
    assert other.session_id == first.session_id
    other.snapshot("before")
    assert other.learning_allowed() is False, "the session's observed breach no longer holds learning"


# ---------------------------------------------------------------------------------------------------------------
# F4. A breach that the record holds is returned as no breach when the saved manifest cannot be replaced.
# ---------------------------------------------------------------------------------------------------------------
def _changed_after(monkeypatch, obstruct):
    scans(monkeypatch, manifest())
    frame = bind()
    assert frame.snapshot("before").snapshot.status == "written"
    if obstruct:
        path = frame._state_path()
        path.with_name(path.name + ".part").mkdir()   # the atomic write's own temporary name is taken
    scans(monkeypatch, manifest(content=K))
    return frame, frame.snapshot("after")


def test_f4_control_breach_is_returned_when_the_manifest_is_saved(home, monkeypatch):
    frame, seen = _changed_after(monkeypatch, obstruct=False)
    assert len(stored(frame, "protected_breach")) == 1
    assert seen.breach is not None and seen.breach.event_id == stored(frame, "protected_breach")[0].event_id
    assert seen.difference.kinds == ("bytes",) and seen.snapshot.status == "written"


def test_f4_breach_in_the_record_is_returned_when_the_manifest_cannot_be_saved(home, monkeypatch):
    frame, seen = _changed_after(monkeypatch, obstruct=True)
    breaches = stored(frame, "protected_breach")
    assert len(breaches) == 1, "fixture: the breach did not reach the record"
    assert frame.learning_allowed() is False          # the hold itself is kept
    assert seen.difference is not None and seen.difference.kinds == ("bytes",), "the drift is not returned"
    assert seen.breach is not None and seen.breach.event_id == breaches[0].event_id
    assert seen.snapshot.status in STORED, "a stored snapshot is returned as missing"


# ---------------------------------------------------------------------------------------------------------------
# F5. Replaying a hook inside the frame's own entry is not a duplicate.
# ---------------------------------------------------------------------------------------------------------------
HOOK = {"event": "stop", "occurrence_id": H, "stop_hook_active": False}


def test_f5_control_replay_outside_an_entry_is_a_duplicate(home):
    assert bind().hook(HOOK).status == "written"
    assert bind().hook(HOOK).status == "duplicate"
    assert len(stored(bind(), "hook_observed")) == 1


def test_f5_replay_inside_an_entry_is_a_duplicate(home):
    # LEAD NOTE 2026-11-30 (R-F5, D-5): the host's occurrence id is given to the entry, which derives its invocation
    # id from it; an entry given none keeps a fresh id, and a hook inside it is then a new event.
    with (first := bind()).entry("stop", H, J, occurrence_id=H) as began:
        one = first.hook(HOOK)
    with (retry := bind()).entry("stop", H, J, occurrence_id=H) as again:   # delivered again, in a new process
        two = retry.hook(HOOK)
    assert (began.start.status, again.start.status) == ("written", "duplicate")
    assert len(stored(retry, "entry_started")) == len(stored(retry, "entry_finished")) == 1
    assert one.status == "written"
    assert len(stored(retry, "hook_observed")) == 1   # it is not stored twice
    assert two.status == "duplicate", (two.status, two.missing)


# ---------------------------------------------------------------------------------------------------------------
# F6. Two hooks of one session at once, on two tasks, write session_open twice.
# ---------------------------------------------------------------------------------------------------------------
def test_f6_control_sequential_opens_write_one_session_open(home):
    a, b = bind(task="TASK-A"), bind(task="TASK-B")
    assert a.boundary.run != b.boundary.run and a.session_id == b.session_id
    assert (a.open().status, b.open().status) == ("written", "duplicate")
    assert len(stored(a, "session_open")) == 1


def test_f6_interleaved_opens_write_one_session_open(home, monkeypatch):
    # LEAD NOTE 2026-11-30 (R-F6, D-6, D-17): each hook records itself before it opens the session, as the attaching
    # part does. The open is written to the run of the session's first stored event under one event id, so the
    # writer's own retry rule makes the second a duplicate. Two opens with nothing stored are the stated Limit.
    a, b = bind(task="TASK-A"), bind(task="TASK-B")
    assert a.hook("prompt").status == b.hook("prompt").status == "written"
    seen_by_a = [e for e in a._events() if e.run == a.boundary.run]   # a has read the record: its own hook ...
    assert b.open().status == "written"               # ... b opens the session ...
    monkeypatch.setattr(a, "_events", lambda: seen_by_a)
    assert a.open().status == "duplicate"             # ... and a goes on from what it read
    opened = stored(b, "session_open")
    assert len(opened) == 1, "one session holds two session_open events"
    assert opened[0].run == a.boundary.run            # the run of the session's first stored event


# ---------------------------------------------------------------------------------------------------------------
# F7. open/close/bind_state read every run of every task of the project: one damaged run elsewhere stops them.
# ---------------------------------------------------------------------------------------------------------------
def _damage_another_task(frame):
    runs = frame.boundary.record.root / "tasks" / K / "runs"
    runs.mkdir(parents=True)
    (runs / ("d" * 32 + ".jsonl")).write_bytes(b"this is not a chain\n")


def test_f7_control_the_writer_is_unaffected_by_another_tasks_damaged_run(home):
    frame = bind()
    _damage_another_task(frame)
    assert frame.hook("stop").status == "written"
    with frame.entry("stop", H, J) as observed:
        pass
    assert observed.start.status == observed.finish.status == "written"


def test_f7_session_open_is_written_beside_another_tasks_damaged_run(home):
    frame = bind()
    _damage_another_task(frame)
    assert frame.open().status == "written"
    assert frame.bind_state(H, J, H, "new").status == "written"


# ---------------------------------------------------------------------------------------------------------------
# F8. A close inside an entry leaves that entry's start with no finish.
# ---------------------------------------------------------------------------------------------------------------
def test_f8_control_close_after_the_entry_keeps_the_pair(home):
    frame = bind()
    frame.open()
    with frame.entry("stop", H, J) as observed:
        pass
    assert frame.close().status == "written"
    assert observed.finish.status == "written"
    assert len(stored(frame, "entry_started")) == len(stored(frame, "entry_finished")) == 1


def test_f8_close_inside_an_entry_keeps_the_pair(home):
    frame = bind()
    frame.open()
    with frame.entry("stop", H, J) as observed:
        # LEAD NOTE 2026-11-30 (R-F8, D-10): a close while an entry of this frame is active is refused and writes
        # nothing, so the entry keeps its finish; the session is closed after the entry.
        assert frame.close().status == "missing"
    assert len(stored(frame, "entry_started")) == 1
    assert observed.finish.status == "written", (observed.finish.status, observed.finish.missing)
    assert frame.close().status == "written"


# ---------------------------------------------------------------------------------------------------------------
# F9. A review opened inside a review gets a second meter with fresh ceilings.
# ---------------------------------------------------------------------------------------------------------------
def _count_meters(monkeypatch):
    module, made = sf(), []
    original = module.SharedBudget

    def counted(*args, **kwargs):
        made.append(original(*args, **kwargs))
        return made[-1]

    monkeypatch.setattr(module, "SharedBudget", counted)
    return made


def test_f9_control_one_review_opens_one_meter(home, monkeypatch):
    made, frame = _count_meters(monkeypatch), bind()
    with frame.open_review("stop", H) as review:
        with review.budget.stage(minimum_seconds=0) as stage:
            assert stage is review.budget
    assert made == [review.budget]


def test_f9_review_inside_a_review_does_not_open_a_second_meter(home, monkeypatch):
    made, frame = _count_meters(monkeypatch), bind()
    with frame.open_review("stop", H) as outer:
        with frame.open_review("mcp", H) as inner:
            pass
    assert inner.budget is outer.budget and len(made) == 1, f"{len(made)} meters inside one review"


# ---------------------------------------------------------------------------------------------------------------
# F10. A budget refusal that escapes an entry is recorded as an internal error.
# ---------------------------------------------------------------------------------------------------------------
def test_f10_budget_refusal_is_recorded_with_the_budget_code(home):
    from g6.harness.shared_budget import BudgetRefused
    frame = bind()
    with pytest.raises(BudgetRefused):
        with frame.entry("tool_review_patch", H, J) as observed:
            with frame.open_review("mcp", H) as review:
                for _ in range(review.budget.ceilings.requests + 1):
                    review.budget.reserve_request()   # the eleventh is refused by the meter
    assert stored(frame, "limit_reached"), "fixture: the meter recorded no refusal"
    assert observed.code == "budget", (observed.status, observed.code)


# ---------------------------------------------------------------------------------------------------------------
# F11. An interrupt while the start is written leaves a stale invocation id in the context.
# ---------------------------------------------------------------------------------------------------------------
def test_f11_control_invocation_is_cleared_after_an_interrupted_body(home):
    frame = bind()
    with pytest.raises(KeyboardInterrupt):
        with frame.entry("stop", H, J):
            raise KeyboardInterrupt
    assert frame.boundary.invocation_id is None


def test_f11_invocation_is_cleared_when_the_start_write_is_interrupted(home, monkeypatch):
    module, frame = sf(), bind()
    real = module.typed_writer.append_typed

    def interrupted(record, task, run, kind, **kw):
        if kind == "entry_started":
            raise KeyboardInterrupt
        return real(record, task, run, kind, **kw)

    monkeypatch.setattr(module.typed_writer, "append_typed", interrupted)
    with pytest.raises(KeyboardInterrupt):
        with frame.entry("stop", H, J):
            pass
    assert frame.boundary.invocation_id is None, "a later event would carry the abandoned entry's invocation id"


# ---------------------------------------------------------------------------------------------------------------
# Checks expected to pass (reported as "checked and found sound").
# ---------------------------------------------------------------------------------------------------------------
def test_ok_no_marker_in_any_stored_byte(home, tmp_path, monkeypatch):
    module, marker = sf(), "UNIQUE_PRIVATE_MARKER_w4a"
    repo = tmp_path / marker
    repo.mkdir()
    from g6.workforce import repo_tests
    monkeypatch.setattr(repo_tests, "checked_repo", lambda path: Path(path))
    scans(monkeypatch, manifest())
    # LEAD NOTE 2026-11-30 (R-D13, D-13): as in bind().
    frame = module.bind(marker, repo, marker, marker, client=marker, phase="repair", attachments=())
    assert frame is not None
    frame.open()
    frame.hook({"event": "stop", "text": marker, "path": str(repo), "cwd": str(repo), marker: marker})
    with pytest.raises(RuntimeError):
        with frame.entry("tool_other", H, J):
            with frame.open_review("mcp", H, cell_inputs={"task": marker}):
                frame.snapshot("before")
                frame.learning_allowed()
                frame.bind_state(H, J, H, "new")
                raise RuntimeError(marker)
    frame.snapshot("after")
    frame.close()
    kinds = {e.kind for e in stored(frame)}
    assert {"session_open", "hook_observed", "entry_started", "entry_finished", "state_bound", "session_close",
            "protected_snapshot", "budget_snapshot"} <= kinds
    files = [p for p in home.rglob("*") if p.is_file()]
    assert len(files) >= 3
    for path in files:
        assert marker not in str(path.relative_to(home)), path
        raw = path.read_bytes()
        assert marker.encode() not in raw and marker.encode("utf-16-le") not in raw, path.name
    for event in stored(frame):
        from g6.harness.workflow import typed_schema
        assert typed_schema.validate(event.kind, event.data) == ()


def test_ok_nothing_raises_and_nothing_is_written_with_the_record_off(home, monkeypatch):
    scans(monkeypatch, manifest())
    frame = bind()
    before = sorted((str(p), p.stat().st_size) for p in home.rglob("*") if p.is_file() and not p.name.endswith(".lock"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    assert sf().bind("HOST-TWO", TREE, "TASK-ONE", "base", client="codex", phase="repair") is None
    assert frame.hook("stop").status == "off"
    assert frame.open().status == "off" and frame.close().status == "off"
    assert frame.bind_state(H, J, H, "new").status == "off"
    with frame.entry("stop", H, J) as observed:
        with frame.open_review("stop", H) as review:
            assert review.invoked is None
    # LEAD NOTE 2026-11-30 (R-F1, D-1): a finish is written only for a start the record stored; with the record off
    # the start answers "off" and the finish is the frame's missing result.
    assert (observed.start.status, observed.finish.status) == ("off", "missing")
    assert frame.snapshot("before").snapshot.status in ("off", "missing")
    assert frame.learning_allowed() is False
    after = sorted((str(p), p.stat().st_size) for p in home.rglob("*") if p.is_file() and not p.name.endswith(".lock"))
    assert after == before


def _use_everything(frame):
    result = {"outcome": "supported_within_scope"}
    with frame.entry("stop", H, J) as observed:
        frame.hook(HOOK)
        frame.open()
        frame.bind_state(H, J, H, "new")
        with frame.open_review("stop", H) as review:
            with review.budget.stage(minimum_seconds=0):
                returned = result
        frame.snapshot("before")
        allowed = frame.learning_allowed()
        frame.close()
    assert returned is result
    return observed, allowed


def test_ok_nothing_raises_when_the_record_folder_is_gone(home, monkeypatch):
    import shutil
    scans(monkeypatch, manifest())
    frame = bind()
    shutil.rmtree(frame.boundary.record.root)
    observed, allowed = _use_everything(frame)
    assert observed.start.status == "missing" and allowed is False
    assert stored(frame) == []


def test_ok_nothing_raises_when_the_run_file_is_a_folder(home, monkeypatch):
    scans(monkeypatch, manifest())
    frame = bind()
    chain = frame.boundary.record.run_chain(frame.boundary.task, frame.boundary.run).path
    chain.unlink()
    chain.mkdir()
    observed, allowed = _use_everything(frame)
    assert observed.start.status == "missing" and observed.finish.status == "missing" and allowed is False


def test_ok_nothing_raises_when_the_registry_refuses_every_field(home):
    frame = bind()
    assert frame.hook({"event": "not-an-event"}).status == "missing"
    assert frame.hook(object()).status == "missing"
    assert frame.open(settings_sha256="prose").status == "missing"
    assert frame.bind_state("x", object(), None, "bogus").status == "missing"
    assert frame.close(end="bogus", trustworthy_end=True).status == "missing"
    with frame.entry("session_end", "x", "y") as observed:
        observed.status = "prose"
    assert observed.start.status == observed.finish.status == "missing"
    assert stored(frame) == []


def test_f4_one_drift_is_recorded_once_while_the_manifest_cannot_be_saved(home, monkeypatch):
    frame, _ = _changed_after(monkeypatch, obstruct=True)
    assert len(stored(frame, "protected_breach")) == 1, "fixture: the breach did not reach the record"
    frame.learning_allowed()
    frame.learning_allowed()                          # the bytes have not changed again
    assert len(stored(frame, "protected_breach")) == 1, "the same drift is written again by every later call"


@pytest.mark.skipif(os.name != "nt", reason="Windows refuses to replace a file another handle has open")
def test_f4_windows_a_concurrent_reader_of_the_manifest_does_not_lose_the_observation(home, monkeypatch):
    scans(monkeypatch, manifest())
    frame = bind()
    assert frame.snapshot("before").snapshot.status == "written"
    assert frame.learning_allowed() is True
    with frame._state_path().open("rb"):              # another hook reading it, opened exactly as _restore opens it
        seen = frame.snapshot("after")
    assert len(stored(frame, "protected_snapshot")) == 3, "fixture: the after snapshot did not reach the record"
    later = frame.learning_allowed()                  # the reader is gone and nothing changed
    assert (seen.snapshot.status, later) == ("written", True), "a stored snapshot reads as missing; the frame stays held"


# ---------------------------------------------------------------------------------------------------------------
# F12. The saved manifest is read and replaced through a linked session folder.
# ---------------------------------------------------------------------------------------------------------------
@pytest.mark.skipif(os.name != "nt", reason="a junction is the Windows folder link")
def test_f12_session_folder_reached_through_a_junction_holds_learning(home, monkeypatch):
    import _winapi
    scans(monkeypatch, manifest())
    frame = bind()
    assert frame.snapshot("before").snapshot.status == "written"
    assert frame.learning_allowed() is True           # control: the plain folder allows it
    folder = frame._state_path().parent
    moved = home / "elsewhere-inside-home"
    folder.rename(moved)
    _winapi.CreateJunction(str(moved), str(folder))
    try:
        linked = bind()
        allowed = linked.learning_allowed()
        # LEAD NOTE 2026-11-30 (R-F12, D-8): the place below a linked session folder is refused outright, so
        # _state_path raises PathRefused (a ValueError) there; a refused place is not a place through the link.
        try:
            used = linked._state_path()
        except ValueError:
            used = None
    finally:
        os.rmdir(folder)                              # removes the junction itself, never its target
    through_link = used is not None and used.parent == moved
    assert (allowed, through_link) == (False, False), "learning is allowed on a manifest read through a folder link"


def test_ok_saved_manifest_with_a_second_name_holds_learning(home, monkeypatch):
    scans(monkeypatch, manifest())
    frame = bind()
    frame.snapshot("before")
    assert frame.learning_allowed() is True
    path = frame._state_path()
    os.link(path, path.with_name("second-name.json"))
    assert bind().learning_allowed() is False


def test_ok_saved_manifest_of_another_session_holds_learning(home, monkeypatch):
    scans(monkeypatch, manifest())
    one, two = bind(host="HOST-ONE"), bind(host="HOST-TWO")
    one.snapshot("before")
    assert one.learning_allowed() is True
    assert two.learning_allowed() is False            # no baseline of its own
    target = two._state_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(one._state_path().read_bytes())
    assert bind(host="HOST-TWO").learning_allowed() is False


def test_ok_learning_is_held_without_baseline_partial_or_switches(home, monkeypatch):
    scans(monkeypatch, manifest())
    frame = bind()
    assert frame.learning_allowed() is False          # no before snapshot yet
    frame.snapshot("before")
    assert frame.learning_allowed() is True
    for name in ("G6_LEARNING", "G6_PROTECTED_MONITOR"):
        monkeypatch.setenv(name, "off")
        assert frame.learning_allowed() is False
        monkeypatch.delenv(name)
    scans(monkeypatch, dataclasses.replace(manifest(), status="partial"))
    assert frame.learning_allowed() is False


def test_ok_unconfigured_attachments_force_a_partial_scan(home, monkeypatch):
    # LEAD NOTE 2026-11-30 (R-D13, D-13): an unconfigured frame is not an observation. It scans nothing, answers a
    # missing result, holds learning and writes no protected event. The name is kept so the node id is stable.
    scanned = []
    monkeypatch.setattr(sf().Frame, "_scan", lambda self: scanned.append(1))
    frame = sf().bind("HOST-ONE", TREE, "TASK-ONE", "base", client="codex", phase="repair")
    assert frame is not None and frame.attachments is None
    # LEAD NOTE 2026-11-30 (SD-5e): an unconfigured frame scans nothing and writes no snapshot; it only holds.
    seen = frame.snapshot("before")
    assert seen.snapshot.status == "missing"
    assert stored(frame, "protected_snapshot") == []
    assert frame.learning_allowed() is False
    assert scanned == [] and not stored(frame, "protected_snapshot") and not stored(frame, "protected_breach")


def test_ok_identity_comes_from_the_host_id_only(home):
    a, b, c = bind(host="HOST-ONE"), bind(host="HOST-ONE", phase="sentinel"), bind(host="HOST-TWO")
    assert a.session_id == hashlib.sha256(b"HOST-ONE").hexdigest() == b.session_id != c.session_id
    assert a.boundary.run == b.boundary.run != c.boundary.run
    first = a.boundary.record.events(task=a.boundary.task, run=a.boundary.run)[0]
    assert first.data["origin_kind"] == "tool_calls"
    assert first.data["origin_sha256"] == hashlib.sha256(("coding:" + a.session_id).encode()).hexdigest()
    module = sf()
    for bad in ("", None, 7, b"HOST-ONE", ["HOST-ONE"]):
        assert module.bind(bad, TREE, "TASK-ONE", "base", client="codex", phase="repair") is None
    assert module.bind("HOST-ONE", TREE, "TASK-ONE", "base", client="codex", phase="prose") is None


def test_ok_concurrent_binds_of_one_session_open_one_run(home):
    runs, errors = [], []

    def one():
        try:
            runs.append(bind().boundary.run)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=one) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == [] and len(runs) == 8 and len(set(runs)) == 1
    record = bind().boundary.record
    assert len(record.runs(bind().boundary.task)) == 1


def test_ok_context_variable_does_not_leak(home):
    module, frame, other = sf(), bind(), bind(host="HOST-TWO")
    seen = {}
    assert module.current() is None
    with pytest.raises(RuntimeError):
        with module.use(frame):
            thread = threading.Thread(target=lambda: seen.setdefault("thread", module.current()))
            thread.start()
            thread.join()
            with module.use(other):
                assert module.current() is other
            assert module.current() is frame
            with frame.entry("stop", H, J):
                inner = frame.boundary.invocation_id
                assert inner and other.boundary.invocation_id is None
            raise RuntimeError
    assert module.current() is None and seen["thread"] is None
    assert frame.boundary.invocation_id is None


def test_ok_interrupted_review_has_no_complete_end(home):
    frame = bind()
    with pytest.raises(KeyboardInterrupt):
        with frame.open_review("stop", H, cleanup_confirmed=True) as review:
            raise KeyboardInterrupt
    ends = stored(frame, "budget_snapshot")
    assert len(ends) == 2 and ends[-1].data["complete"] is False
    assert review.invoked is None and not stored(frame, "review_invoked")   # the control functions are absent
    assert review.mode == "slow" and review.budget.ceilings == sf().SLOW_REVIEW
    with pytest.raises(ValueError):
        sf().SharedBudget(sf().SLOW_REVIEW, frame.boundary, scope="session")


def test_ok_control_functions_refused_or_raising_give_slow_and_no_invocation(home, monkeypatch):
    module, frame = sf(), bind()

    # LEAD NOTE 2026-11-30 (R-W2, D-21): W2a's writers are reached through the frame's one adapter, _control, which
    # returns (mode, competence result, mode result); the stand-in replaces that adapter, not W2a's module.
    def refused(boundary, cell_inputs):
        competence = module.write(boundary, "competence_assessed",
                                  dict(scope_id=H, outside_scope=True, n=0, reason="unseen"))
        return "fast", competence, module.WriteResult("missing", missing=("internal_error",))

    monkeypatch.setattr(module, "_control", refused)
    with frame.open_review("stop", H) as review:
        pass
    assert review.mode == "slow" and review.invoked is None and not stored(frame, "review_invoked")
    assert review.budget.ceilings == module.SLOW_REVIEW


# ---------------------------------------------------------------------------------------------------------------
# Rules whose single-line mutation survives tests/harness/test_session_frame.py (F13). These pass on this commit.
# ---------------------------------------------------------------------------------------------------------------
def _control(monkeypatch, competence_status="written", mode="fast"):
    module = sf()

    # LEAD NOTE 2026-11-30 (R-W2, D-21): as above. The stand-in writes both facts whatever the competence status, so
    # the rule "an unstored competence fact selects nothing" is the frame's own.
    def control(boundary, cell_inputs):
        result = module.write(boundary, "competence_assessed", dict(scope_id=H, outside_scope=True, n=0, reason="unseen"))
        selected = module.write(boundary, "mode_selected", dict(
            mode=mode, router_kind="cold_rule", risk="unknown", novelty="unknown", competence_event=result.event_id,
            choice_reason="fallback"))
        return mode, dataclasses.replace(result, status=competence_status), selected

    monkeypatch.setattr(module, "_control", control)


def test_gap_m07_unstored_competence_cannot_select_fast(home, monkeypatch):
    module, frame = sf(), bind()
    _control(monkeypatch)
    with frame.open_review("stop", H) as fast:
        pass
    assert fast.mode == "fast" and fast.budget.ceilings == module.FAST_REVIEW and fast.invoked.status == "written"
    _control(monkeypatch, competence_status="missing")
    with frame.open_review("stop", H) as slow:
        pass
    assert slow.mode == "slow" and slow.budget.ceilings == module.SLOW_REVIEW and slow.invoked is None


def test_gap_m10_review_is_entered_once(home):
    review = bind().open_review("stop", H)
    with review:
        pass
    with pytest.raises(ValueError):
        review.__enter__()


def test_gap_m11_end_is_complete_only_with_confirmed_cleanup(home):
    frame = bind()
    with frame.open_review("stop", H):
        pass
    assert stored(frame, "budget_snapshot")[-1].data["complete"] is False
    with frame.open_review("stop", H, cleanup_confirmed=True):
        pass
    assert stored(frame, "budget_snapshot")[-1].data["complete"] is True


def test_gap_m12_no_review_invoked_on_an_unstored_budget_snapshot(home, monkeypatch):
    frame = bind()
    _control(monkeypatch)
    failed = _fail_first_append(monkeypatch, "budget_snapshot")
    with frame.open_review("stop", H) as review:
        pass
    assert failed and review.budget.writes[0].status == "missing"
    assert review.invoked is None and stored(frame, "review_invoked") == []


def test_gap_m14_each_session_opens_once(home):
    one, two = bind(host="HOST-ONE"), bind(host="HOST-TWO")
    assert (one.open().status, two.open().status, one.open().status) == ("written", "written", "duplicate")
    assert len(stored(one, "session_open")) == 2


def test_gap_m18_failed_body_is_not_finished_as_completed(home):
    from g6.core.component_process import ContainmentFailure
    frame = bind()
    with pytest.raises(RuntimeError):
        with frame.entry("stop", H, J) as plain:
            raise RuntimeError
    with pytest.raises(ContainmentFailure):
        with frame.entry("stop", H, J) as contained:
            raise ContainmentFailure
    with pytest.raises(GeneratorExit):
        with frame.entry("stop", H, J) as closed:
            raise GeneratorExit
    assert (plain.status, plain.code) == ("error", "internal")
    assert (contained.status, contained.code) == ("error", "isolation")
    assert closed.status != "completed"
    statuses = [e.data["status"] for e in stored(frame, "entry_finished")]
    assert statuses == ["error", "error", closed.status] and len(stored(frame, "entry_started")) == 3


def test_gap_m24_changed_status_is_a_new_state(home):
    frame = bind()
    first, again, resumed = (frame.bind_state(H, J, H, "new"), frame.bind_state(H, J, H, "new"),
                             frame.bind_state(H, J, H, "resumed"))
    assert (first.status, again.status, resumed.status) == ("written", "duplicate", "written")
    states = stored(frame, "state_bound")
    assert [s.data["step_index"] for s in states] == [0, 1] and states[1].data["parent_state_event"] == first.event_id


def test_gap_m26_m28_close_is_written_once_with_an_unknown_end(home):
    frame = bind()
    frame.open()
    first = frame.close(end="normal", inventories_complete=True, meter_complete=True)
    again = frame.close(end="normal", trustworthy_end=True, inventories_complete=True, meter_complete=True)
    assert (first.status, again.status) == ("written", "duplicate") and again.event_id == first.event_id
    closes = stored(frame, "session_close")
    assert len(closes) == 1 and closes[0].data["end"] == "unknown"
    assert closes[0].data["inventories_complete"] is False and closes[0].data["meter_complete"] is False
    assert not {"sequence_gap", "count_mismatch", "storage_limit"} & set(closes[0].missing)
    with frame.entry("stop", H, J) as later:          # a resumed session after its close
        pass
    assert later.start.missing == ("session_closed",) and len(stored(frame, "entry_started")) == 0


def test_gap_m33_baseline_cannot_be_replaced_by_deleting_the_saved_manifest(home, monkeypatch):
    scans(monkeypatch, manifest())
    frame = bind()
    frame.snapshot("before")
    assert frame.learning_allowed() is True
    frame._state_path().unlink()
    scans(monkeypatch, manifest(content=K))           # changed before any after snapshot saw it
    again = bind()
    again.snapshot("before")
    assert again.learning_allowed() is False


def test_gap_m34_hold_survives_restored_bytes_and_a_restart(home, monkeypatch):
    _breach(monkeypatch, "TASK-A")
    scans(monkeypatch, manifest())                    # the bytes are put back
    bind(task="TASK-A").snapshot("after")
    assert bind(task="TASK-A").learning_allowed() is False


def test_gap_m38_first_before_stays_the_baseline(home, monkeypatch):
    scans(monkeypatch, dataclasses.replace(manifest(), status="partial"))
    frame = bind()
    frame.snapshot("before")
    scans(monkeypatch, manifest())
    frame.snapshot("before")
    assert frame.learning_allowed() is False


def test_gap_m43_unstored_baseline_holds_learning(home, monkeypatch):
    scans(monkeypatch, manifest())
    frame = bind()
    failed = _fail_first_append(monkeypatch, "protected_snapshot")
    assert frame.snapshot("before").snapshot.status == "missing" and failed
    assert frame.snapshot("before").snapshot.status == "written"
    assert frame.learning_allowed() is False


def test_ok_close_counts_hold_across_two_runs_of_one_session(home):
    a, b = bind(task="TASK-A"), bind(task="TASK-B")
    a.open()
    for frame in (a, b):
        with frame.entry("stop", H, J):
            frame.hook("stop")
    closed = b.close(end="normal", trustworthy_end=True, inventories_complete=True, meter_complete=True)
    assert closed.status == "written"
    assert not {"sequence_gap", "count_mismatch", "storage_limit"} & set(closed.missing)
    data = stored(b, "session_close")[0].data
    assert (data["entry_count"], data["event_count"], data["end"]) == (2, 8, "normal")
    assert sorted(e.data["seq"] for e in stored(b)) == list(range(8))


def test_ok_retry_after_a_failed_start_opens_one_run(home, monkeypatch):
    failed = _fail_first_append(monkeypatch, "run_started")
    assert sf().bind("HOST-ONE", TREE, "TASK-ONE", "base", client="codex", phase="repair") is None and failed
    frame = bind()
    assert bind().boundary.run == frame.boundary.run
    assert len(frame.boundary.record.runs(frame.boundary.task)) == 1


def test_ok_concurrent_hooks_of_one_run_open_once_and_pair_every_entry(home):
    bind()
    errors, finished = [], []

    def one():
        try:
            frame = bind()
            frame.open()
            with frame.entry("stop", H, J) as observed:
                frame.hook("stop")                    # no occurrence id: each is a new turn
            finished.append(observed)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=one) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    frame = bind()
    assert errors == [] and len(finished) == 6
    assert all(o.start.status == o.finish.status == "written" for o in finished)
    assert len(stored(frame, "session_open")) == 1 and len(stored(frame, "hook_observed")) == 6
    starts = {e.event_id: e.data["invocation_id"] for e in stored(frame, "entry_started")}
    pairs = [(e.data["start_event"], e.data["invocation_id"]) for e in stored(frame, "entry_finished")]
    assert len(starts) == 6 == len(set(starts.values())) and sorted(pairs) == sorted(starts.items())
    seqs = sorted(e.data["seq"] for e in stored(frame))
    assert seqs == list(range(len(seqs)))
