# SPDX-License-Identifier: Apache-2.0
"""Second independent review, part 2: the accounting file, lifetimes, and what one damaged or racing run does."""
from tests.host_guard import restore_host_guard  # LEAD NOTE 2026-12-06: undo() also undid the autouse no_real_host_program guard; restore it
import json
import pathlib
from datetime import UTC, datetime, timedelta

from g6.harness.workflow import _store, lifecycle, policy, session_store, typed_writer
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import session_path
from tests.workflow.kit import OTHER_TASK, PROJECT, T0, TASK, at, event, started
from tests.workflow.w5_contract_fixture import sample

SESSION, OTHER_SESSION = "c" * 64, "e" * 64
COMMON = ("w_version", "session_id", "seq", "phase")


def body(kind, **changes):
    payload = {k: v for k, v in sample(kind).items() if k not in COMMON}
    payload.update(changes)
    return payload


def send(record, run, *, kind="hook_observed", data=None, session=SESSION, task=TASK, **kwargs):
    return typed_writer.append_typed(record, task, run, kind, session_id=session, phase="unknown",
                                     data=body(kind) if data is None else data, **kwargs)


def usage_path(record, session=SESSION):
    return session_path(record, session).with_name(session + policy.SESSION_ACCOUNTING)


def index(record, session=SESSION):
    path = session_path(record, session)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def damage(path):
    path.write_bytes(path.read_bytes() + b"{damaged\n")


# -- V-8 (rules 6, 8): a removal that stops between the two files leaves an index the writer refuses for good ----------
def test_v8_the_index_and_its_accounting_go_together_or_not_at_all(home, monkeypatch):
    record = ProjectRecord(PROJECT)
    run = started(record)
    other = started(record, "session-b", task=OTHER_TASK)
    assert send(record, run).status == "written"
    real = pathlib.Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name == SESSION + policy.SESSION_SUFFIX:        # the index is open elsewhere (a scanner, a backup)
            raise PermissionError("in use")
        return real(self, *args, **kwargs)
    monkeypatch.setattr(pathlib.Path, "unlink", unlink)
    # Lead, ruling D-1 (2026-11-30): a deletion whose session file could not be removed did not finish, so its reply
    # is "incomplete". The review asserted "deleted" here because that is what the stage then said; the claim this
    # test makes is the last line (the pair stays together and the session can go on).
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")["status"] == "incomplete"
    monkeypatch.undo()
    restore_host_guard(monkeypatch)  # LEAD NOTE 2026-12-06: undo() also undid the autouse no_real_host_program guard; restore it
    monkeypatch.setenv("G6_HOME", str(home))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    kept = (session_path(record, SESSION).exists(), usage_path(record).exists())
    later = send(record, other, task=OTHER_TASK)                # the same session goes on in the task that is kept
    assert kept[0] == kept[1] and later.status == "written", (kept, later)


# -- V-9 (rule 8): one damaged run anywhere in the project keeps every expired session index ---------------------------
def test_v9_a_damaged_run_elsewhere_does_not_keep_an_expired_session_index(home):
    record = ProjectRecord(PROJECT)
    run = started(record)
    assert send(record, run, at=at()).status == "written"
    other = started(record, "session-b", task=OTHER_TASK)
    damage(record.run_chain(OTHER_TASK, other).path)
    lifecycle.expire(PROJECT, now=max(T0, datetime.now(UTC)) + timedelta(days=400))
    assert not record.run_chain(TASK, run).exists()             # the session's one event went with its run
    assert not session_path(record, SESSION).exists() and not usage_path(record).exists()


# -- V-10 (rule 6): a damaged run the session once wrote to stops it everywhere ----------------------------------------
def test_v10_a_damaged_run_the_session_left_does_not_stop_it_in_another_task(home):
    record = ProjectRecord(PROJECT)
    first = started(record)
    second = started(record, "session-b", task=OTHER_TASK)
    assert send(record, first).status == "written"
    assert send(record, second, task=OTHER_TASK).status == "written"
    damage(record.run_chain(TASK, first).path)
    assert record.append(event(second, "legacy_kind", "still", task=OTHER_TASK, data={"count": 1}))
    result = send(record, second, task=OTHER_TASK)
    assert result.status == "written", result


