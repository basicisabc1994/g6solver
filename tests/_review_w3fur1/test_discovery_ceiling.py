"""F2: do not continue wrapper discovery once an earlier lookup used the allowance."""
import pytest
from g6.harness import investigator as inv


def exercise(monkeypatch, delay):
    now, reads, sends = [100.0], [], []
    monkeypatch.setattr(inv.time, 'monotonic', lambda: now[0])

    class Leaf:
        timeout = 600

        @property
        def inner(self):
            reads.append(now[0])
            now[0] += 1
            return None

    leaf = Leaf()

    class Outer:
        timeout = 600

        @property
        def inner(self):
            now[0] += delay
            return leaf

    outer = Outer()
    session = inv.CompletionSession(outer, 'codex')
    try:
        with session._round_timeouts(5, deadline=105.0):
            sends.append(now[0])
    except inv._RoundRefused:
        pass
    assert outer.timeout == leaf.timeout == 600
    return reads, sends


def test_expired_discovery_does_not_read_next_wrapper(monkeypatch):
    reads, sends = exercise(monkeypatch, 5.0)
    assert reads == [], 'discovery visits another caller after its absolute end'
    assert sends == []


def test_control_discovery_reads_leaf_inside_allowance(monkeypatch):
    assert exercise(monkeypatch, 0.0) == ([100.0], [101.0])
