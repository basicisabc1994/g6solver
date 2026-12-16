# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""fu4: retryable recovery, bounded evidence, atomic Stop state and fail-closed hooks."""
import json
import os
import shutil
import threading
from pathlib import Path

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink, suspended  # noqa: F401
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

REFUSED = "question_recovery_refused"
UNKNOWN = "question_recovery_unknown"
H = "a" * 64
SUFFIXES = (".intent", ".state", ".restore.state", ".restore", "")


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "inert", candidate_event=H, pre_checkpoint_sha256=H)


def ordinary(folder, monkeypatch):
    monkeypatch.setattr(loop, "settle", lambda: None)
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))


def unspent(folder, rows):
    assert control._load(folder).get("used", 0) == 0
    assert loop._load(folder).get("check_repairs", 0) == 0
    assert not [row for row in rows if row.kind == "control_decision"]


@pytest.mark.parametrize("fault,occurrence", [("cancel", 1), ("cancel-oserror", 1),
                                            ("state-write", 1), ("state-write", 2), ("state-write", 3),
                                            ("intent-write", 1), ("intent-write", 2),
                                            ("backup-delete", 1), ("marker-delete", 1),
                                            ("intent-delete", 1), ("primary-write", 1), ("lock", 1)])
def test_transient_recovery_retries_without_spending(tmp_path, attributed_sink, monkeypatch, fault, occurrence):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    suspended(tmp_path, boundary, monkeypatch)
    qt._START_BOUNDARIES[tmp_path / qt.SLOTS] = boundary
    rows.clear()
    ordinary(tmp_path, monkeypatch)
    real_gate, real_write = qt.owned_by, boundary.write
    real_atomic = qt._atomic_slot_file
    failed, seen, cancellations = [], [], {}

    def gate(action, *args):
        if isinstance(action, tuple) and fault == f"{action[0]}-{action[1]}":
            seen.append(action)
            if len(seen) == occurrence and not failed:
                failed.append(fault)
                raise OSError("sharing violation")
        return real_gate(action, *args)

    def write(kind, data, **kwargs):
        if kind == "question_dispatch_cancelled":
            from g6.harness.workflow.typed_writer import WriteResult
            if fault in ("cancel", "cancel-oserror") and not failed:
                failed.append(fault)
                if fault == "cancel-oserror":
                    raise OSError("sharing violation")
                return WriteResult("missing")
            ident = kwargs["occurrence_id"]
            if ident in cancellations:
                return WriteResult("duplicate", cancellations[ident])
            result = real_write(kind, data, **kwargs)
            cancellations[ident] = result.event_id
            return result
        return real_write(kind, data, **kwargs)

    def atomic(path, data):
        if fault == "primary-write" and path.name == qt.SLOTS and not failed:
            failed.append(fault)
            raise OSError("sharing violation")
        return real_atomic(path, data)

    class Busy:
        def acquire(self, *args, **kwargs):
            failed.append(fault)
            return False

    monkeypatch.setattr(boundary, "write", write)
    with monkeypatch.context() as cut:
        cut.setattr(qt, "owned_by", gate)
        cut.setattr(qt, "_atomic_slot_file", atomic)
        if fault == "lock":
            cut.setattr(qt, "_MOUNT_LOCK", Busy())
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert failed
    if fault == "primary-write":
        # LEAD NOTE (w2b fu4 r1, 2026-12-10): with ONE primary fault the working fallback completes this Stop:
        # no code, exact bytes, one cancellation, and no unknown happened, so the retry count is not advanced.
        # The row where the fallback ALSO fails (unknown, retry advanced, nothing spent, next Stop recovers) is
        # tests/harness/test_stop_ask_fu4_repair1c.py::test_failed_primary_and_fallback_use_durable_retry_then_next_stop_recovers.
        assert first.code == ""
        assert control._load(tmp_path).get("recovery_failures", 0) == 0
        assert (tmp_path / qt.SLOTS).read_bytes() == b'{ "used": 1, "extra": [7] }\n'
        assert not (tmp_path / (qt.SLOTS + ".intent")).exists()
        assert [r.kind for r in rows].count("question_dispatch_cancelled") == 1
    else:
        assert first.code == UNKNOWN
    unspent(tmp_path, rows)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
    assert (tmp_path / qt.SLOTS).read_bytes() == b'{ "used": 1, "extra": [7] }\n'
    assert not (tmp_path / (qt.SLOTS + ".intent")).exists()
    assert [r.kind for r in rows].count("question_dispatch_cancelled") == 1
    if fault == "primary-write":
        # LEAD NOTE (w2b fu4 r1, 2026-12-10): the later Stop also leaves the retry count unadvanced.
        assert control._load(tmp_path).get("recovery_failures", 0) == 0