# -- V-11 (rule 3): two sessions racing on one event id: the loser spends a position and is not told why ---------------
def test_v11_the_loser_of_a_race_for_one_event_id_spends_no_position(home, monkeypatch):
    record = ProjectRecord(PROJECT)
    run = started(record)
    real, won = typed_writer.reserve_sequence, []

    def racing(rec, session, task, **kwargs):
        if session == OTHER_SESSION and not won:                # the other session's writer gets to the chain first:
            won.append(send(record, run, occurrence_id="d" * 64, session=SESSION))   # its gate is its own
        return real(rec, session, task, **kwargs)
    monkeypatch.setattr(typed_writer, "reserve_sequence", racing)
    loser = send(record, run, occurrence_id="d" * 64, session=OTHER_SESSION)
    assert won[0].status == "written" and loser.status == "missing"
    spent = (index(record, OTHER_SESSION) or {"next_seq": 0})["next_seq"]
    assert loser.missing == ("event_id_conflict",) and spent == 0, (loser.missing, spent)


# -- V-12 (cost): expiry reads the whole project once more for every session index that has no retained event ----------
def _reads(monkeypatch):
    seen, real = [], _store.ChainLedger

    def counting(path, *args, **kwargs):
        seen.append(path)
        return real(path, *args, **kwargs)
    monkeypatch.setattr(_store, "ChainLedger", counting)
    return seen


def test_v12_expiry_does_not_reread_the_project_for_every_session_index(home, monkeypatch):
    record = ProjectRecord(PROJECT)
    run = started(record)
    for n in range(3):
        assert record.append(event(run, "legacy_kind", f"n{n}", data={"count": n}))
    moment = datetime.now(UTC) + timedelta(days=1)              # nothing is old: nothing is removed
    seen = _reads(monkeypatch)
    lifecycle.expire(PROJECT, now=moment)
    alone = len(seen)
    for n in range(8):                                          # eight sessions that reserved and wrote no event
        session_store.reserve_sequence(record, f"{n:064x}", TASK)
    del seen[:]
    lifecycle.expire(PROJECT, now=moment)
    assert len(seen) <= alone + 2, (alone, len(seen))


# -- V-13 (rule 5): after the storage marker, smaller facts are still taken, and later omissions leave no trace --------
def test_v13_ordinary_facts_stop_once_the_storage_marker_is_written(home, monkeypatch):
    from g6.harness.workflow.record import Ref
    record = ProjectRecord(PROJECT)
    run = started(record)
    digests = [f"{n:064x}" for n in range(50)]
    large = dict(kind="score_dimension", data=body("score_dimension", receipt_events=digests),
                 refs=tuple(Ref("receipt", d, d) for d in digests))
    first = send(record, run, **large)
    assert first.status == "written"
    one = json.loads(usage_path(record).read_text(encoding="utf-8"))["new_bytes"]       # one large fact, as charged
    monkeypatch.setattr(typed_writer, "MAX_BYTES", typed_writer.RESERVE_BYTES + 2 * one - 1)
    assert send(record, run, **large).missing == ("storage_limit",)                     # the second does not fit
    small = send(record, run)                                                           # a fact a tenth the size
    again = send(record, run, **large)
    markers = [e for e in record.events() if e.kind == "limit_reached"]
    assert len(markers) == 1 and again.missing == ("storage_limit",)
    # the contract: "Ordinary facts stop at the ordinary bound. One limit_reached records omitted facts"
    assert small.status == "missing" and small.missing == ("storage_limit",), (small.status, small.seq,
                                                                               markers[0].data["seq"])
