"""Review revwks4, finding 5: one reserve reads the account twice, decides on the first reading and records the second.

``BudgetMeter.reserve`` says everything admission reads, "and so the reading's baseline", is read inside the one
transaction that writes the reservation, "so nothing it was checked against can change before it is written". Since this
commit the store asks the reader a second time inside that transaction, after the ceiling was checked and before the
reservation is written (``reserve_span`` through ``_kept_times`` and ``ask_reader``). What that second read hands back is
recorded as the reading the meter was given (``keep_reading``) and is otherwise dropped: the ceiling is not looked at
again. The builder's ruling names the cost as "a callback with an effect per call sees two calls". The cost is that the two
can disagree, and the first decides.

A reader that reads the account as it is asked (the documented ``read_account(provider, now)``: "what the account says
at now") says 0 used, then 90: 50 is admitted, which with the 90 is 140 of 100.
"""
from datetime import UTC, datetime, timedelta

from g6.operator.store import OperatorStore
from g6.self_maintenance.pacing import AccountReading, BudgetMeter, ProviderWindow

START = datetime(2026, 11, 1, tzinfo=UTC)
RESET = START + timedelta(days=7)
LAST_DAY = START + timedelta(days=6)


def test_a_reserve_is_decided_on_the_reading_its_own_transaction_was_last_given():
    clock = [LAST_DAY]
    store = OperatorStore(":memory:", clock=lambda: clock[0])
    try:
        said = []

        def live(provider, now):
            said.append(0 if not said else 90)             # the owner's own use lands between the two reads
            return AccountReading(used=said[-1], estimated=False, read_at=clock[0], resets_at=RESET)

        meter = BudgetMeter((ProviderWindow("codex", 100, START, reserve_share=0),), store=store, read_account=live)
        spend = meter.reserve("codex", clock[0], 50)
        assert not (spend.admitted and said[-1] == 90), (
            f"the account was read {len(said)} times inside the reserve and said {said}; the last, 90 used, was recorded as "
            f"given to the meter, and {spend.amount:g} more was admitted on the first: 140 of 100")
    finally:
        store.close()
