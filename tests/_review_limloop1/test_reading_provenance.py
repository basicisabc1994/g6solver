"""Candidate traces for an outside run; local pytest is sandbox-limited.

Only public BudgetMeter/OperatorStore calls, synthetic readings and one clock.
No production repair is installed by this file.
"""
from datetime import UTC, datetime, timedelta

import pytest

from g6.operator.store import OperatorStore
from g6.self_maintenance.pacing import AccountReading, BudgetMeter, ProviderWindow

START = datetime(2026, 11, 1, tzinfo=UTC)
NOW = START + timedelta(days=6)
RESET = START + timedelta(days=7)
WINDOW = (ProviderWindow("codex", 100, START, reserve_share=0),)


@pytest.mark.parametrize("delivery", ["equal", "late", "announced"],
                         ids=["candidate-first-delivery-at-catchup", "late-control", "announced-control"])
def test_first_cached_delivery_cannot_establish_capture_order(tmp_path, delivery):
    clock, cached = [NOW], [None]
    path = tmp_path / "operator.db"
    one = OperatorStore(path, clock=lambda: clock[0])
    two = OperatorStore(path, clock=lambda: clock[0])
    try:
        first = BudgetMeter(WINDOW, store=one)
        second = BudgetMeter(WINDOW, store=two, read_account=lambda *_: cached[0])
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted
        clock[0] = NOW + timedelta(minutes=2)
        taken = clock[0]
        cached[0] = AccountReading(used=60, estimated=False, read_at=taken, resets_at=RESET)
        if delivery == "announced":
            second.tell("codex", taken)
        clock[0] -= timedelta(minutes=1)
        assert first.settle(spend, 30) == 30
        clock[0] = taken + (timedelta(seconds=1) if delivery == "late" else timedelta())
        extra = second.reserve("codex", clock[0], 20)
        assert not extra.admitted and extra.used == 90, (
            f"60 captured before 30 settled: used={extra.used}, admitted={extra.admitted}; "
            "matching wall-clock timestamps do not establish capture order")
    finally:
        one.close()
        two.close()


@pytest.mark.parametrize("restart", [False, True], ids=["same-meter-control", "candidate-restart"])
def test_future_reading_cannot_gain_order_after_store_restart(tmp_path, restart):
    clock, cached = [NOW], [None]
    path = tmp_path / "operator.db"
    one = OperatorStore(path, clock=lambda: clock[0])
    two = OperatorStore(path, clock=lambda: clock[0])
    try:
        first = BudgetMeter(WINDOW, store=one)
        second = BudgetMeter(WINDOW, store=two, read_account=lambda *_: cached[0])
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted
        taken = NOW + timedelta(minutes=2)
        clock[0] = taken
        cached[0] = AccountReading(used=60, estimated=False, read_at=taken, resets_at=RESET)
        clock[0] -= timedelta(minutes=1)
        assert first.settle(spend, 30) == 30
        # First heard while its capture time is in the future: it cannot absorb 30.
        assert second.reading("codex", clock[0]).used == 90
        if restart:
            two.close()
            two = OperatorStore(path, clock=lambda: clock[0])
            second = BudgetMeter(WINDOW, store=two, read_account=lambda *_: cached[0])
        clock[0] = taken
        extra = second.reserve("codex", clock[0], 20)
        assert not extra.admitted and extra.used == 90, (
            f"replayed future snapshot after restart: used={extra.used}, admitted={extra.admitted}; "
            "the durable book must retain its lack of ordering evidence")
    finally:
        one.close()
        two.close()


@pytest.mark.parametrize("restart", [False, True], ids=["same-meter-control", "candidate-restart"])
def test_restart_preserves_a_timely_readings_included_charges(tmp_path, restart):
    clock, cached = [NOW], [None]
    path = tmp_path / "operator.db"
    store = OperatorStore(path, clock=lambda: clock[0])
    try:
        meter = BudgetMeter(WINDOW, store=store, read_account=lambda *_: cached[0])
        spend = meter.reserve("codex", clock[0], 30)
        assert spend.admitted and meter.settle(spend, 30) == 30
        clock[0] += timedelta(seconds=1)
        cached[0] = AccountReading(used=60, estimated=False, read_at=clock[0], resets_at=RESET)
        # LEAD NOTE 2026-12-03 (ruling PR-2b): only the reader's own announcement as it takes a reading (tell, as
        # usage.py's account reader does in its refresh) establishes capture order; a plain callback's timestamp
        # cannot, since a cached delivery at clock catch-up looks the same (the first test above). This timely
        # reading therefore announces its capture; the restart property this test exists for is unchanged.
        meter.tell("codex", clock[0])
        assert meter.reading("codex", clock[0]).used == 60
        if restart:
            store.close()
            store = OperatorStore(path, clock=lambda: clock[0])
            meter = BudgetMeter(WINDOW, store=store, read_account=lambda *_: cached[0])
        clock[0] += timedelta(seconds=1)
        extra = meter.reserve("codex", clock[0], 20)
        assert extra.used == 60 and extra.admitted, (
            f"the same 30 already included in the timely 60 is counted again: "
            f"used={extra.used}, admitted={extra.admitted}")
    finally:
        store.close()
