"""F1: investigator IDs also reach the top-level reply's warning card."""
import time
from types import SimpleNamespace

from g6.core import keys
from g6.harness import authority, completion_loop as loop, investigator as inv, patch_review


def exercise(tmp_path, monkeypatch, ident):
    monkeypatch.setattr(keys, 'read', lambda: {})
    one = inv.ProbeResult(probe=inv.Probe(id=ident, kind='symptom', path='tests/test_rule.py',
        quotes=['add returns the sum'], target='calc.add', rationale='check'), quotes_verified=True,
        base='failed', patch='failed', receipts=inv.Receipts(base='b', patch='p'),
        written_by='investigator', round=1).model_dump(mode='json')
    reading = authority.classify(one, requirement='task', admitted=False, receipts_matched=False)
    assert reading['disposition'] == 'question'
    reply = patch_review._reply(SimpleNamespace(repo=tmp_path, base_commit='base', files=()), [],
        [dict(stage='evidence', code=reading['code'], detail=reading['detail'])], [], [], [], [], {}, {}, [],
        'a' * 64, '', None, time.monotonic())
    return reply['warning_card']['message']


def test_warning_card_masks_model_id_omitted_from_investigated(tmp_path, monkeypatch):
    ident = 'ghp_' + 'c' * 24
    assert loop._seen(ident).masked() != ident
    assert ident not in exercise(tmp_path, monkeypatch, ident), 'warning card re-displays omitted model ID'


def test_control_plain_model_id_remains_in_warning_card(tmp_path, monkeypatch):
    assert 'rule: base failed; patch failed' in exercise(tmp_path, monkeypatch, 'rule')