def test_retry_bound_and_definitive_refusal(tmp_path, attributed_sink, monkeypatch):
    ordinary(tmp_path, monkeypatch)
    real = qt.owned_by
    with monkeypatch.context() as cut:
        cut.setattr(qt, "owned_by", lambda *a: (_ for _ in ()).throw(OSError("busy")))
        bound = getattr(control, "MAX_RECOVERY_FAILURES", 3)
        codes = [loop.advance(tmp_path, TASK, "HEAD", tmp_path).code for _ in range(bound)]
    assert codes == [UNKNOWN] * (bound - 1) + [REFUSED]
    # Retained evidence makes exhaustion sticky, just like definitive admission.
    (tmp_path / (qt.SLOTS + ".state")).write_bytes(b'{"generation":0,"mid_write":false}')
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == REFUSED
    (tmp_path / (qt.SLOTS + ".state")).unlink()
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
    monkeypatch.setattr(qt, "owned_by", real)
    (tmp_path / (qt.SLOTS + ".intent")).write_bytes(b"null")
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == REFUSED
    unspent(tmp_path, attributed_sink[1])


def test_owned_recovery_exhaustion_stays_refused_after_io_recovers(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    suspended(tmp_path, boundary, monkeypatch)
    qt._START_BOUNDARIES[tmp_path / qt.SLOTS] = boundary
    rows.clear()
    ordinary(tmp_path, monkeypatch)
    real = boundary.write
    attempts = []

    def missing(kind, data, **kwargs):
        from g6.harness.workflow.typed_writer import WriteResult
        if kind == "question_dispatch_cancelled":
            attempts.append(kind)
            return WriteResult("missing")
        return real(kind, data, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(boundary, "write", missing)
        bound = getattr(control, "MAX_RECOVERY_FAILURES", 3)
        codes = [loop.advance(tmp_path, TASK, "HEAD", tmp_path).code for _ in range(bound)]
    assert codes == [UNKNOWN] * (bound - 1) + [REFUSED]
    assert len(attempts) == bound
    assert control._load(tmp_path)["recovery_failures"] == bound
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == REFUSED
    assert (tmp_path / (qt.SLOTS + ".intent")).exists()
    unspent(tmp_path, rows)


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_transient_evidence_read_on_ordinary_stop(tmp_path, attributed_sink, monkeypatch, suffix):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    suspended(tmp_path, boundary, monkeypatch)
    qt._START_BOUNDARIES[tmp_path / qt.SLOTS] = boundary
    qt.mount(None)
    rows.clear()
    ordinary(tmp_path, monkeypatch)
    target = tmp_path / (qt.SLOTS + suffix)
    real = Path.open

    def denied(self, *args, **kwargs):
        if self == target:
            raise OSError("sharing violation")
        return real(self, *args, **kwargs)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "open", denied)
        assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == UNKNOWN
    unspent(tmp_path, rows)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""


@pytest.mark.parametrize("suffix", SUFFIXES)
@pytest.mark.parametrize("cap", ["size", "depth"])
def test_evidence_caps_precede_decoder_and_mutation(tmp_path, attributed_sink, monkeypatch, suffix, cap):
    boundary, rows = attributed_sink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    size = getattr(qt, "MAX_EVIDENCE_BYTES", 1024 * 1024)
    depth = getattr(qt, "MAX_EVIDENCE_DEPTH", 64)
    data = b" " * (size + 1) if cap == "size" else b"[" * (depth + 1) + b"]" * (depth + 1)
    path = tmp_path / (qt.SLOTS + suffix)
    path.write_bytes(data)
    real_loads = qt.json.loads

    def guarded(value, *args, **kwargs):
        assert value not in (data, data.decode()), "over-cap evidence reached the recursive decoder"
        return real_loads(value, *args, **kwargs)

    monkeypatch.setattr(qt.json, "loads", guarded)
    result = send(boundary, tmp_path)
    assert (result.result if suffix else result.status) == (REFUSED if suffix else "cap_refused")
    assert path.read_bytes() == data and not respondent.calls
    assert [r.data.get("status") for r in rows] == ([] if suffix else ["cap_refused"])
    assert qt.checkpoint(boundary, tmp_path, H) == (REFUSED if suffix else "")


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_evidence_just_under_caps_is_decoded(tmp_path, monkeypatch, suffix):
    # Use a valid legacy state / primary with inert extension fields. Other
    # sidecars remain schema-refused, but must reach the decoder below the caps.
    depth = getattr(qt, "MAX_EVIDENCE_DEPTH", 64)
    size = getattr(qt, "MAX_EVIDENCE_BYTES", 1024 * 1024)
    raw = b'{"used":0,"generation":0,"mid_write":false,"extra":' + b"[" * (depth - 2) + b"0"
    raw += b"]" * (depth - 2) + b"}"
    raw += b" " * (size - len(raw) - 1)
    (tmp_path / (qt.SLOTS + suffix)).write_bytes(raw)
    real = qt.json.loads
    decoded = []

    def observe(data, *args, **kwargs):
        decoded.append(data)
        return real(data, *args, **kwargs)

    monkeypatch.setattr(qt.json, "loads", observe)
    try:
        qt.owned_by("inventory", tmp_path / qt.SLOTS, None)
    except OSError:
        pass
    assert any(data in (raw, raw.decode()) for data in decoded)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "utf-32"])
