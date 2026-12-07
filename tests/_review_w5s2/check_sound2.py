# SPDX-License-Identifier: Apache-2.0
"""Review 2: what was checked and holds (these pass). Run by name; the file is not collected by default."""
import json
import os
import subprocess
import sys

import pytest

from g6.harness.workflow import lifecycle, policy, session_store, typed_schema, typed_writer
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import session_path
from tests.workflow.kit import OTHER_TASK, PROJECT, TASK, event, started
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


def files(record, session=SESSION):
    index = session_path(record, session)
    usage = index.with_name(session + policy.SESSION_ACCOUNTING)
    return (json.loads(index.read_text(encoding="utf-8")) if index.exists() else None,
            json.loads(usage.read_text(encoding="utf-8")) if usage.exists() else None)


def on_disk(record, session=SESSION):
    """(events, bytes) the session really holds, read from the run files themselves."""
    count = size = 0
    for task in record.tasks():
        for run in record.runs(task):
            path = record.run_chain(task, run).path
            for line in path.read_bytes().split(b"\n"):
                if line.strip():
                    data = json.loads(line)["body"]["data"]
                    if data.get("w_version") == 1 and data.get("session_id") == session:
                        count, size = count + 1, size + len(line) + 1
    return count, size


def invariants(record, session=SESSION):
    index, usage = files(record, session)
    count, size = on_disk(record, session)
    assert usage is not None and usage["event_count"] >= count and usage["new_bytes"] >= size, (usage, count, size)
    assert index is None or index["next_seq"] <= usage["event_count"], (index, usage)
    return index, usage, count


# -- a stop at each of the three points of one append: usage is never understated and the session goes on --------------
@pytest.mark.parametrize("point", ["accounting", "index", "append"])
def test_a_stop_inside_one_append_never_understates_and_never_stops_the_session(home, monkeypatch, point):
    record = ProjectRecord(PROJECT)
    run = started(record)
    assert send(record, run).status == "written"
    real_write, real_append, calls = session_store.write_whole, record.append, []

    def write(path, text):
        calls.append(path.name)
        if point == "accounting" and path.name.endswith(policy.SESSION_ACCOUNTING):
            raise OSError("stopped")
        if point == "index" and not path.name.endswith(policy.SESSION_ACCOUNTING):
            raise OSError("stopped")
        return real_write(path, text)

    def append(one):
        raise OSError("stopped")
    monkeypatch.setattr(session_store, "write_whole", write)
    if point == "append":
        monkeypatch.setattr(record, "append", append)
    failed = send(record, run)
    assert failed.status == "missing" and failed.missing == ("append_failed",)
    monkeypatch.setattr(session_store, "write_whole", real_write)
    monkeypatch.setattr(record, "append", real_append)
    invariants(record)
    after = send(record, run)
    assert after.status == "written" and after.seq == (2 if point == "append" else 1)
    index, usage, count = invariants(record)
    assert count == 2 and usage["event_count"] == (2 if point == "accounting" else 3)
    # the accounting file is written before the index (a stop between them can only overstate)
    assert point != "index" or calls[:2] == [SESSION + policy.SESSION_ACCOUNTING, SESSION + policy.SESSION_SUFFIX]


# -- a damaged, foreign, oversized or missing accounting file is a closed refusal and spends nothing -------------------
@pytest.mark.parametrize("kind", ["garbage", "foreign", "oversize", "missing", "extra_key", "bool_run", "duplicate_run"])
def test_a_bad_accounting_file_is_refused_closed_and_reserves_nothing(home, kind):
    record = ProjectRecord(PROJECT)
    run = started(record)
    assert send(record, run).status == "written"
    index, usage = files(record)
    path = session_path(record, SESSION).with_name(SESSION + policy.SESSION_ACCOUNTING)
    pair = usage["runs"][0]
    text = {"garbage": "{not json", "foreign": json.dumps({**usage, "session_id": "d" * 64}),
            "oversize": json.dumps(usage) + " " * (4 * 1024 * 1024), "extra_key": json.dumps({**usage, "note": "x"}),
            "bool_run": json.dumps({**usage, "runs": [[pair[0], True]]}),
            "duplicate_run": json.dumps({**usage, "runs": [pair, pair]})}.get(kind)
    if text is None:
        path.unlink()
    else:
        path.write_text(text, encoding="utf-8")
    result = send(record, run)
    assert result.status == "missing" and result.missing == ("session_invalid",)
    assert json.loads(session_path(record, SESSION).read_text(encoding="utf-8")) == index
    assert len(record.events()) == 2


