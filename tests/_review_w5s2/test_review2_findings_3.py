# SPDX-License-Identifier: Apache-2.0
"""Second independent review, part 3: limits the contract does not state (each test fails on ed04b824)."""
from datetime import UTC, datetime, timedelta
from types import MappingProxyType

import pytest

from g6.harness.workflow import lifecycle, policy, typed_schema, typed_writer
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import session_path
from tests.workflow.kit import PROJECT, TASK, event, started
from tests.workflow.w5_contract_fixture import sample

SESSION = "c" * 64
COMMON = ("w_version", "session_id", "seq", "phase")


def body(kind, **changes):
    payload = {k: v for k, v in sample(kind).items() if k not in COMMON}
    payload.update(changes)
    return payload


def send(record, run, *, kind="hook_observed", data=None, session=SESSION, task=TASK, **kwargs):
    return typed_writer.append_typed(record, task, run, kind, session_id=session, phase="unknown",
                                     data=body(kind) if data is None else data, **kwargs)


# -- V-14 (rule 2, for the next change): stored typed events are checked against today's table on every read -----------
@pytest.mark.parametrize("change", ["a_literal_is_withdrawn", "a_field_becomes_required"])
def test_v14_a_later_change_of_the_table_does_not_make_a_stored_run_unreadable(home, monkeypatch, change):
    record = ProjectRecord(PROJECT)
    run = started(record)
    assert record.append(event(run, "legacy_kind", "old", data={"count": 1}))
    assert send(record, run, data=body("hook_observed", event="session_end")).status == "written"
    fields = dict(typed_schema.REGISTRY["hook_observed"])
    if change == "a_literal_is_withdrawn":
        fields["event"] = "E[prompt,stop,pre_tool,post_tool]"
    else:
        fields["stop_hook_active"] = "B"
    later = {**typed_schema.REGISTRY, "hook_observed": MappingProxyType(fields)}
    monkeypatch.setattr(typed_schema, "REGISTRY", MappingProxyType(later))     # the table as a later package edits it
    held = record.events()                                                      # still w_version 1 on disk
    assert [e.kind for e in held] == ["run_started", "legacy_kind", "hook_observed"]


# -- V-15 (rule 8): an accounting file G6 cannot read, left with no index, is kept for good ----------------------------
@pytest.mark.parametrize("text", ["{not json", " " * (4 * 1024 * 1024 + 1)])
def test_v15_an_unreadable_orphan_accounting_file_goes_at_expiry(home, text):
    record = ProjectRecord(PROJECT)
    run = started(record)
    assert send(record, run).status == "written"
    index = session_path(record, SESSION)
    usage = index.with_name(SESSION + policy.SESSION_ACCOUNTING)
    index.unlink()
    usage.write_text(text, encoding="utf-8")
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")["status"] == "deleted"
    lifecycle.expire(PROJECT, now=datetime.now(UTC) + timedelta(days=400))
    assert not usage.exists()


# -- V-17 (rule 5): the writer's own markers are recorded as confirmed by a person, with the omitted fact's digests -----
def test_v17_the_writers_own_markers_do_not_borrow_the_refused_calls_provenance(home, monkeypatch):
    monkeypatch.setattr(typed_writer, "MAX_BYTES", typed_writer.RESERVE_BYTES + 1)
    record = ProjectRecord(PROJECT)
    run = started(record)
    refused = send(record, run, provenance="person_confirmed", artifact_sha256="b" * 64)
    assert refused.missing == ("storage_limit",)
    made = [e for e in record.events() if e.kind in ("budget_snapshot", "limit_reached")]
    assert len(made) == 2
    assert [e.provenance for e in made] != ["person_confirmed"] * 2 and {e.artifact_sha256 for e in made} == {""}, [
        (e.kind, e.provenance, e.artifact_sha256[:8]) for e in made]


# -- V-16 (rule 3): a schema-valid typed event written through record.append stops the session's writer for good -------
def test_v16_a_valid_typed_event_written_through_the_record_does_not_stop_the_session(home):
    record = ProjectRecord(PROJECT)
    run = started(record)
    assert send(record, run).status == "written"
    stray = {**sample("hook_observed"), "session_id": SESSION, "seq": 7}       # another G6 package, the existing API
    assert record.append(event(run, "hook_observed", "stray", data=stray))
    result = send(record, run)
    assert result.status == "written", result