def test_depth_scan_counts_containers_not_escaped_string_content(encoding):
    value = {"text": '\\"' + "[{}]" * 1000, "data": [[0]]}
    assert qt._decode_evidence(json.dumps(value).encode(encoding)) == value
    deep = ("[" * (qt.MAX_EVIDENCE_DEPTH + 1) + "0" + "]" * (qt.MAX_EVIDENCE_DEPTH + 1)).encode(encoding)
    with pytest.raises(qt.EvidenceCap, match=REFUSED):
        qt._decode_evidence(deep)


@pytest.mark.parametrize("where", ["load", "admission", "gate", "ask", "decision", "decision-save"])
def test_unexpected_stop_exception_is_a_refusal(tmp_path, attributed_sink, monkeypatch, where):
    boundary, rows = attributed_sink
    step_error = where in ("admission", "ask", "decision", "decision-save")
    # LEAD NOTE 2026-12-10 (w2b fu4 r3, vacuous rows): the step-error rows mount a transport so the review really
    # asks (without one control.decide defers and pending_stop's own assert fails inside the step), and each row
    # checks that its injection was reached. The admission row injects at the intent admission call, inside the step.
    if step_error:
        qt.mount(Respondent(qt.Reply("not_stated")))
    pending_stop(tmp_path, boundary, monkeypatch)
    reached = []
    real_load = control._load

    def explode(*args, **kwargs):
        reached.append(where)
        raise RuntimeError("injected")
    if where == "load":
        monkeypatch.setattr(control, "_load", explode)
    elif where == "admission":
        real_gate = qt.owned_by

        def gate(action, *args):
            if isinstance(action, tuple) and action[:2] == ("intent", "admit"):
                explode()
            return real_gate(action, *args)

        monkeypatch.setattr(qt, "owned_by", gate)
    elif where == "gate":
        control._save(tmp_path, {"used": 0, "status": REFUSED})
        monkeypatch.setattr(control, "_question_recovery_refused", explode)
    elif where == "decision":
        monkeypatch.setattr(control.control_data, "write_decision", explode)
    elif where == "decision-save":
        real_save = control._save

        def save(folder, state):
            if state.get("status") == "consumed":
                explode()
            return real_save(folder, state)

        monkeypatch.setattr(control, "_save", save)
    else:
        monkeypatch.setattr(control, "_ask", explode)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    # LEAD NOTE 2026-12-10 (w2b fu4 r2c, ruling F-2): an exception raised inside the review step (admission helper,
    # ask, decision write, decision save) is an unrelated step error, not a definitive admission refusal: the
    # nonsticky stop_step_error with no refusal status recorded (was question_recovery_refused).
    # LEAD NOTE 2026-12-10 (w2b fu4 r3, one classification table, Q2): an unrelated RuntimeError before the step
    # (state load, recovery gate) is not a definitive refusal either: stop_step_error, nothing persisted (every
    # existing session file byte-identical, any new file an empty lock) (was question_recovery_refused). A load that
    # fails on definitively corrupt state stays definitive (test_stop_ask_fu4_repair2.py corrupt_stop_state).
    assert reached, "the injection must be reached"
    assert result.code == "stop_step_error" and result.action == loop.STOP
    if step_error:
        assert real_load(tmp_path).get("status") not in (REFUSED, UNKNOWN)
    else:
        after = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
        assert {name: after.get(name) for name in before} == before
        assert all(after[name] == b"" for name in after.keys() - before.keys()), sorted(after.keys() - before.keys())
    assert not [r for r in rows if r.kind == "control_decision"]
    assert loop._load(tmp_path).get("check_repairs", 0) == 0


