"""Clock-controlled candidate: investigator time belongs inside the Stop hook's total.

No actual model, git mutation, repository copy or confinement override.
"""
from types import SimpleNamespace

import pytest
from g6.core import keys
from g6.harness import completion_defaults as defaults, completion_loop as loop, investigator as inv


class Captured(Exception):
    pass


def exercise(tmp_path, monkeypatch, elapsed):
    now, deadlines, budgets = [0.0], [], []
    change = SimpleNamespace(repo=tmp_path, sources=('calc.py',))
    monkeypatch.setattr(keys, 'read', lambda: {})
    monkeypatch.setattr(loop, '_clock', lambda: now[0])
    # LEAD NOTE 2026-12-05 (ruling T1 of follow-up review 3): this fake clock stands for both the loop clock and
    # time.monotonic, as in production where completion_loop._clock IS time.monotonic, so the conversion is the
    # identity here; tests/_review_w3fur3/test_clock_*.py cover the conversion between different origins.
    monkeypatch.setattr(loop, '_monotonic_end', lambda end: end)
    monkeypatch.setattr(loop, '_load', lambda *a, **_: {})
    monkeypatch.setattr(loop.repo_tests, 'checked_repo', lambda *a: tmp_path)
    monkeypatch.setattr(loop.repo_tests, 'change', lambda *a: change)
    monkeypatch.setattr(loop.repo_tests, 'snapshot', lambda *a: {'calc.py': 'same'})
    monkeypatch.setattr(loop.proposer, 'boundary', lambda *a: '')
    monkeypatch.setattr(loop, '_scouts_chosen', lambda: False)
    monkeypatch.setattr(loop, 'scout_host', lambda: None)
    monkeypatch.setattr(loop, 'harness', lambda: object())
    monkeypatch.setattr(defaults, 'investigator_factory', lambda *a: object())

    def investigate(*a, **kw):
        budgets.append(kw['budget'])
        now[0] += elapsed
        return inv.InvestigationReport(stop_reason='wall-clock limit')

    def review_round(*args):
        deadlines.append(args[-1])
        raise Captured

    def cegis(*a, **kw):
        kw['runner'].check()
        raise AssertionError('review_round was not reached')

    monkeypatch.setattr(inv, 'investigate', investigate)
    monkeypatch.setattr(loop, 'review_round', review_round)
    monkeypatch.setattr(loop, 'cegis', cegis)
    token = loop._STOP_INVESTIGATION.set({})
    try:
        with defaults.client_scope('openai:codex', str(tmp_path), 'add returns the sum'):
            with pytest.raises(Captured):
                loop._advance_inner(tmp_path, 'add returns the sum', 'HEAD', tmp_path / 'session',
                                    None, object(), '', True, '')
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    # LEAD NOTE 2026-12-04 (follow-up ruling F2): the investigation now receives the entry-anchored loop end as
    # an absolute ceiling (here the clock starts at 0 and loading takes no time), beside its own wall budget.
    assert len(budgets) == 1 and budgets[0].deadline == loop.STOP_S - loop.REVIEW_S
    assert elapsed <= budgets[0].wall_s <= loop.REVIEW_S / 3
    return deadlines[0] + loop.REVIEW_S


def test_slow_investigation_fits_codex_stop_hook_limit(tmp_path, monkeypatch):
    final_deadline = exercise(tmp_path, monkeypatch, 180.0)
    assert final_deadline <= loop.STOP_S + 120, 'investigation pushed reserved final review beyond Codex hook timeout'


def test_control_immediate_investigation_fits_codex_stop_hook_limit(tmp_path, monkeypatch):
    assert exercise(tmp_path, monkeypatch, 0.0) <= loop.STOP_S + 120
