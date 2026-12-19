"""Lead copy (ruling R3-3) of the candidate: preparation can leave less time than the independent investigation budget.

No real waits, host, git mutation, execution, or confinement substitution.
The control has identical preparation and an immediately returning investigation.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from g6.core import keys
from g6.core.llm import NoModel
from g6.harness import completion_defaults as defaults, completion_loop as loop, investigator as inv


def exercise(tmp_path, monkeypatch, elapsed):
    from g6.harness import codex_hooks, verification_proposer
    from g6.mcp import review_standard
    from g6.workforce import patch_checks

    class EndOfLoop(Exception):
        pass

    now, loop_ends, final_ends = [0.0], [], []
    change = SimpleNamespace(repo=tmp_path, sources=('calc.py',))
    monkeypatch.setattr(keys, 'read', lambda: {})
    monkeypatch.setattr(loop, '_clock', lambda: now[0])
    # LEAD NOTE 2026-12-05 (ruling T1 of follow-up review 3): this fake clock stands for both the loop clock and
    # time.monotonic, as in production where completion_loop._clock IS time.monotonic, so the conversion is the
    # identity here; tests/_review_w3fur3/test_clock_*.py cover the conversion between different origins.
    monkeypatch.setattr(loop, '_monotonic_end', lambda end: end)

    def load(*args, **_):
        now[0] += loop.STOP_S - loop.REVIEW_S - 10
        return {}

    monkeypatch.setattr(loop, '_load', load)
    monkeypatch.setattr(loop.repo_tests, 'checked_repo', lambda *args: tmp_path)
    monkeypatch.setattr(loop.repo_tests, 'change', lambda *args: change)
    monkeypatch.setattr(loop.repo_tests, 'snapshot', lambda *args: {'calc.py': 'same'})
    monkeypatch.setattr(loop.proposer, 'boundary', lambda *args: '')
    monkeypatch.setattr(loop, '_scouts_chosen', lambda: False)
    monkeypatch.setattr(loop, 'scout_host', lambda: None)
    monkeypatch.setattr(loop, 'harness', lambda: object())
    monkeypatch.setattr(defaults, 'investigator_factory', lambda *args: object())

    def investigate(*args, **kwargs):
        # LEAD NOTE 2026-12-04 (ruling R3-3): the investigation's wall budget is what remains of the anchored Stop
        # allowance (here 10 s), and an investigation stops at its wall budget; it is no longer a fixed 180 s.
        wall = kwargs['budget'].wall_s
        assert 0 < wall <= min(180, loop.REVIEW_S / 3, 10)
        now[0] += min(elapsed, wall)
        return inv.InvestigationReport(stop_reason='wall-clock limit')

    def review_round(*args):
        loop_ends.append(args[-1])
        now[0] = max(now[0], args[-1])  # A deadline already passed cannot rewind the clock.
        raise EndOfLoop

    def cegis(*args, **kwargs):
        kwargs['runner'].check()
        pytest.fail('review round not reached')

    monkeypatch.setattr(inv, 'investigate', investigate)
    monkeypatch.setattr(loop, 'review_round', review_round)
    monkeypatch.setattr(loop, 'cegis', cegis)
    monkeypatch.setattr(verification_proposer, 'default_caller', NoModel)
    # LEAD NOTE 2026-12-06: 340653ba moved the function to review_standard; stand-in follows it
    monkeypatch.setattr(review_standard, 'reviewed', lambda *args, **kwargs:
                        {'assessment': {'report': 'offline review'}})
    monkeypatch.setattr(patch_checks, 'review_change', lambda *args, **kwargs:
                        final_ends.append(kwargs['deadline']) or {})
    token = loop._STOP_INVESTIGATION.set({})
    try:
        with defaults.client_scope('openai:codex', str(tmp_path), 'add returns the sum'):
            with pytest.raises(EndOfLoop):
                loop._advance_inner(tmp_path, 'add returns the sum', 'HEAD', tmp_path / 'session',
                                    None, object(), '', True, '')
            loop._final_review(tmp_path, 'add returns the sum', 'HEAD')
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    assert loop_ends == [loop.STOP_S - loop.REVIEW_S]
    codex_timeout = codex_hooks.configuration()['hooks']['Stop'][0]['hooks'][0]['timeout']
    config = json.loads((Path(__file__).resolve().parents[2] / 'plugins/g6/hooks/hooks.json').read_text(encoding='utf-8'))
    claude_timeout = min(hook['timeout'] for group in config['hooks']['Stop'] for hook in group['hooks'])
    assert final_ends[0] <= claude_timeout
    assert final_ends[0] <= codex_timeout, 'late investigation puts the final reserve past the Codex hook timeout'


def test_late_investigation_preserves_both_hook_limits(tmp_path, monkeypatch):
    exercise(tmp_path, monkeypatch, 180.0)


def test_control_immediate_investigation_after_same_preparation(tmp_path, monkeypatch):
    exercise(tmp_path, monkeypatch, 0.0)
