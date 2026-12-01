"""F-1: the best-effort extra folder record of a "no" is a revoke row written after the consent lock was let go. Under
the read rule every revoke row withdraws every EARLIER grant for its provider, so a grant the person makes in the window
between the no's required rows and that extra row is withdrawn by the same "no" it came after.

The owner's rule (2026-12-01): only an explicit grant for an exact source made AFTER the "no" lets that source be
shared again. Ledger order decides "after" (D-1). Here the grant row lands after both required rows of the "no" (the
suspension row and the named row), the grant tool answers "granted", and the source is then refused. The window is the
one the code itself documents ("Lookup never holds the consent lock"): ``_negative_sources`` runs after the lock is let
go, and its extra row is appended under a fresh taking of the lock. The test runs the grant in another thread inside
that window, as a dialog accepted at that moment would. Offline: admission only, a temporary home.
"""
import json
import threading

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
    server = tmp_path / 'server'
    (server / 'project').mkdir(parents=True)                    # the server runs where a folder of that name exists
    monkeypatch.chdir(server)


def send(source):
    ref = policy.Source.text(source, 'file', 'synthetic file bytes')
    with policy.admission(OWN, (ref,), policy.sha256('payload')):
        pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def rows():
    return [(row['kind'], row['body']['source'])
            for row in map(json.loads, policy.ledger_path().read_text(encoding='utf-8').splitlines())]


def revoke_with_a_grant_in_the_window(monkeypatch, name):
    lookup = policy._negative_sources
    answered = {}

    def lookup_while_a_dialog_is_accepted(source):
        found = lookup(source)
        # The no's required rows are written and the consent lock is let go: a grant dialog accepted now is a grant
        # made after the "no". It runs in another thread, as the grant tool's own worker does.
        worker = threading.Thread(target=lambda: answered.setdefault('status', policy._grant(
            'later-source', OWN, policy.preview('later-source', OWN)[1], 'synthetic attribution')))
        worker.start()
        worker.join(10)
        return found

    monkeypatch.setattr(policy, '_negative_sources', lookup_while_a_dialog_is_accepted)
    result = policy.revoke(name, OWN)
    return result, answered.get('status')


def test_control_without_an_extra_record_a_grant_made_after_the_no_admits(monkeypatch):
    result, status = revoke_with_a_grant_in_the_window(monkeypatch, 'no-such-folder')
    assert result['status'] == 'revoked' and len(result['sources']) == 1
    assert status == 'granted'
    assert send('later-source') == 'grant'


def test_a_grant_made_after_the_nos_required_rows_is_not_withdrawn_by_that_nos_extra_folder_record(monkeypatch):
    result, status = revoke_with_a_grant_in_the_window(monkeypatch, 'project')
    # LEAD NOTE 2026-12-01 (ruling F-1): the best-effort extra folder record is skipped when a grant was recorded
    # after the no's required rows, so the no names only its required source and the ledger ends with the grant.
    assert result['status'] == 'revoked' and len(result['sources']) == 1   # the extra folder record was skipped
    assert status == 'granted'                                             # the grant tool would answer "granted"
    kinds = rows()
    # Ledger order: the no's two required rows, then the person's grant, and nothing after it.
    assert kinds == [('revoke', policy.SUSPENSION_SOURCE), ('revoke', 'project'), ('grant', 'later-source')]
    print('rows:', kinds)
    assert policy.preview('later-source', OWN)[0]          # observed: (False, '') - withdrawn by its own earlier "no"
    assert send('later-source') == 'grant'
