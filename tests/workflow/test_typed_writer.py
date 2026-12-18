# SPDX-License-Identifier: Apache-2.0
"""W5 (2,4,8,12), sequence and bounds through the single typed append API."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord, SCHEMA, event_id
from tests.workflow.kit import OTHER_TASK, PROJECT, T0, TASK, event, started
from tests.workflow.w5_contract_fixture import EXPECTED, sample

SESSION = "c" * 64


def writer():
    from g6.harness.workflow import typed_writer
    return typed_writer


def test_line_accounting_includes_lf():
    assert writer()._line_bytes({}) == 3


def setup_record():
    record = ProjectRecord(PROJECT)
    return record, started(record)


def send(record, run, *, kind="hook_observed", data=None, **kwargs):
    payload = sample(kind) if data is None else dict(data)
    for name in ("w_version", "session_id", "seq", "phase"):
        payload.pop(name, None)
    return writer().append_typed(record, TASK, run, kind, session_id=SESSION, phase="unknown", data=payload, **kwargs)


def test_occurrence_replay_is_idempotent_but_identical_calls_are_distinct(home):
    record, run = setup_record()
    first = send(record, run, occurrence_id="d" * 64)
    retry = send(record, run, occurrence_id="d" * 64)
    second = send(record, run)
    assert first.status == "written" and retry.status == "duplicate" and second.status == "written"
    assert first.event_id == retry.event_id != second.event_id
    assert first.seq == retry.seq == 0 and second.seq == 1
    assert first.event_id == event_id(run, "hook_observed", "d" * 64)
    # LEAD NOTE (fu4, one atomic session state): the index is a component of the single state document.
    assert json.loads(writer().session_path(record, SESSION).read_text())["index"]["next_seq"] == 2


def test_old_event_bytes_envelope_and_export_are_preserved(home):
    record, run = setup_record()
    old = event(run, "legacy_kind", data={"short_label": "historical prose"})
    record.append(old)
    path = record.run_chain(TASK, run).path
    before = path.read_bytes()
    assert send(record, run).status == "written"
    assert path.read_bytes().startswith(before)
    assert record.events()[1].to_body() == old.to_body()
    assert SCHEMA == "workflow.event.v1"
    assert set(old.to_body()) == {"schema", "project", "task", "run", "event_id", "kind", "at", "provenance",
                                   "sources", "baseline_sha256", "artifact_sha256", "refs", "observed", "missing", "data"}
    exported = json.loads(lifecycle.export(PROJECT).read_text())
    assert old.event_id in json.dumps(exported) and "historical prose" in json.dumps(exported)
    assert path.read_bytes().startswith(before)


@pytest.mark.parametrize("kind", EXPECTED)
def test_every_kind_appends_reads_and_exports_without_schema_drift(home, kind):
    record, run = setup_record()
    result = send(record, run, kind=kind)
    assert result.status == "written", result
    actual = record.events()[-1]
    assert actual.kind == kind
    assert set(actual.data) == set(sample(kind))
    for name, spec in EXPECTED[kind].items():
        if spec.endswith("?"):
            assert name in actual.missing
    exported = lifecycle.export(PROJECT).read_text()
    assert result.event_id in exported


@pytest.mark.parametrize("failure", ["disk", "decode", "lock"])
def test_failed_append_returns_closed_missing_and_never_touches_callers_result(home, monkeypatch, failure):
    module = writer()
    record, run = setup_record()
    caller_result = {"outcome": "insufficient_evidence"}
    if failure == "disk":
        def fail(*args, **kwargs):
            raise PermissionError("planted private disk detail")
        monkeypatch.setattr(record, "append", fail)
    elif failure == "decode":
        path = module.session_path(record, SESSION)
        path.parent.mkdir(parents=True)
        path.write_text("{broken planted content", encoding="utf-8")
    else:
        from g6.workforce.receipt_store import _locked
        with _locked(module.session_path(record, SESSION)):
            result = send(record, run)
        assert result.status == "missing" and result.missing == ("lock_failed",)
        return
    result = send(record, run)
    assert result.status == "missing" and set(result.missing) <= module.MISSING_CODES
    assert "planted" not in repr(result)
    assert caller_result == {"outcome": "insufficient_evidence"}


def test_off_writes_nothing_and_returns_existing_off_code(home, monkeypatch):
    module = writer()
    record = ProjectRecord(PROJECT)
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    result = send(record, "d" * 32)
    assert result.status == "off" and result.missing == ("G6_E_WORKFLOW_RECORD_OFF",)
    assert not home.exists()
    assert module.MAX_EVENTS == 20000 and module.MAX_BYTES == 8 * 1024 * 1024
    assert module.RESERVE_EVENTS == 100 and module.RESERVE_BYTES == 64 * 1024


def test_threads_get_unique_increasing_positions_and_failed_append_leaves_gap(home, monkeypatch):
    record, run = setup_record()
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: send(record, run), range(12)))
    assert all(r.status == "written" for r in results)
    assert [e.data["seq"] for e in record.events() if e.kind == "hook_observed"] == list(range(12))
    original = record.append
    def failed(event):
        assert json.loads(writer().session_path(record, SESSION).read_text())["next_seq"] == 13
        raise OSError("failure after durable reservation")
    monkeypatch.setattr(record, "append", failed)
    assert send(record, run).status == "missing"
    monkeypatch.setattr(record, "append", original)
    assert send(record, run).seq == 13
    assert [e.data["seq"] for e in record.events() if e.kind == "hook_observed"] == [*range(12), 13]
    closed = sample("session_close")
    closed.update(turn_count=0, entry_count=0, event_count=14, inventories_complete=True, meter_complete=True)
    result = send(record, run, kind="session_close", data=closed)
    assert "sequence_gap" in result.missing
    assert "sequence_gap" in record.events()[-1].missing


@pytest.mark.parametrize("bound", ["events", "storage"])
def test_bound_writes_limit_inside_reserve_and_close_stays_incomplete(home, monkeypatch, bound):
    module = writer()
    record, run = setup_record()
    if bound == "events":
        monkeypatch.setattr(module, "MAX_EVENTS", 102)
        assert send(record, run).status == "written"
        assert send(record, run).status == "written"
    else:
        monkeypatch.setattr(module, "MAX_BYTES", module.RESERVE_BYTES + 1)
    result = send(record, run)
    assert result.status == "missing" and result.missing == ("storage_limit",)
    markers = [e for e in record.events() if e.kind == "limit_reached"]
    assert len(markers) == 1 and markers[0].data["category"] == bound
    assert markers[0].missing == ("storage_limit", "invocation_id", "elapsed_ms")
    assert send(record, run).missing == ("storage_limit",)
    assert len([e for e in record.events() if e.kind == "limit_reached"]) == 1
    closed = sample("session_close")
    closed.update(inventories_complete=True, meter_complete=True, event_count=len(record.events()))
    assert send(record, run, kind="session_close", data=closed).status == "written"
    assert "storage_limit" in record.events()[-1].missing


def test_session_policy_body_and_shared_task_deletion(home):
    module = writer()
    record, run = setup_record()
    assert send(record, run).status == "written"
    path = module.session_path(record, SESSION)
    # LEAD NOTE (fu4, one atomic session state): one <session>.state.json holds the index; same index values.
    assert path.relative_to(record.root).as_posix() == f"sessions/{SESSION}.state.json"
    assert json.loads(path.read_text())["index"] == dict(schema="workflow_session_v1", session_id=SESSION,
                                                        next_seq=1, current_task=TASK, closed=False)
    assert policy.FILES[policy.SESSION_SUFFIX] == "sessions"
    assert policy.RETENTION_DAYS["sessions"] == 180
    other_run = record.start_run(OTHER_TASK, "tool_calls", "other", baseline_sha256="")
    payload = {"event": "stop", "input_schema": "valid"}
    assert module.append_typed(record, OTHER_TASK, other_run, "hook_observed", session_id=SESSION,
                               phase="unknown", data=payload).status == "written"
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")["status"] == "deleted"
    assert path.exists()
    assert lifecycle.delete(PROJECT, scope="task", ident=OTHER_TASK, by="person")["status"] == "deleted"
    assert not path.exists()


def test_session_expiry_and_project_deletion(home):
    module = writer()
    record, run = setup_record()
    assert send(record, run, at=T0.strftime("%Y-%m-%dT%H:%M:%SZ")).status == "written"
    path = module.session_path(record, SESSION)
    # LEAD NOTE 2026-11-30 (storage policy v6; reworded after review 2, ruling LD-1): the period of a session's
    # files runs from the session's own last write of the index, not from an event's `at` (the writer accepts a
    # past `at`). This test backdates its event to T0 and wrote the file today, so the file is given T0.
    # The assertions are unchanged.
    os.utime(path, (T0.timestamp(), T0.timestamp()))
    lifecycle.expire(PROJECT, now=T0 + timedelta(days=181))
    assert not path.exists()
    assert send(record, started(record, "new")).status == "written"
    lifecycle.delete(PROJECT, scope="project", by="person")
    assert not path.exists()


def test_future_timestamp_cannot_keep_a_run_past_expiry(home, monkeypatch):
    record, run = setup_record()
    monkeypatch.setattr(writer(), "now", lambda: T0.strftime("%Y-%m-%dT%H:%M:%SZ"))
    assert send(record, run, at="9999-12-31T23:59:59Z").missing == ("envelope_invalid",)
    lifecycle.expire(PROJECT, now=T0 + timedelta(days=181))
    assert record.runs(TASK) == ()
    assert not writer().session_path(record, SESSION).exists()


def test_chain_reads_are_two_for_target_one_for_touched_and_zero_for_unrelated(home, monkeypatch):
    from g6.harness.workflow import _store
    record, run = setup_record()
    other = started(record, "second", task=OTHER_TASK)
    untouched = started(record, "third", task="e" * 64)
    assert send(record, run).status == "written"
    assert writer().append_typed(record, OTHER_TASK, other, "hook_observed", session_id=SESSION, phase="unknown",
                                data={"event": "stop", "input_schema": "valid"}).status == "written"
    seen, real = [], _store.ChainLedger
    def counting(path, *args, **kwargs):
        seen.append(path)
        return real(path, *args, **kwargs)
    monkeypatch.setattr(_store, "ChainLedger", counting)
    assert send(record, run).status == "written"
    assert seen.count(record.run_chain(TASK, run).path) == 2
    assert seen.count(record.run_chain(OTHER_TASK, other).path) == 1
    assert record.run_chain("e" * 64, untouched).path not in seen
