"""Unexecuted candidate traces after the lane hit the sandbox's basetemp denial.

Synthetic account replies only; no host, model, network, or git commands.
"""
from datetime import UTC, datetime, timedelta

import pytest

from g6.operator.store import OperatorStore
from g6.self_maintenance.pacing import BudgetMeter, ProviderWindow
from g6.self_maintenance.usage import AccountReader

START = datetime(2026, 11, 1, tzinfo=UTC)
NOW = START + timedelta(days=6)
RESET = START + timedelta(days=7)
WINDOW = (ProviderWindow("codex", 100, START, reserve_share=0),)


def reply(percent):
    return {"ordinaryUsageAllowed": True, "rateLimits": {"primary": {
        "usedPercent": percent, "windowDurationMins": 10080,
        "resetsAt": RESET.timestamp()}}}


@pytest.mark.parametrize("restart", [False, True], ids=["same-process", "reopened"])
@pytest.mark.parametrize("collision", [False, True], ids=["distinct-time-control", "candidate-shared-time"])
def test_cached_reader_cannot_borrow_another_readings_capture(tmp_path, collision, restart):
    clock = [NOW]
    path = tmp_path / "operator.db"
    one = OperatorStore(path, clock=lambda: clock[0])
    two = OperatorStore(path, clock=lambda: clock[0])
    try:
        first = BudgetMeter(WINDOW, store=one)
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted
        taken = NOW + timedelta(minutes=2)
        clock[0] = taken
        cached = AccountReader(WINDOW, ask={"codex": lambda: reply(60)})
        cached.refresh(taken)  # unbound, hence no capture announcement
        clock[0] = taken - timedelta(minutes=1)
        assert first.settle(spend, 30) == 30
        clock[0] = taken if collision else taken + timedelta(seconds=1)
        live = AccountReader(WINDOW, ask={"codex": lambda: reply(90)})
        live_meter = BudgetMeter(WINDOW, store=two, read_account=live)
        live.refresh(clock[0])  # a different, newly captured figure includes the 30
        assert live_meter.reading("codex", clock[0]).used == 90
        if restart:
            two.close()
            two = OperatorStore(path, clock=lambda: clock[0])
        replay = BudgetMeter(WINDOW, store=two, read_account=cached)
        extra = replay.reserve("codex", clock[0], 20)
        assert extra.used == 90 and not extra.admitted, (
            f"cached 60 predates the 30; another snapshot must not lend it provenance: "
            f"used={extra.used}, admitted={extra.admitted}")
    finally:
        one.close()
        two.close()


@pytest.mark.parametrize("restart", [False, True], ids=["same-process", "reopened"])
@pytest.mark.parametrize("rollback", [False, True], ids=["equal-clock-control", "candidate-rollback-during-fetch"])
def test_real_refresh_announces_before_a_later_charge_can_be_backdated(tmp_path, rollback, restart):
    clock = [NOW]
    path = tmp_path / "operator.db"
    one = OperatorStore(path, clock=lambda: clock[0])
    two = OperatorStore(path, clock=lambda: clock[0])
    try:
        first = BudgetMeter(WINDOW, store=one)
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted
        taken = NOW + timedelta(minutes=2)
        clock[0] = taken

        def ask():
            answer = reply(60)  # account snapshot is taken while the 30 is still open
            if rollback:
                clock[0] -= timedelta(minutes=1)
            assert first.settle(spend, 30) == 30
            return answer

        reader = AccountReader(WINDOW, ask={"codex": ask})
        meter = BudgetMeter(WINDOW, store=two, read_account=reader)
        reader.refresh(taken)  # its real announcement happens only after ask returns
        snapshot = reader.readings["codex"]
        assert not snapshot.unread and snapshot.read_at == taken
        if restart:
            two.close()
            two = OperatorStore(path, clock=lambda: clock[0])
            meter = BudgetMeter(WINDOW, store=two, read_account=lambda *_: snapshot)
        clock[0] = taken + timedelta(seconds=1)
        extra = meter.reserve("codex", clock[0], 20)
        assert extra.used == 90 and not extra.admitted, (
            f"60 fetched before 30 settled must remain additive across delivery: "
            f"used={extra.used}, admitted={extra.admitted}")
    finally:
        one.close()
        two.close()


@pytest.mark.parametrize("restart", [False, True], ids=["same-process", "reopened"])
def test_real_refresh_preserves_included_charges_control(tmp_path, restart):
    """Exercise the product reader, rather than the corrected acceptance callback."""
    clock = [NOW]
    path = tmp_path / "operator.db"
    store = OperatorStore(path, clock=lambda: clock[0])
    try:
        reader = AccountReader(WINDOW, ask={"codex": lambda: reply(60)})
        first = BudgetMeter(WINDOW, store=store)
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted and first.settle(spend, 30) == 30
        meter = BudgetMeter(WINDOW, store=store, read_account=reader)
        clock[0] += timedelta(seconds=1)
        reader.refresh(clock[0])
        snapshot = reader.readings["codex"]
        assert meter.reading("codex", clock[0]).used == 60
        if restart:
            store.close()
            store = OperatorStore(path, clock=lambda: clock[0])
            meter = BudgetMeter(WINDOW, store=store, read_account=lambda *_: snapshot)
        extra = meter.reserve("codex", clock[0], 20)
        assert extra.used == 60 and extra.admitted
    finally:
        store.close()
