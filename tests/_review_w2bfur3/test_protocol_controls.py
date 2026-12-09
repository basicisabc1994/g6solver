"""Negative controls for marker binding, atomic backups, and worker outcomes."""
import hashlib  # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): derives the expected record_id.
import json
import threading
from pathlib import Path

import pytest

from g6.harness import question_transport as qt, session_frame
from g6.harness.workflow import typed_schema
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
OLD = b'{ "used": 1, "pending": {"answer_event": "' + b"9" * 64 + b'", "pre": "' + b"8" * 64 + b'"} }\n'


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "inert question", candidate_event=H, pre_checkpoint_sha256=H)


@pytest.mark.parametrize("filename", [".restore.tmp", ".restore.state.tmp", ".state.tmp"])
@pytest.mark.parametrize("short_return", [False, True])
def test_partial_prepare_keeps_exact_primary(tmp_path, sink, monkeypatch, filename, short_return):
    if not hasattr(qt, "_prepare_slots"):
        pytest.skip("generation preparation was introduced after this revision")
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    qt.mount(Respondent(qt.Reply("not_stated")))
    original_open = Path.open

    class Short:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def write(self, data):
            written = self.stream.write(data[:12])
            if short_return:
                return written
            raise OSError(28, "injected partial prepare")

        def __getattr__(self, name):
            return getattr(self.stream, name)

    def open_file(path, mode="r", *args, **kwargs):
        stream = original_open(path, mode, *args, **kwargs)
        return Short(stream) if path.name == qt.SLOTS + filename and "w" in mode else stream

    with monkeypatch.context() as faults:
        faults.setattr(Path, "open", open_file)
        with pytest.raises(OSError):
            send(sink[0], tmp_path)
    assert slot.read_bytes() == OLD
    assert qt.used(tmp_path) == 1
    assert not sink[1], "failed backup preparation must precede event publication"


@pytest.mark.parametrize("metadata", ["state", "restore.state"])
@pytest.mark.parametrize("bad", [b"{", b"null", b"[]", b'{}', b'{"generation": true, "mid_write": false}'])
def test_malformed_recovery_metadata_never_admits_a_send(tmp_path, sink, metadata, bad):
    if not hasattr(qt, "_prepare_slots"):
        pytest.skip("generation preparation was introduced after this revision")
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    with qt._MOUNT_LOCK:
        qt._prepare_slots(slot, OLD)
        slot.write_bytes(b'{"used":')
    slot.with_name(slot.name + "." + metadata).write_bytes(bad)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    assert qt.used(tmp_path) == qt.MAX_QUESTIONS
    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling D): every parameter overwrites the metadata with malformed or
    # unowned bytes (unreadable, non-object, owner-less or wrong-typed), so the evidence set is refused before
    # dispatch: unavailable with question_recovery_refused, nothing sent, no event, every artifact unchanged.
    evidence = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.name.startswith(qt.SLOTS)}
    rows = len(sink[1])
    result = send(sink[0], tmp_path)
    assert result.status == "unavailable" and result.result == "question_recovery_refused"
    assert len(sink[1]) == rows
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.name.startswith(qt.SLOTS)} == evidence
    assert qt.used(tmp_path) == qt.MAX_QUESTIONS
    assert not respondent.calls
    assert slot.read_bytes() == b'{"used":'


def test_missing_recovery_record_never_admits_a_send(tmp_path, sink):
    if not hasattr(qt, "_prepare_slots"):
        pytest.skip("generation preparation was introduced after this revision")
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    with qt._MOUNT_LOCK:
        qt._prepare_slots(slot, OLD)
        slot.write_bytes(b'{"used":')
    slot.with_name(slot.name + ".restore.state").unlink()
    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling A): the missing marker still refuses and keeps the exact raw
    # envelope; its payload is decoded directly (owned_by refuses the incomplete set) and owned by this ledger.
    envelope = slot.with_name(slot.name + ".restore").read_bytes()
    assert qt.used(tmp_path) == qt.MAX_QUESTIONS
    assert slot.with_name(slot.name + ".restore").read_bytes() == envelope
    assert bytes.fromhex(json.loads(envelope)["payload"]) == OLD
    state = json.loads(slot.with_name(slot.name + ".state").read_bytes())
    assert (json.loads(envelope)["owner"], json.loads(envelope)["ledger_id"]) == (state["owner"], state["ledger_id"])