# -- two processes, one session, two runs of two tasks: positions unique, accounting equal to what is on disk ----------
CHILD = r"""
import sys
from g6.harness.workflow import typed_writer
from g6.harness.workflow.record import ProjectRecord
project, task, run, session = sys.argv[1:5]
record = ProjectRecord(project)
out = []
for n in range(12):
    r = typed_writer.append_typed(record, task, run, "hook_observed", session_id=session, phase="unknown",
                                  data={"event": "stop", "input_schema": "valid"})
    out.append((r.status, r.seq))
print(out)
"""


def test_two_processes_two_tasks_keep_one_sequence_and_exact_accounting(home):
    record = ProjectRecord(PROJECT)
    runs = [(TASK, started(record)), (OTHER_TASK, started(record, "session-b", task=OTHER_TASK))]
    children = [subprocess.Popen([sys.executable, "-X", "utf8", "-c", CHILD, PROJECT, task, run, SESSION],
                                 env=dict(os.environ), stdout=subprocess.PIPE, text=True) for task, run in runs]
    results = [row for child in children for row in eval(child.communicate(timeout=120)[0])]   # noqa: S307
    assert all(status == "written" for status, _ in results)
    assert sorted(seq for _, seq in results) == list(range(24))
    index, usage, count = invariants(record)
    assert count == 24 and index["next_seq"] == 24 and usage["event_count"] == 24
    assert {(task, f"{run:032x}") for task, run in usage["runs"]} == set(runs)
    assert usage["new_bytes"] - on_disk(record)[1] == 16 * 24      # the stated margin, and nothing else


# -- every registered kind is written, read back, exported, and removed by deletion and expiry with old events ---------
def test_a_mixed_record_of_all_kinds_reads_exports_and_is_deleted_as_before(home):
    record = ProjectRecord(PROJECT)
    run = started(record)
    assert record.append(event(run, "loop_round", "r1", data={"round": 1, "checked": 1}))
    for kind in typed_schema.REGISTRY:
        if kind != "session_close":
            assert send(record, run, kind=kind).status == "written", kind
    close = send(record, run, kind="session_close", data=body(
        "session_close", turn_count=1, entry_count=1, event_count=len(typed_schema.REGISTRY),
        inventories_complete=True, meter_complete=True))
    assert close.status == "written" and close.missing == ("invocation_id", "elapsed_ms", "terminal_event"), close
    assert send(record, run).missing == ("session_closed",)
    held = record.events()
    assert len(held) == 2 + len(typed_schema.REGISTRY)
    path = lifecycle.export(PROJECT)
    shown = json.loads(path.read_text(encoding="utf-8"))
    assert len(shown["tasks"][0]["runs"][0]["observed"]) == len(held)
    assert (record.root / policy.RECORD_MD).exists()
    from g6.harness.workflow import diagnose
    from g6.harness.workflow.friction import friction
    from g6.harness.workflow.obstacle import obstacles
    friction(held, missing=())                                   # the existing readers take the mixed record
    obstacles(None, None, held, job_id="")
    diagnose.diagnose(held, assessment=None, loop=None, outcome=None, job_id="")
    assert lifecycle.expire(PROJECT)["status"] == "nothing"
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")["status"] == "deleted"
    assert not (record.root / "tasks").exists() or not record.tasks()
    assert files(record) == (None, None)


# -- eight threads send one occurrence of one session: one is written, the rest are duplicates of it -------------------
def test_one_occurrence_from_many_threads_is_written_once(home):
    from concurrent.futures import ThreadPoolExecutor
    record = ProjectRecord(PROJECT)
    run = started(record)
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: send(record, run, occurrence_id="d" * 64), range(8)))
    assert sorted(r.status for r in results) == ["duplicate"] * 7 + ["written"]
    assert {r.seq for r in results} == {0} and files(record)[0]["next_seq"] == 1
    assert on_disk(record)[0] == 1


