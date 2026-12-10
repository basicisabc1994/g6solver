"""Review 3: F8 variants - other unknown receipt/journal evidence at every door."""
import base64
import json
import os
from pathlib import Path

import pytest

from g6.cli import setup
from r3_common import install, run, seed, state, tree

STEP = 'Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand'


def damage_evidence(kind):
    target = setup._claude_settings()
    record, _ = setup._statusline_record(target)
    _, journal = setup._statusline_files(target)
    if kind.startswith('receipt'):
        if journal.exists():
            journal.unlink()
        value = json.loads(record.read_bytes())
        if kind == 'receipt-not-json':
            record.write_bytes(record.read_bytes()[:40])
            return
        if kind == 'receipt-missing-installed':
            value.pop('installed')
        elif kind == 'receipt-installed-not-object':
            value['installed'] = 'echo text'
        record.write_text(json.dumps(value), encoding='utf-8')
        return
    if kind == 'journal-not-json':
        journal.write_bytes(journal.read_bytes()[:40])
        return
    value = json.loads(journal.read_bytes())
    if kind == 'journal-bad-rollback-files':
        value['rollback_files'] = {'allowances': 5}
    elif kind == 'journal-bad-before-digest':
        value['before_digest'] = '0' * 64
    elif kind == 'journal-bad-staging':
        value['staging'] = '../not-a-g6-stage'
    elif kind == 'journal-bad-allowances-after':
        value['allowances_after'] = '***not base64***'
    elif kind == 'journal-not-object':
        value = [value]
    journal.write_text(json.dumps(value), encoding='utf-8')


KINDS = ['journal-not-json', 'journal-bad-rollback-files', 'journal-bad-before-digest', 'journal-bad-staging',
         'journal-bad-allowances-after', 'receipt-not-json', 'receipt-missing-installed',
         'receipt-installed-not-object', 'journal-not-object']


@pytest.mark.parametrize('door', ['install', 'remove', 'recover', 'doctor'])
@pytest.mark.parametrize('kind', KINDS)
def test_unknown_evidence_variants_keep_changed_code_and_manual_step(kind, door):
    target = seed()
    assert 'now wraps' in install()
    damage_evidence(kind)
    before = tree(target.parent), tree(state())
    ok, diagnostic = run(door)
    assert not ok, diagnostic
    assert (tree(target.parent), tree(state())) == before, 'unknown evidence was changed'
    assert 'G6_E_STATUSLINE_CHANGED' in diagnostic, diagnostic
    assert STEP in diagnostic, diagnostic