def test_operator_step_rebases_generation_and_fence_refusal_writes_nothing(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated"), qt.Reply("not_stated")))
    assert send(boundary, tmp_path).status == "sent"
    primary = tmp_path / qt.SLOTS
    state = primary.with_name(primary.name + ".state")
    held = json.loads(state.read_bytes())
    held["generation"] = 0
    state.write_bytes(json.dumps(held).encode())
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    assert send(boundary, tmp_path).result == REFUSED
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()} == before
    state.unlink()  # operator has archived/reconciled; primary is byte-identical
    assert send(boundary, tmp_path).status == "sent"


def test_operator_step_after_a_completed_question_restores_stop_asks(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    respondent = Respondent(qt.Reply("not_stated"), qt.Reply("not_stated"))
    qt.mount(respondent)
    assert send(boundary, tmp_path).status == "sent"
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
        fault.setattr(qt, "_recover_start", lambda path: None)
        assert send(boundary, tmp_path).status == "unavailable"
    intent_path = tmp_path / (qt.SLOTS + ".intent")
    intent = json.loads(intent_path.read_bytes())
    intent["owner"] = None
    intent_path.write_bytes(json.dumps(intent).encode())
    pending_stop(tmp_path, boundary, monkeypatch)
    count = len(rows)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == REFUSED
    unspent(tmp_path, rows[count:])
    primary = (tmp_path / qt.SLOTS).read_bytes()
    sources = list(tmp_path.iterdir())
    archive = tmp_path / "archive"
    archive.mkdir()
    for path in sources:
        if path.is_file():
            shutil.copyfile(path, archive / path.name)
    for suffix in SUFFIXES[:-1]:
        (tmp_path / (qt.SLOTS + suffix)).unlink(missing_ok=True)
    assert (tmp_path / qt.SLOTS).read_bytes() == primary
    result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert result.action == loop.CONTINUE and len(respondent.calls) == 2


def test_transient_read_of_healthy_completed_state_is_retryable(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    assert send(boundary, tmp_path).status == "sent"
    qt.mount(None)
    ordinary(tmp_path, monkeypatch)
    rows.clear()
    target = tmp_path / (qt.SLOTS + ".state")
    before = target.read_bytes()
    real = Path.read_bytes

    def denied(path):
        if path == target:
            raise OSError("sharing violation")
        return real(path)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "read_bytes", denied)
        assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == UNKNOWN
    unspent(tmp_path, rows)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
    assert target.read_bytes() == before and not rows


class Killed(BaseException):
    pass


@pytest.mark.parametrize("cut", ["temp-write", "before-replace", "after-replace"])
def test_atomic_stop_state_preserves_spent_count(tmp_path, monkeypatch, cut):
    control._save(tmp_path, {"used": 1, "status": "consumed"})
    real_replace, real_fsync = os.replace, os.fsync

    def replace(source, target):
        if cut == "before-replace":
            raise Killed()
        real_replace(source, target)
        if cut == "after-replace":
            raise Killed()

    def fsync(fd):
        if cut == "temp-write":
            raise Killed()
        return real_fsync(fd)

    with monkeypatch.context() as fault:
        fault.setattr(os, "replace", replace)
        fault.setattr(os, "fsync", fsync)
        with pytest.raises(Killed):
            control._save(tmp_path, {"used": 1, "status": REFUSED})
    held = control._load(tmp_path)
    assert held["used"] == 1 and held["status"] in ("consumed", REFUSED)
    assert not list(tmp_path.glob(control.STATE + ".*.tmp"))