# -- the legacy path: a registered kind WITHOUT w_version keeps the old rules (prose of 200 characters is taken), and
#    neither the writer's scan nor the lifetime code counts it as a typed fact -------------------------------------------
def test_a_registered_kind_without_w_version_is_an_old_style_event_and_counts_nowhere(home):
    record = ProjectRecord(PROJECT)
    run = started(record)
    prose = "any prose of up to two hundred characters is still taken here"
    assert record.append(event(run, "session_close", "legacy", data={"label": prose, "session_id": SESSION, "seq": 0}))
    assert typed_writer._held(record, SESSION, {(TASK, run): record.run_chain(TASK, run).entries()}) == ([], 0)
    assert lifecycle._session_times(record) == {}
    first = send(record, run)
    assert first.status == "written" and first.seq == 0          # the old-style "close" closes nothing


# -- the writer's time rule: one spelling only; leap second, sub-second, offsets, other digits and spaces are refused ---
@pytest.mark.parametrize("stamp", [
    "2026-11-01T09:00:60Z", "2026-11-01T09:00:00.5Z", "2026-11-01T09:00:00+00:00", "2026-11-01t09:00:00z",
    " 2026-11-01T09:00:00Z", "2026-11-01T09:00:00Z\n", "2026-11-01 09:00:00Z", "2026-11-1T09:00:00Z",
    "٢٠٢٦-11-01T09:00:00Z", "2026-11-01T09:00:00", "2026-11-01T24:00:00Z", 20261101, None.__class__])
def test_the_writer_takes_one_spelling_of_time_and_refuses_closed(home, monkeypatch, stamp):
    from tests.workflow.kit import at
    monkeypatch.setattr(typed_writer, "now", lambda: at(3600))
    record = ProjectRecord(PROJECT)
    run = started(record)
    result = send(record, run, at=stamp)
    assert result.status == "missing" and result.missing in (("envelope_invalid",), ("internal_error",))
    assert files(record) == (None, None)
    assert send(record, run, at=at()).status == "written"        # an hour behind the writer's clock is taken


# -- two sessions writing to ONE run each keep their own positions, counts and bytes (no test of the change does this) -
def test_two_sessions_in_one_run_keep_separate_sequences_and_accounting(home):
    record = ProjectRecord(PROJECT)
    run = started(record)
    other = "e" * 64
    for n in range(4):
        a, b = send(record, run), send(record, run, session=other)
        assert (a.status, a.seq, b.status, b.seq) == ("written", n, "written", n)
    for session in (SESSION, other):
        index, usage, count = invariants(record, session)
        assert count == 4 and index["next_seq"] == 4 and usage["event_count"] == 4
    close = send(record, run, kind="session_close", data=body(
        "session_close", turn_count=0, entry_count=0, event_count=5, inventories_complete=True, meter_complete=True))
    assert close.status == "written" and "sequence_gap" not in close.missing and "count_mismatch" not in close.missing
    assert send(record, run, session=other).status == "written"      # the other session is not closed by it


# -- with the record off the typed path creates nothing at all ---------------------------------------------------------
def test_off_creates_no_file_and_no_folder(home, monkeypatch):
    record = ProjectRecord(PROJECT)
    run = started(record)
    before = sorted(str(p) for p in home.rglob("*"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    assert send(record, run).status == "off"
    assert sorted(str(p) for p in home.rglob("*")) == before


# -- a session writing to many runs: one append reads each listed run once, the target twice ---------------------------
def test_reads_per_append_with_many_runs(home, monkeypatch):
    from g6.harness.workflow import _store
    record = ProjectRecord(PROJECT)
    runs = [started(record, f"origin-{n}") for n in range(6)]
    for run in runs:
        assert send(record, run).status == "written"
    seen, real = [], _store.ChainLedger

    def counting(path, *args, **kwargs):
        seen.append(path.name)
        return real(path, *args, **kwargs)
    monkeypatch.setattr(_store, "ChainLedger", counting)
    assert send(record, runs[0]).status == "written"
    assert len(seen) == len(runs) + 1 and seen.count(runs[0] + policy.RUN_SUFFIX) == 2
