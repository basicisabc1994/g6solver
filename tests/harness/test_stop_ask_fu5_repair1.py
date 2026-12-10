# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Approved fu5 transitions: lock ownership, durable replies and additive gate notes.

Each T node observes real Stop state and spend; fault seams only select an event.
Removing the production lock assertion, merge retry or report preservation breaks
the corresponding Q6, T17 or T13 check.
"""
import ast
import contextlib
import inspect
import json
from pathlib import Path

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt, session_frame
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_control_review import ARTIFACT, TASK, assessed, rig  # noqa: F401
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink, suspended  # noqa: F401
from tests.harness.test_stop_ask_fu4_repair1 import ordinary, unspent
from tests.harness.test_stop_ask_fu4_repair2 import spent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
REPORT = "Review report: check failed; review_code remains in the report."


@pytest.fixture(autouse=True)
def unmount():
    yield
    qt.mount(None)


def run(folder):
    return loop.advance(folder, TASK, "HEAD", folder)


def files(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}


def assert_step(step, code="", *, report=None):
    assert step.action == loop.STOP and step.code == code
    if report is not None:
        assert step.text == report or step.note == report
    if code:
        assert "retry" in (step.note + step.gate).lower()


@pytest.mark.parametrize("site", ["mkdir", "settle", "lock"])
def test_T1_unlocked_exception_changes_nothing(tmp_path, monkeypatch, site):
    ordinary(tmp_path, monkeypatch)
    control._save(tmp_path, {"used": 1, "status": "consumed"})
    before = files(tmp_path)

    def fail(*a, **kw):
        raise OSError("pre-lock sharing violation")

    @contextlib.contextmanager
    def lock(*a):
        fail()
        yield

    with monkeypatch.context() as cut:
        cut.setattr(loop, "settle", fail if site == "settle" else lambda: None)
        if site == "lock":
            cut.setattr(loop, "_held", lock)
        if site == "mkdir":
            cut.setattr(Path, "mkdir", fail)
        for _ in range(3):
            step = run(tmp_path)
            assert_step(step, "stop_step_error")
            assert "not persisted" in step.note
        assert files(tmp_path) == before
    assert_step(run(tmp_path), report="report")


def test_T2_workspace_refused_is_wait(tmp_path, monkeypatch):
    ordinary(tmp_path, monkeypatch)

    def busy():
        raise loop.WorkspaceRefused("busy")

    monkeypatch.setattr(loop, "settle", busy)
    step = run(tmp_path)
    assert (step.action, step.text, step.code) == (loop.WAIT, loop.ALREADY_RUNNING, loop.BUSY)
    assert files(tmp_path) == {}


def test_T3_unread_preserves_control_and_only_counts_read_retry(tmp_path, monkeypatch):
    ordinary(tmp_path, monkeypatch)
    control._save(tmp_path, {"used": 1, "status": "consumed"})
    before = (tmp_path / control.STATE).read_bytes()
    real = qt._evidence_bytes

    def unread(path):
        if path.name == control.STATE:
            raise OSError("read failed")
        return real(path)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_evidence_bytes", unread)
        for _ in range(4):
            assert_step(run(tmp_path), control.RECOVERY_UNKNOWN)
    assert (tmp_path / control.STATE).read_bytes() == before
    assert json.loads((tmp_path / control.READ_RETRY).read_bytes())["recovery_failures"] == 3


@pytest.mark.parametrize("data", [b"{", b'{"pending":"bad"}', b" " * (qt.MAX_EVIDENCE_BYTES + 1)])
def test_T4_corrupt_bytes_are_preserved(tmp_path, monkeypatch, data):
    ordinary(tmp_path, monkeypatch)
    (tmp_path / control.STATE).write_bytes(data)
    assert_step(run(tmp_path), control.RECOVERY_REFUSED)
    assert (tmp_path / control.STATE).read_bytes() == data


def test_T5_refused_with_evidence_is_sticky(tmp_path, monkeypatch):
    ordinary(tmp_path, monkeypatch)
    control._save(tmp_path, {"used": 1, "status": control.RECOVERY_REFUSED})
    (tmp_path / (qt.SLOTS + ".state")).write_text('{"generation":0,"mid_write":false}')
    before = files(tmp_path)
    assert_step(run(tmp_path), control.RECOVERY_REFUSED)
    assert all(files(tmp_path)[k] == v for k, v in before.items())


def test_T6_success_reconciles_unknown_without_spending(tmp_path, attributed_sink, monkeypatch):
    ordinary(tmp_path, monkeypatch)
    control._save(tmp_path, {"used": 0, "status": control.RECOVERY_UNKNOWN, "recovery_failures": 2,
                             "cleanup_error": control.RECOVERY_UNKNOWN, "pending": True})
    assert_step(run(tmp_path), report="report")
    state = control._load(tmp_path)
    assert state["status"] == "reconciled" and state["recovery_failures"] == 0
    assert state["pending"] is False
    assert not state.get("cleanup_error")
    unspent(tmp_path, attributed_sink[1])


def test_T7_definitive_evidence_refuses_without_spend(tmp_path, attributed_sink, monkeypatch):
    ordinary(tmp_path, monkeypatch)
    (tmp_path / (qt.SLOTS + ".intent")).write_bytes(b"null")
    assert_step(run(tmp_path), control.RECOVERY_REFUSED, report="report")
    assert control._load(tmp_path)["status"] == control.RECOVERY_REFUSED
    unspent(tmp_path, attributed_sink[1])


@pytest.mark.parametrize("fault", ["lock", "primary"])
def test_T8_unowned_transient_never_exhausts(tmp_path, attributed_sink, monkeypatch, fault):
    ordinary(tmp_path, monkeypatch)
    evidence = tmp_path / (qt.SLOTS + ".state")
    evidence.write_bytes(b'{"generation":0,"mid_write":false}')
    before = evidence.read_bytes()
    real = qt.owned_by

    def inventory(action, *args):
        held = real(action, *args)
        if action == "inventory":
            held["primary_error"] = True
        return held

    @contextlib.contextmanager
    def busy():
        raise qt.RecoveryUnknown("busy")
        yield

    with monkeypatch.context() as cut:
        cut.setattr(qt, "recovery_lock", busy) if fault == "lock" else cut.setattr(qt, "owned_by", inventory)
        for _ in range(4):
            assert_step(run(tmp_path), control.RECOVERY_UNKNOWN)
        assert control._load(tmp_path).get("recovery_failures", 0) == 0
        assert evidence.read_bytes() == before
    assert_step(run(tmp_path))
    unspent(tmp_path, attributed_sink[1])


def test_T9_only_owned_recovery_faults_exhaust(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    suspended(tmp_path, boundary, monkeypatch)
    qt._START_BOUNDARIES[tmp_path / qt.SLOTS] = boundary
    ordinary(tmp_path, monkeypatch)
    real = boundary.write

    def missing(kind, data, **kw):
        return WriteResult("missing") if kind == "question_dispatch_cancelled" else real(kind, data, **kw)

    monkeypatch.setattr(boundary, "write", missing)
    for count in range(1, 4):
        assert_step(run(tmp_path), control.RECOVERY_UNKNOWN if count < 3 else control.RECOVERY_REFUSED)
        assert control._load(tmp_path)["recovery_failures"] == count
    unspent(tmp_path, rows)


def test_T9_inventory_admission_failure_exhausts_without_spending(tmp_path, attributed_sink, monkeypatch):
    """A locked inventory that never admits evidence must end with a refusal."""
    ordinary(tmp_path, monkeypatch)
    real = qt.owned_by

    def unread(action, *args):
        if action == "inventory":
            raise OSError("inventory unavailable")
        return real(action, *args)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "owned_by", unread)
        codes = [run(tmp_path).code for _ in range(4)]
    assert codes == [control.RECOVERY_UNKNOWN, control.RECOVERY_UNKNOWN,
                     control.RECOVERY_REFUSED, control.RECOVERY_REFUSED]
    assert control._load(tmp_path)["recovery_failures"] == 3
    assert not any(p.name.startswith(qt.SLOTS) for p in tmp_path.iterdir())
    unspent(tmp_path, attributed_sink[1])
    assert_step(run(tmp_path), report="report")
    assert control._load(tmp_path)["recovery_failures"] == 0


def test_T10_review_exception_is_ephemeral(tmp_path, attributed_sink, monkeypatch):
    ordinary(tmp_path, monkeypatch)

    def fail(*a):
        raise OSError("review failed")

    monkeypatch.setattr(loop, "_advance", fail)
    assert_step(run(tmp_path), "stop_step_error")
    assert not (tmp_path / control.STATE).exists()
    unspent(tmp_path, attributed_sink[1])


def test_T11_review_stages_pending_and_Q7_carries_cleanup(rig):
    control._save(rig.session, {"used": 0, "cleanup_error": control.RECOVERY_UNKNOWN})
    with session_frame.use(rig.frame), control.stopping(rig.session, ""):
        with control.reviewing("stop", rig.root, "HEAD", TASK):
            control.review_observed(assessed(), "", ARTIFACT)
        state = control._load(rig.session)
        assert state["pending"] is True and state["review_event"]
        assert state["cleanup_error"] == control.RECOVERY_UNKNOWN
        assert state["used"] == 0 and not state.get("decision_event")


def test_corrupt_derived_state_cannot_be_staged_by_a_python_observer(rig):
    rig.session.mkdir(parents=True, exist_ok=True)
    target = rig.session / control.STATE
    target.write_bytes(b"{")
    rig.observe(stop=False)
    assert target.read_bytes() == b"{"


def test_T12_pending_without_continuation_is_consumed(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    pending_stop(tmp_path, boundary, monkeypatch)
    real = loop._advance

    def review(*a):
        step = real(*a)
        state = control._load(tmp_path)
        state["calibrated"] = False
        control._store(tmp_path, state)
        return step

    monkeypatch.setattr(loop, "_advance", review)
    assert_step(run(tmp_path), report="report")
    assert control._load(tmp_path)["status"] == "consumed"
    assert spent(tmp_path, rows) == (0, 0, [("ask", 0)])


@pytest.mark.parametrize("fault", ["returned_code", "inventory"])
def test_T13_gate_keeps_report_and_decides_top_level_code(tmp_path, attributed_sink, monkeypatch, fault):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    pending_stop(tmp_path, boundary, monkeypatch)
    real = loop._advance
    armed = []

    def reviewed(*args):
        real(*args)
        state = control._load(tmp_path)
        state["action"] = state["decided"]["action"] = "defer"
        control._store(tmp_path, state)
        armed.append(True)
        return loop.Step(loop.STOP, note=REPORT, code="review_code")

    monkeypatch.setattr(loop, "_advance", reviewed)
    if fault == "returned_code":
        monkeypatch.setattr(control, "_question_recovery_refused", lambda *a: control.RECOVERY_UNKNOWN)
    else:
        real_inventory = qt.owned_by

        def inventory(action, *args):
            if armed and action == "inventory":
                raise qt.RecoveryUnknown("transient gate read")
            return real_inventory(action, *args)

        monkeypatch.setattr(qt, "owned_by", inventory)
    step = run(tmp_path)
    assert_step(step, control.RECOVERY_UNKNOWN, report=REPORT)
    assert step.gate == control._stop_note(control.RECOVERY_UNKNOWN)
    assert control._load(tmp_path)["pending"] is True
    unspent(tmp_path, rows)
    plain = loop.Step(loop.STOP, note=REPORT, code="review_code")
    assert control._gated(plain, "") == plain
    informational = control._gated(loop.Step(loop.WAIT, code="review_code"), "")
    assert informational.code == "review_code"


def test_T14_confirmed_decision_spends_once(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    pending_stop(tmp_path, boundary, monkeypatch)
    assert (run(tmp_path).action, spent(tmp_path, rows)) == (loop.CONTINUE, (1, 1, [("ask", 1)]))
    assert control._load(tmp_path)["decision_event"]


def test_T15_unconfirmed_decision_restores_spend(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    pending_stop(tmp_path, boundary, monkeypatch)
    monkeypatch.setattr(control.control_data, "write_decision", lambda *a, **kw: WriteResult("missing"))
    assert_step(run(tmp_path), control.RECOVERY_UNKNOWN, report="report")
    assert spent(tmp_path, rows) == (0, 0, [])
    assert control._load(tmp_path).get("recovery_failures", 0) == 0


def test_T16_ack_fault_keeps_committed_outcome(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    pending_stop(tmp_path, boundary, monkeypatch)
    real, failed = control._save, []

    def save(folder, state, **kw):
        if state.get("decision_event") and not failed:
            failed.append(True)
            raise RuntimeError("ack failed")
        return real(folder, state, **kw)

    monkeypatch.setattr(control, "_save", save)
    assert run(tmp_path).action == loop.CONTINUE
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])
    assert control._load(tmp_path)["cleanup_error"]


@pytest.mark.parametrize("fault", ["read", "publish", "recover"])
@pytest.mark.parametrize("status", ["consumed", control.RECOVERY_UNKNOWN])
def test_T17_owed_answer_merges_before_review_and_idempotently(
        tmp_path, attributed_sink, monkeypatch, fault, status):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("answered", b"intended fixture")))
    pending_stop(tmp_path, boundary, monkeypatch)
    real_bytes, real_publish, real_recover = qt._evidence_bytes, qt._publish_slots, qt._recover_start
    failed = []

    def fail():
        if not failed and any(r.kind == "question_received" for r in rows):
            failed.append(True)
            raise qt.RecoveryUnknown("one merge fault")

    def read(path):
        if path.name == qt.SLOTS and fault == "read":
            fail()
        return real_bytes(path)

    def publish(*a):
        if fault == "publish":
            fail()
        return real_publish(*a)

    def recover(*a):
        if fault == "recover":
            fail()
        return real_recover(*a)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_evidence_bytes", read)
        cut.setattr(qt, "_publish_slots", publish)
        cut.setattr(qt, "_recover_start", recover)
        assert run(tmp_path).action == loop.CONTINUE
    assert failed and control._load(tmp_path)["cleanup_error"]
    assert json.loads((tmp_path / (qt.SLOTS + ".state")).read_bytes()).get("owed_answer")
    state = control._load(tmp_path)
    state["status"] = status
    control._save(tmp_path, state)

    def review(*a):
        assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "changed"
        # An asking review stages after the owed checkpoint was repaid. Its
        # already-spent continuation cannot be authorized a second time.
        state = control._load(tmp_path)
        assert not state.get("cleanup_error")
        state.update(pending=True, review_event="9" * 64)
        control._STOP.get()[2].update(review_event="9" * 64, boundary=boundary)
        control._store(tmp_path, state)
        return loop.Step(loop.STOP, note=REPORT)

    monkeypatch.setattr(loop, "_advance", review)
    assert_step(run(tmp_path), report=REPORT)
    assert not control._load(tmp_path).get("cleanup_error")
    assert not qt._slot_state(tmp_path / qt.SLOTS).get("owed_answer")
    before = files(tmp_path)
    qt.merge_owed_answer(tmp_path)
    qt.merge_owed_answer(tmp_path)
    assert files(tmp_path) == before
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1), ("ask", 0)])


def test_T18_baseexception_propagates(tmp_path, monkeypatch):
    ordinary(tmp_path, monkeypatch)

    def interrupt(*a):
        raise KeyboardInterrupt()

    monkeypatch.setattr(loop, "_advance", interrupt)
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path)
    assert not (tmp_path / control.STATE).exists()


def test_T19_operator_cleared_evidence_reconciles(tmp_path, monkeypatch):
    ordinary(tmp_path, monkeypatch)
    control._save(tmp_path, {"used": 1, "pending": False, "status": control.RECOVERY_REFUSED,
                             "recovery_failures": 3})
    assert_step(run(tmp_path), report="report")
    state = control._load(tmp_path)
    assert (state["status"], state["used"], state["recovery_failures"]) == ("reconciled", 1, 0)


@pytest.mark.parametrize("payload", [{"used": 0}, b'{"used":1}', None])
def test_Q6_unlocked_store_raises_before_any_io(payload):
    with pytest.raises(RuntimeError, match="lock"):
        control._store(Path("must-not-be-created"), payload)


def test_single_writer_and_complete_transition_table():
    tree = ast.parse(inspect.getsource(control))
    writers = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)
               and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "_save"
                       for call in ast.walk(node))}
    assert writers == {"_store"}
    assert set(control.TRANSITIONS) == {f"T{n}" for n in range(1, 20)}
    for state in control.StopState:
        for row in control.TRANSITIONS.values():
            if state in row.sources:
                assert control._transition(state, row.event) == row
            else:
                with pytest.raises(RuntimeError, match="unreachable Stop transition"):
                    control._transition(state, row.event)


def test_every_production_save_has_the_session_lock(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("answered", b"inert")))
    pending_stop(tmp_path, boundary, monkeypatch)
    real = control._save

    def save(folder, state, **kw):
        assert control._HELD.get() == Path(folder)
        return real(folder, state, **kw)

    monkeypatch.setattr(control, "_save", save)
    assert run(tmp_path).action == loop.CONTINUE
    ordinary(tmp_path, monkeypatch)
    assert_step(run(tmp_path))
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])


def test_older_owed_answer_never_overwrites_newer_pending(tmp_path, attributed_sink):
    boundary, _ = attributed_sink
    qt.mount(Respondent(qt.Reply("answered", b"first"), qt.Reply("answered", b"second")))
    first = qt.dispatch(boundary, tmp_path, "first", candidate_event=H, pre_checkpoint_sha256=H)
    owner = qt._slot_state(tmp_path / qt.SLOTS)["owner"]
    second = qt.dispatch(boundary, tmp_path, "second", candidate_event=H, pre_checkpoint_sha256=H)
    state = qt._slot_state(tmp_path / qt.SLOTS)
    state["owed_answer"] = dict(answer_event=first.answer_event, pre=H, ordinal=1, owner=owner)
    qt._atomic_slot_file(tmp_path / (qt.SLOTS + ".state"), json.dumps(state).encode())
    before = (tmp_path / qt.SLOTS).read_bytes()
    qt.merge_owed_answer(tmp_path)
    qt.merge_owed_answer(tmp_path)
    assert (tmp_path / qt.SLOTS).read_bytes() == before
    assert json.loads(before)["pending"]["answer_event"] == second.answer_event
    assert not qt._slot_state(tmp_path / qt.SLOTS).get("owed_answer")


@pytest.mark.parametrize("note", [loop.ALREADY_ENDED, loop.ALREADY_READ, loop.NOTHING_CHANGED])
def test_gate_preserves_exact_markers_and_review_code_without_a_stop(note):
    review = loop.Step(loop.STOP, text=REPORT, code="review_code", note=note)
    assert control._gated(review, "") is review
    stopped = control._gated(review, control.RECOVERY_UNKNOWN)
    assert (stopped.text, stopped.note, stopped.code, stopped.gate) == (
        REPORT, note, control.RECOVERY_UNKNOWN, control._stop_note(control.RECOVERY_UNKNOWN))


@pytest.mark.parametrize("in_note", [False, True])
def test_hook_shows_report_and_gate(tmp_path, monkeypatch, in_note):
    from g6.harness import completion_hook as hook
    from g6.harness import completion_defaults
    from g6.harness.workflow import policy

    review = loop.Step(loop.STOP, note=REPORT) if in_note else loop.Step(loop.STOP, text=REPORT)
    step = control._gated(review, control.RECOVERY_UNKNOWN)
    monkeypatch.setattr(loop, "advance", lambda *a, **kw: step)
    monkeypatch.setattr(policy, "enabled", lambda: (False, "off"))
    monkeypatch.setattr(completion_defaults, "client_scope", lambda *a: contextlib.nullcontext())
    shown = hook._stop_bound({}, {"repo": str(tmp_path), "task": TASK, "base": "HEAD"}, tmp_path,
                             provider="openai:codex")
    assert shown["systemMessage"] == REPORT + "\n\n" + step.gate


def test_mcp_gate_note_is_additive_and_gate_code_wins(tmp_path, monkeypatch):
    from g6.harness import completion_hook as hook
    from g6.mcp import review_loop

    monkeypatch.setattr(hook, "folder", lambda *a: tmp_path)
    monkeypatch.setattr(review_loop, "_asked", lambda *a: {"repo": str(tmp_path), "task": TASK, "base": "HEAD"})
    monkeypatch.setattr(loop, "read_report", lambda *a: REPORT)
    review = loop.Step(loop.STOP, text=REPORT, code="review_code")
    monkeypatch.setattr(loop, "advance", lambda *a, **kw: control._gated(review, control.RECOVERY_UNKNOWN))
    result = review_loop._step(str(tmp_path), TASK, "session")
    assert result["report"] == REPORT and result["gate_note"] == control._stop_note(control.RECOVERY_UNKNOWN)
    assert result["error"].startswith("[question_recovery_unknown]")
    informational = loop.Step(loop.STOP, text=REPORT, code="review_code", gate="Recovery checked; informational.")
    monkeypatch.setattr(loop, "advance", lambda *a, **kw: informational)
    result = review_loop._step(str(tmp_path), TASK, "session")
    assert result["report"] == REPORT and result["error"].startswith("[review_code]")
    assert result["gate_note"] == informational.gate
