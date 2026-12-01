"""Review 4 pin (passes on 4d94b6e9): mutant S3 (`_store.py:248`, `Chain.keep` locks another path) survived the
workflow and earlier review tests. The contract: "Busy chain locks and failed rewrites never authorise whole-file
removal"; a rewrite must hold the chain's own lock, or an append made meanwhile is lost."""
import hashlib
import threading
from datetime import UTC, datetime

from g6.harness.workflow import lifecycle
from g6.harness.workflow.feedback import FeedbackStore
from g6.harness.workflow.record import ProjectRecord
from g6.workforce.receipt_store import _locked


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc4 pins project")
TASK = sha("lc4 pins task")


def test_pin_s3_a_strip_waits_for_the_chain_lock_and_keeps_the_chain_when_it_stays_busy(home):
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    store = FeedbackStore(PROJECT)
    store.opt("out", by="person", at="2026-11-01T00:00:00Z", via="corrections")
    store.reserve_invitation(TASK, now=datetime(2026, 11, 2, tzinfo=UTC))
    before = [e["kind"] for e in store.entries()]
    release, held = threading.Event(), threading.Event()

    def hold():                                     # another G6 process holds the feedback chain
        with _locked(store._chain.path):
            held.set()
            release.wait(60)
    holder = threading.Thread(target=hold, daemon=True)
    holder.start()
    assert held.wait(5)
    try:
        reply = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")
    finally:
        release.set()
        holder.join(10)
    assert reply["status"] == "incomplete", reply
    assert [e["kind"] for e in store.entries()] == before == ["opt", "invited"]
