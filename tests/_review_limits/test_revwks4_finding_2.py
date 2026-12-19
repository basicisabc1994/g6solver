"""Review revwks4, finding 2: a charge another meter on the same store writes after a reading was taken is read as inside it.

The repair of review wksfu3's finding 1 tells the store of a reading when the meter that holds it is asked
(``BudgetMeter._account`` through ``OwnerScope.ask_reader``), and rests ``settled > read_at`` on the argument that every
stamp written after a reading reached the meter is a microsecond past it. That holds for the one meter that holds the
reading. A second meter on the same file (a second process; nothing in the store ties a file to one meter) stamps by what
is recorded when it settles, and the reading the first one holds is recorded only when that one is next asked. So the
class of wks4 finding 3, wksfu2 finding 11 and wksfu3 finding 1 is open for two meters:

* in the reading's own instant (the builder's ruling keeps ``settled == read_at`` inside the reading);
* with the shared clock set back between the reading and the settlement.

60 was read while 30 was still open; the 30 is then settled by the other meter; 20 more is 110 of 100.
One shared fake clock, plain values, public calls only.
"""
from datetime import UTC, datetime, timedelta

import pytest

from g6.operator.store import OperatorStore
from g6.self_maintenance.pacing import AccountReading, BudgetMeter, ProviderWindow

START = datetime(2026, 11, 1, tzinfo=UTC)
RESET = START + timedelta(days=7)
LAST_DAY = START + timedelta(days=6)


def _meter(store, read_account):
    return BudgetMeter((ProviderWindow("codex", 100, START, reserve_share=0),), store=store, read_account=read_account)


@pytest.mark.parametrize("reset", [RESET, None], ids=["with a reset", "with no reset"])
@pytest.mark.parametrize("order", ["in the reading's own instant", "with the clock set back"])
def test_a_charge_settled_by_another_meter_after_a_reading_was_taken_goes_on_top_of_it(tmp_path, order, reset):
    clock = [LAST_DAY]
    path = tmp_path / "operator.db"
    one, two = OperatorStore(path, clock=lambda: clock[0]), OperatorStore(path, clock=lambda: clock[0])
    try:
        held_by_one = [AccountReading(used=0, estimated=False, read_at=clock[0], resets_at=reset)]
        held_by_two = [None]
        first, second = _meter(one, lambda *_: held_by_one[0]), _meter(two, lambda *_: held_by_two[0])
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted
        clock[0] += timedelta(minutes=2)
        taken = clock[0]
        held_by_two[0] = AccountReading(used=60, estimated=False, read_at=taken, resets_at=reset)   # the 30 is still open
        if order == "with the clock set back":
            clock[0] -= timedelta(minutes=1)
        assert first.settle(spend, 30) == 30               # written after the reading was taken, by the other meter
        clock[0] = taken + timedelta(seconds=1)
        extra = second.reserve("codex", clock[0], 20)
        assert not extra.admitted, (f"60 read, 30 charged after that reading, and 20 more is 110 of 100; the meter used "
                                    f"{extra.used:g} and admitted {extra.amount:g}")
    finally:
        one.close()
        two.close()
