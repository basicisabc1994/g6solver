"""No original supplied: a failed limit note must not admit another request."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from g6.metaharness.loop import ShadowLoop
from g6.operator.store import OperatorStore
from g6.self_maintenance.pacing import BudgetMeter, ProviderWindow


@pytest.mark.parametrize("failure", [None, OSError, RuntimeError], ids=["control", "io-error", "unexpected-error"])
def test_a_provider_limit_stands_even_if_its_note_cannot_be_written(failure):
    start = datetime(2026, 11, 1, tzinfo=UTC)
    now, until = start + timedelta(days=6), start + timedelta(days=7)
    # ADAPTED: OperatorStore fixture uses explicit close, not a context manager.
    store = OperatorStore(":memory:", clock=lambda: now)
    try:
        meter = BudgetMeter((ProviderWindow("codex", 100, start, reserve_share=0),), store=store)
        assert meter.reserve("codex", now, 1).admitted
        notes = []

        def note(provider, ends, tick):
            # Witness the order at the actual note boundary, including the passing control.
            assert not meter.reserve(provider, now, 1).admitted
            notes.append((provider, ends, tick))
            if failure is not None:
                raise failure("injected note failure")

        loop = ShadowLoop.__new__(ShadowLoop)
        loop.meter = meter
        loop.log = SimpleNamespace(limit=note)
        loop.requests = SimpleNamespace(closed=SimpleNamespace(tick="limit-tick"))
        loop._keep_limit("codex", until)
        assert notes == [("codex", until.isoformat(), "limit-tick")]
        refused = meter.reserve("codex", now, 1)
        assert not refused.admitted and refused.wait_until == until
    finally:
        store.close()
