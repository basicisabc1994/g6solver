"""Generated inability disclosures must not be mistaken for short probe IDs."""
import json
from types import SimpleNamespace

from g6.harness import completion_loop as loop, investigator as inv, patch_report


def exercise(monkeypatch, ident):
    monkeypatch.setattr(inv.time, 'monotonic', lambda: 100.0)

    class Wrapper:
        def __init__(self):
            self.inner = SimpleNamespace(timeout=600)

        @property
        def timeout(self):
            return 600

    session = inv.CompletionSession(Wrapper(), 'codex')
    with session._round_timeouts(30, deadline=130) as allowed:
        assert allowed, 'an unsettable wrapper with a bounded sender must still run'
    notice = session.timeout_not_enforced[0] + ' (round 1)'
    assert 'not enforceable at caller level 0' in notice
    one = inv.ProbeResult(probe=inv.Probe(id=ident, path='tests/two  spaces/test_rule.py',
        kind='symptom', quotes=['add returns the sum'], target='calc.add', rationale='check'),
        quotes_verified=False, base='failed', patch='failed', receipts=inv.Receipts(base='b', patch='p'),
        written_by='investigator', round=1).model_dump(mode='json')
    report = inv.InvestigationReport(results=[one], not_reached=[notice, 'no variant probes executed'])
    original = report.model_dump(mode='json')
    token = loop._STOP_INVESTIGATION.set({'report': report})
    try:
        prefix = json.loads(loop._reproduction_prefix().split('\n', 2)[2])
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    displays = [' '.join(prefix['not_reached']), report.markdown(),
                '\n'.join(patch_report._investigated(original))]
    assert report.model_dump(mode='json') == original
    for text in displays:
        assert notice in text, 'independent timeout disclosure was discarded as a probe reference'
        assert 'no variant probes executed' in text


def test_short_omitted_id_preserves_independent_disclosures(monkeypatch):
    exercise(monkeypatch, 'a')


def test_control_nonoverlapping_omitted_id_preserves_disclosures(monkeypatch):
    exercise(monkeypatch, 'zzzz')
