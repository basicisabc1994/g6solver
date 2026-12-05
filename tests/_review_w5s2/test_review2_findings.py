# SPDX-License-Identifier: Apache-2.0
"""Second independent review of the typed workflow writer (at ed04b824): each test states one claim."""
import json
from datetime import datetime, timedelta

import pytest

from g6.harness.workflow import session_store, typed_schema, typed_writer
from g6.harness.workflow.record import TIME_FORMAT, Event, EventRefused, ProjectRecord, workflow_source
from g6.harness.workflow.session_store import session_path
from tests.workflow.kit import PROJECT, TASK, at, started
from tests.workflow.w5_contract_fixture import sample

SESSION, OTHER_SESSION = "c" * 64, "e" * 64
COMMON = ("w_version", "session_id", "seq", "phase")


def setup_record():
    record = ProjectRecord(PROJECT)
    return record, started(record)


def body(kind, **changes):
    payload = {k: v for k, v in sample(kind).items() if k not in COMMON}
    payload.update(changes)
    return payload


def send(record, run, *, kind="hook_observed", data=None, session=SESSION, task=TASK, **kwargs):
    return typed_writer.append_typed(record, task, run, kind, session_id=session, phase="unknown",
                                     data=body(kind) if data is None else data, **kwargs)


def index(record, session=SESSION):
    path = session_path(record, session)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def typed_on_disk(record, session=SESSION):
    return [e for e in record.events() if e.data.get("w_version") == 1 and e.data.get("session_id") == session]


# -- V-1 (rule 3): an identical retry of a close that was stored incomplete is not "duplicate" -------------------------
def test_v1_an_identical_retry_of_an_incomplete_close_is_a_duplicate(home):
    record, run = setup_record()
    assert send(record, run).status == "written"
    close = body("session_close", turn_count=0, entry_count=0, event_count=99,      # a wrong count: stored incomplete
                 inventories_complete=True, meter_complete=True)
    first = send(record, run, kind="session_close", data=close)
    assert first.status == "written" and "count_mismatch" in first.missing
    # the caller never saw `first` (a timeout) and repeats the very same call, as the contract tells it to
    again = send(record, run, kind="session_close", data=close, occurrence_id=first.occurrence_id)
    assert again.status == "duplicate", again


# -- V-2 (rules 3, 7): a retry of a stored event is refused once the clock has been set back ---------------------------
def test_v2_a_retry_of_a_stored_event_is_a_duplicate_after_the_clock_is_set_back(home, monkeypatch):
    record, run = setup_record()
    clock = {"now": datetime.strptime(at(), TIME_FORMAT)}
    monkeypatch.setattr(typed_writer, "now", lambda: clock["now"].strftime(TIME_FORMAT))
    stamp = clock["now"].strftime(TIME_FORMAT)
    first = send(record, run, at=stamp)
    assert first.status == "written"
    clock["now"] -= timedelta(minutes=5)                       # a clock correction, as time synchronisation makes
    again = send(record, run, at=stamp, occurrence_id=first.occurrence_id)
    assert again.status == "duplicate", again                 # the event IS in the record


# -- V-3 (rules 3, 4): a run file with no run_started entry is refused only after a position is spent ------------------
def test_v3_a_run_file_that_holds_no_run_is_refused_before_a_position_is_reserved(home):
    record, run = setup_record()
    hollow = "f" * 32
    path = record.run_chain(TASK, hollow).path
    path.write_bytes(b"")                                      # what a stop inside start_run's first write leaves
    refused = send(record, hollow)
    assert refused.status == "missing"
    assert index(record) is None or index(record)["next_seq"] == 0, index(record)
    good = send(record, run)
    assert good.status == "written" and good.seq == 0          # no gap from a call the record refuses on its face


# -- V-4 (rule 1): a typed event's envelope still takes free names in `sources` ---------------------------------------
def test_v4_a_typed_event_cannot_carry_free_names_in_its_sources(home):
    record, run = setup_record()
    data = {**sample("hook_observed"), "session_id": SESSION, "seq": 0}
    planted = ("C:.work.customer-keys.prod.env", "curl.example.invalid.--data.id_rsa", "any-prose-of-200-characters")
    with pytest.raises(EventRefused):
        Event(project=PROJECT, task=TASK, run=run, event_id="d" * 64, kind="hook_observed", at=at(),
              provenance="host_observed", sources=(workflow_source(PROJECT), *planted), baseline_sha256="",
              artifact_sha256="", data=data)


# -- V-5 (rule 7): the record's own Event takes a typed event whose time is not in the one spelling --------------------
@pytest.mark.parametrize("stamp", ["2026-9-1T3:4:5Z", "2026-11-01t09:00:00z", "٢٠٢٦-11-01T09:00:00Z"])
def test_v5_a_typed_event_time_has_one_spelling_in_the_record_itself(home, stamp):
    record, run = setup_record()
    data = {**sample("hook_observed"), "session_id": SESSION, "seq": 0}
    with pytest.raises(EventRefused):
        Event(project=PROJECT, task=TASK, run=run, event_id="d" * 64, kind="hook_observed", at=stamp,
              provenance="host_observed", sources=(workflow_source(PROJECT),), baseline_sha256="",
              artifact_sha256="", data=data)


# -- V-6 (rules 4, 6): a reservation made through the exported helper stops the session instead of leaving a gap -------
def test_v6_a_reservation_without_an_append_leaves_a_gap_not_a_dead_session(home):
    record, run = setup_record()
    assert send(record, run).status == "written"
    assert session_store.reserve_sequence(record, SESSION, TASK) == 1      # the documented call, default arguments
    after = send(record, run)
    assert after.status == "written" and after.seq == 2, after            # rule 4: a gap that is never reused
    close = send(record, run, kind="session_close",
                 data=body("session_close", turn_count=0, entry_count=0, event_count=3))
    assert close.status == "written" and "sequence_gap" in close.missing  # and the close is incomplete


# -- V-7 (rule 5): the 20,000-event bound can never be the bound that stops a session ---------------------------------
def test_v7_the_event_bound_is_reachable_under_the_byte_bound(home):
    record, run = setup_record()
    smallest = min(
        typed_writer._new_bytes(record, Event(
            project=PROJECT, task=TASK, run=run, event_id="d" * 64, kind=kind, at=at(), provenance="host_observed",
            sources=(workflow_source(PROJECT),), baseline_sha256="", artifact_sha256="",
            data={**sample(kind), "session_id": SESSION, "seq": 0},
            missing=typed_schema.missing_fields(kind, sample(kind))), [])
        for kind in typed_schema.REGISTRY)
    ordinary_events = typed_writer.MAX_EVENTS - typed_writer.RESERVE_EVENTS
    ordinary_bytes = typed_writer.MAX_BYTES - typed_writer.RESERVE_BYTES
    assert ordinary_events * smallest <= ordinary_bytes, (smallest, ordinary_bytes // (smallest + 16))
