# SPDX-License-Identifier: Apache-2.0
"""Independent review, part 2: scan cost and reach, and the writer's own marker ids."""
from g6.core.ledger import digest
from g6.harness.workflow import _store, typed_writer
from g6.harness.workflow.record import ProjectRecord
from tests.workflow.kit import OTHER_TASK, PROJECT, TASK, event, started
from tests.workflow.w5_contract_fixture import sample

SESSION = "c" * 64


def send(record, run, *, kind="hook_observed", data=None, session=SESSION, task=TASK, **kwargs):
    payload = sample(kind) if data is None else dict(data)
    for name in ("w_version", "session_id", "seq", "phase"):
        payload.pop(name, None)
    return typed_writer.append_typed(record, task, run, kind, session_id=session, phase="unknown", data=payload,
                                     **kwargs)


def _count_reads(monkeypatch):
    seen = []
    real = _store.ChainLedger

    def counting(path, *args, **kwargs):
        seen.append(path)
        return real(path, *args, **kwargs)
    monkeypatch.setattr(_store, "ChainLedger", counting)
    return seen


# -- R-9: one append re-reads and re-checks every run file of the project, several times ------------------------------
def test_r9_one_append_reads_its_run_file_at_most_twice(home, monkeypatch):
    record = ProjectRecord(PROJECT)
    run = started(record)
    assert send(record, run).status == "written"
    seen = _count_reads(monkeypatch)
    assert send(record, run).status == "written"
    assert len(seen) <= 2, len(seen)          # one read to account, one to write, would already be linear


def test_r9_an_append_does_not_read_the_runs_of_tasks_the_session_never_touched(home, monkeypatch):
    record = ProjectRecord(PROJECT)
    run = started(record)
    other = started(record, "session-b", task=OTHER_TASK)
    for n in range(3):
        assert record.append(event(other, "legacy_kind", f"n{n}", task=OTHER_TASK, data={"count": n}))
    seen = _count_reads(monkeypatch)
    assert send(record, run).status == "written"
    assert not [path for path in seen if OTHER_TASK in str(path)]


def test_r9_a_damaged_run_of_another_task_does_not_stop_this_tasks_typed_events(home):
    record = ProjectRecord(PROJECT)
    run = started(record)
    other = started(record, "session-b", task=OTHER_TASK)
    assert send(record, run).status == "written"
    path = record.run_chain(OTHER_TASK, other).path
    path.write_bytes(path.read_bytes() + b"{damaged\n")
    assert record.append(event(run, "legacy_kind", "still", data={"count": 1}))     # the existing writer goes on
    assert send(record, run).status == "written"


# -- R-10: a caller's occurrence id can equal the writer's own storage-marker id --------------------------------------
def test_r10_a_storage_refusal_always_leaves_its_marker(home, monkeypatch):
    monkeypatch.setattr(typed_writer, "MAX_EVENTS", 106)        # ordinary facts stop at 6
    record = ProjectRecord(PROJECT)
    run = started(record)
    taken = send(record, run, kind="limit_reached", data={**sample("limit_reached"), "category": "time"},
                 occurrence_id=digest([SESSION, "storage_limit"]))
    assert taken.status == "written"
    results = [send(record, run) for _ in range(9)]
    assert [r.missing for r in results[-3:]] == [("storage_limit",)] * 3
    held = [e for e in record.events() if e.data.get("w_version") == 1]
    assert any(e.kind == "limit_reached" and "storage_limit" in e.missing for e in held)
