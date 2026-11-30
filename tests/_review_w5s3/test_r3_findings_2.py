"""Third independent review, part 2: smaller points. Each test states one claim and fails on fe29aa87."""
from datetime import UTC, datetime

import pytest

from g6.harness.workflow import lifecycle, session_store, typed_writer
from g6.harness.workflow.record import Event, event_id, workflow_source

from r3kit import (BASE, OTHER_TASK, PROJECT, SESSION, TASK, close_data, index, index_path, new_record, sample, send,
                   start, stamp, typed_on_disk, usage)


# -- X-5: a retry whose number changed from an integer to a float is taken as the same call -----------------------------
def test_x5_a_retry_that_changes_a_numbers_type_is_a_mismatch(home):
    record = new_record()
    run = start(record)
    first = send(record, run, kind="entry_finished", data=sample("entry_finished", seconds=1))
    assert first.status == "written"
    again = send(record, run, kind="entry_finished", data=sample("entry_finished", seconds=1.0),
                 occurrence_id=first.occurrence_id)
    stored = typed_on_disk(record)[0].data["seconds"]
    assert again.missing == ("retry_mismatch",), (again.status, f"stored {stored!r}, the retry sent 1.0")


# -- X-6: two refusals carry a code that names the wrong cause ---------------------------------------------------------
@pytest.mark.parametrize("value", [20261129, datetime(2026, 11, 29, tzinfo=UTC), b"2026-11-29T00:00:00Z"])
def test_x6_a_time_that_is_not_text_is_an_invalid_envelope(home, value):
    record = new_record()
    run = start(record)
    result = send(record, run, at=value)
    assert result.missing == ("envelope_invalid",), result.missing


@pytest.mark.parametrize("damage", [b"{not json", b"\xff\xfe"])
def test_x6_a_retried_close_beside_a_damaged_index_is_not_called_an_invalid_envelope(home, damage):
    record = new_record()
    run = start(record)
    first = send(record, run, kind="session_close", data=close_data())
    assert first.status == "written"
    index_path(record).write_bytes(damage)
    again = send(record, run, kind="session_close", data=close_data(), occurrence_id=first.occurrence_id)
    assert again.status == "duplicate" or again.missing == ("session_invalid",), (again.status, again.missing)


# -- X-7: bare reservations are not held to any bound, so they can use up the positions kept for the close --------------
def test_x7_the_close_still_fits_after_bare_reservations(home, monkeypatch):
    record = new_record()
    run = start(record)
    monkeypatch.setattr(typed_writer, "MAX_EVENTS", 106)                 # the ordinary bound is then 6
    assert [send(record, run).status for _ in range(6)] == ["written"] * 6
    assert send(record, run).missing == ("storage_limit",)               # anchor and marker written: 8 positions used
    refused = 0
    for _ in range(98):                                                  # the exported helper, as the contract allows
        try:
            session_store.reserve_sequence(record, SESSION, TASK)
        except session_store.SessionRefused:                             # lead, ruling D-7: past the ordinary bound a
            refused += 1                                                 # bare reservation is refused, not granted
    assert refused == 98, refused
    close = send(record, run, kind="session_close", data=close_data(event_count=9))
    assert close.status == "written", (close.missing, usage(record)["event_count"], index(record)["closed"])


# -- X-8: deleting a task reads the whole project once more for every session index of that task -----------------------
def test_x8_a_task_deletion_reads_the_project_a_fixed_number_of_times(home, monkeypatch):
    record = new_record()
    run = start(record)
    other = start(record, "origin-b", task=OTHER_TASK)
    assert send(record, other, task=OTHER_TASK, session="f" * 64).status == "written"
    sessions = [format(n, "x") * 64 for n in range(1, 9)]
    for session in sessions:
        assert send(record, run, session=session).status == "written"
    reads, real = [], lifecycle._session_times

    def counted(*args, **kwargs):
        reads.append(1)
        return real(*args, **kwargs)
    monkeypatch.setattr(lifecycle, "_session_times", counted)
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")["status"] == "deleted"
    assert len(reads) <= 2, f"whole-project reads for one task deletion with {len(sessions)} sessions: {len(reads)}"


# -- X-9: an old-style event that happens to carry w_version and a session id keeps that session's files ----------------
def test_x9_an_old_style_event_does_not_keep_a_session_index(home):
    record = new_record()
    run = start(record)
    other = start(record, "origin-b", task=OTHER_TASK)
    assert send(record, run).status == "written"
    old_style = Event(project=PROJECT, task=OTHER_TASK, run=other, event_id=event_id(other, "review_finished", "x"),
                      kind="review_finished", at=stamp(datetime.now(UTC)), provenance="host_observed",
                      sources=(workflow_source(PROJECT),), baseline_sha256=BASE, artifact_sha256="",
                      data={"w_version": 1, "session_id": SESSION})       # not a registered kind: not a typed event
    assert record.append(old_style)
    assert typed_writer._held(record, SESSION, {(OTHER_TASK, other): record.run_chain(OTHER_TASK, other).entries()}
                              )[0] == []                                  # the writer's own scan does not count it
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")["status"] == "deleted"
    assert index(record) is None and usage(record) is None, "the session's files outlive its only typed facts"
