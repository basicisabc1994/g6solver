"""Review 3 candidates, unexecuted after the common pytest basetemp denial.

Only synthetic account replies, local stores and controlled threads; no hosts.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event

import pytest

from g6.operator.store import OperatorStore
from g6.self_maintenance.pacing import BudgetMeter, ProviderWindow
from g6.self_maintenance.usage import AccountReader

START = datetime(2026, 11, 1, tzinfo=UTC)
NOW = START + timedelta(days=6)
RESET = START + timedelta(days=7)
WINDOWS = (ProviderWindow("codex", 100, START, reserve_share=0),)


def reply(percent, minutes=10080):
    return {"ordinaryUsageAllowed": True, "rateLimits": {"primary": {
        "usedPercent": percent, "windowDurationMins": minutes,
        "resetsAt": RESET.timestamp()}}}


@pytest.mark.parametrize("restart", [False, True], ids=["same-process", "reopened"])
@pytest.mark.parametrize("next_reply", ["failed-fetch-control", "new-week-control", "candidate-no-week"])
def test_retaining_an_exact_figure_preserves_its_capture(tmp_path, next_reply, restart):
    """A limit-only update retains the exact figure and must retain its included charges."""
    clock = [NOW]
    path = tmp_path / "operator.db"
    store = OperatorStore(path, clock=lambda: clock[0])
    try:
        first = BudgetMeter(WINDOWS, store=store)
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted and first.settle(spend, 30) == 30
        answers = [reply(60)]
        reader = AccountReader(WINDOWS, ask={"codex": lambda: answers[0]})
        meter = BudgetMeter(WINDOWS, store=store, read_account=reader)
        clock[0] += timedelta(seconds=1)
        reader.read_now(clock[0])
        original = reader.readings["codex"]
        assert meter.reading("codex", clock[0]).used == 60
        answers[0] = ({} if next_reply == "failed-fetch-control" else
                      reply(60) if next_reply == "new-week-control" else reply(10, minutes=300))
        clock[0] += timedelta(minutes=16)
        reader.refresh(clock[0])
        retained = reader.readings["codex"]
        assert retained.used == 60 and not retained.estimated and not retained.unread
        if next_reply != "new-week-control":
            assert retained.read_at == original.read_at  # still the original figure, not a new capture
        if restart:
            store.close()
            store = OperatorStore(path, clock=lambda: clock[0])
            meter = BudgetMeter(WINDOWS, store=store, read_account=lambda *_: retained)
        extra = meter.reserve("codex", clock[0], 20)
        assert extra.used == 60 and extra.admitted, (
            f"the retained 60 already includes the 30; used={extra.used}, admitted={extra.admitted}")
    finally:
        store.close()


@pytest.mark.parametrize("restart", [False, True], ids=["same-process", "reopened"])
@pytest.mark.parametrize("overlap", [False, True], ids=["single-fetch-control", "candidate-overlapping-fetch"])
def test_each_fetch_keeps_its_own_settlement_barrier(tmp_path, overlap, restart):
    """A later refresh must not lend its pre-fetch position to an older in-flight snapshot."""
    clock = [NOW]
    path = tmp_path / "operator.db"
    one = OperatorStore(path, clock=lambda: clock[0])
    two = OperatorStore(path, clock=lambda: clock[0])
    captured, release = Event(), Event()
    try:
        first = BudgetMeter(WINDOWS, store=one)
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted
        taken = NOW + timedelta(minutes=2)
        clock[0] = taken

        def ask():
            if not captured.is_set():
                snapshot = reply(60)  # the 30 has not settled into this snapshot
                captured.set()
                assert release.wait(10), "test did not release the first fetch"
                return snapshot
            return reply(90)  # a different fetch after settlement

        reader = AccountReader(WINDOWS, ask={"codex": ask})
        meter = BudgetMeter(WINDOWS, store=two, read_account=reader)
        with ThreadPoolExecutor(max_workers=1) as pool:
            outer = pool.submit(reader.refresh, taken)
            try:
                assert captured.wait(10), "first fetch did not start"
                clock[0] = taken - timedelta(minutes=1)
                assert first.settle(spend, 30) == 30
                if overlap:
                    reader.read_now(clock[0])
                    assert reader.readings["codex"].used == 90
            finally:
                release.set()
            outer.result(timeout=10)
        snapshot = reader.readings["codex"]
        assert snapshot.used == 60 and snapshot.read_at == taken
        if restart:
            two.close()
            two = OperatorStore(path, clock=lambda: clock[0])
            meter = BudgetMeter(WINDOWS, store=two, read_account=lambda *_: snapshot)
        clock[0] = taken + timedelta(seconds=1)
        extra = meter.reserve("codex", clock[0], 20)
        assert extra.used == 90 and not extra.admitted, (
            f"60 fetched before 30 settled must stay additive; used={extra.used}, admitted={extra.admitted}")
    finally:
        release.set()
        one.close()
        two.close()
