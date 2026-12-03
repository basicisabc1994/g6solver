"""Review 4, finding LC4-4: expiry decides from a read it no longer holds, then removes the whole chain.

`_expire_chain_files` (lifecycle.py:757-761) reads a chain's entries under the chain's lock, releases it, and only then
removes the chain's files with `_remove`, which takes no lock. The expiry's receipt lock is not taken by any writer.
A decision the person records in that gap (another G6 process: the dismissal dialog) is written to the old chain and
removed with it. The same pattern holds for a run (expire: `record.events` then `_remove(_run_files(...))`) and for a
task's annotations. The policy: "A chained file is removed whole once its newest entry is past its period."

The interleaving is placed exactly in that gap: after the read, at the call that removes the files.
"""
import hashlib
import threading
from datetime import UTC, datetime, timedelta

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.decisions import Decisions
from g6.harness.workflow.record import ProjectRecord, format_time


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc4 expiry race project")
TASK = sha("lc4 expiry race task")
OLD, FRESH = sha("old suggestion"), sha("fresh suggestion")


def setup():
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    long_ago = format_time(datetime.now(UTC) - timedelta(days=400))
    Decisions(PROJECT).record(OLD, "dismissed", task=TASK, scope="project", by="person", at=long_ago)
    return record


def dismiss_fresh():
    Decisions(PROJECT).record(FRESH, "dismissed", task=TASK, scope="project", by="person",
                              at=format_time(datetime.now(UTC)))


def test_lc4_4_a_decision_recorded_while_expiry_runs_is_not_removed_with_the_old_chain(home, monkeypatch):
    # LEAD NOTE 2026-12-01 (ruling LC4-4: expiry now holds the chain's lock through its removal): the other process
    # runs on its own thread, started at the same point. Called inline it could only fail on the lock expiry holds;
    # on a thread it waits for that lock, as a second process would, then records into a new chain.
    record = setup()
    real = lifecycle._remove
    done = []

    def remove(paths):
        paths = list(paths)
        if not done and any(p == record.root / policy.DECISIONS for p in paths):
            done.append(threading.Thread(target=dismiss_fresh))  # the person dismisses in another G6 process
            done[0].start()
            # LEAD NOTE 2026-12-01 (follow-up review 1, FU1-3): give the other process a window while expiry is
            # still inside; without the chain lock the dismissal lands here and expiry removes it.
            done[0].join(timeout=2.0)
        return real(paths)
    monkeypatch.setattr(lifecycle, "_remove", remove)
    lifecycle.expire(PROJECT)
    assert done
    done[0].join(timeout=60)
    assert not done[0].is_alive()
    held = [body["intervention"] for body in Decisions(PROJECT).held(task=TASK)]
    assert FRESH in held, f"the fresh dismissal is gone after expiry; held: {held}"


def test_lc4_4_control_a_decision_recorded_before_expiry_keeps_the_chain(home):
    setup()
    dismiss_fresh()
    lifecycle.expire(PROJECT)
    held = [body["intervention"] for body in Decisions(PROJECT).held(task=TASK)]
    assert held == [OLD, FRESH]


def test_lc4_4_control_an_old_chain_alone_expires(home):
    record = setup()
    lifecycle.expire(PROJECT)
    assert not (record.root / policy.DECISIONS).exists()
    assert Decisions(PROJECT).held(task=TASK) == []
