"""FU3R3-01: the exact pass's Unicode-whitespace search is quadratic."""
import time
import pytest
from g6.harness import investigator as inv

@pytest.mark.parametrize('space', ['\u2003', '\u00a0', ' '], ids=['em-space', 'nbsp', 'ascii-control'])
def test_namespace_whitespace_has_linear_work(monkeypatch, space):
    original = inv._MaskWork
    budgets = []
    class Measured(original):
        def __init__(self, size):
            super().__init__(size)
            budgets.append(self)
    monkeypatch.setattr(inv, '_MaskWork', Measured)
    elapsed, charged = [], []
    for n in (2000, 4000, 8000):
        text = '//?/C:/unrelated' + space * n + '/next'
        samples = []
        for _ in range(3):
            start = time.perf_counter()
            assert inv._public_text(text, ('C:/Review/Person Name/project',), scrub=False) == inv.WITHHELD_FIELD
            samples.append(time.perf_counter() - start)
            # The quadratic search is never cut off by budget exhaustion.
            assert budgets[-1].remaining > 0
        elapsed.append(min(samples))
        charged.append(128 * (len(text) + 1) - budgets[-1].remaining)
    print(repr(space), 'seconds', elapsed, 'charged units', charged)
    assert elapsed[-1] <= 2.6 * elapsed[-2], (elapsed, charged)