@pytest.mark.parametrize("primary, expected", [(b'{"used": 2}', 2), (b'{"used":', 3)])
def test_missing_marker_does_not_authorize_unbound_recovery(tmp_path, primary, expected):
    if not hasattr(qt, "_prepare_slots"):
        pytest.skip("generation preparation was introduced after this revision")
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    with qt._MOUNT_LOCK:
        qt._prepare_slots(slot, OLD)
        slot.write_bytes(primary)
    slot.with_name(slot.name + ".state").unlink()
    assert qt.used(tmp_path) == expected
    assert slot.read_bytes() == primary


def test_completed_primary_discards_stale_recovery(tmp_path, sink):
    if not hasattr(qt, "_prepare_slots"):
        pytest.skip("generation preparation was introduced after this revision")
    slot = tmp_path / qt.SLOTS
    with qt._MOUNT_LOCK:
        qt._publish_slots(slot, {"used": 2, "pending": {"answer_event": "7" * 64, "pre": H}})
    committed = slot.read_bytes()
    slot.with_name(slot.name + ".restore").write_bytes(OLD)
    slot.with_name(slot.name + ".restore.state").write_bytes(b"{")
    assert qt.used(tmp_path) == 2
    assert slot.read_bytes() == committed
    # LEAD NOTE 2026-12-09 (w2b fu2 r3, ruling 4): a malformed or unowned .restore.state cannot
    # authorize deletion or a replacing checkpoint publication; was `checkpoint(...) == "changed"`.
    evidence = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.name.startswith(qt.SLOTS)}
    assert qt.checkpoint(sink[0], tmp_path, "b" * 64) == "question_recovery_refused"
    assert slot.read_bytes() == committed
    assert slot.with_name(slot.name + ".restore").read_bytes() == OLD
    assert slot.with_name(slot.name + ".restore.state").read_bytes() == b"{"
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.name.startswith(qt.SLOTS)} == evidence
    assert not [r for r in sink[1] if r.kind == "answer_checkpoint"]


def test_unstarted_worker_restores_exact_pending_and_valid_cancellation(tmp_path, sink, monkeypatch):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)

    def fail_start(self):
        raise RuntimeError("no worker capacity")

    with monkeypatch.context() as faults:
        faults.setattr(threading.Thread, "start", fail_start)
        result = send(sink[0], tmp_path)
    assert result.status == "unavailable"
    assert not respondent.calls
    assert slot.read_bytes() == OLD
    assert qt.used(tmp_path) == 1
    sent = [r for r in sink[1] if r.kind == "question_dispatched"]
    cancelled = [r for r in sink[1] if r.kind == "question_dispatch_cancelled"]
    assert len(sent) == len(cancelled) == 1
    assert cancelled[0].data == {"dispatch_event": sent[0].event_id, "reason": "worker_not_started"}
    assert typed_schema.validate("question_dispatch_cancelled", dict(cancelled[0].data,
                                 w_version=1, session_id="b" * 64, seq=1, phase="repair")) == ()
    assert not [r for r in sink[1] if r.kind == "question_received"]


@pytest.mark.parametrize("outcome", ["error", "timeout"])
def test_started_worker_spends_slot_and_is_never_cancelled(tmp_path, sink, monkeypatch, outcome):
    entered, release = threading.Event(), threading.Event()

    class Worker:
        def ask(self, *args):
            entered.set()
            if outcome == "timeout":
                release.wait(3)
                return qt.Reply("answered", b"late")
            raise RuntimeError("transport error after starting")

    qt.mount(Worker())
    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    try:
        result = send(sink[0], tmp_path)
        assert entered.is_set()
        assert result.result == "error" and qt.used(tmp_path) == 1
        assert len([r for r in sink[1] if r.kind == "question_received"]) == 1
        assert not [r for r in sink[1] if r.kind == "question_dispatch_cancelled"]
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling B): record_id is the SHA-256 of the initial (absent, so empty) primary bytes.
        # LEAD NOTE 2026-12-09 (w2b fu3 r2, ruling 1): the primary records its transaction generation; exactly 1 here.
        assert json.loads((tmp_path / qt.SLOTS).read_bytes()) == {"used": 1, "record_id": hashlib.sha256(b"").hexdigest(),
                                                                  "generation": 1}
    finally:
        release.set()
