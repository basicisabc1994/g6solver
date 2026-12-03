"""F-1 at c07e307a: the extra folder record is written only when the ledger head is the one saved after the no's
required rows. Attacks: a grant written by another real process in the window, a send's disclosure row in the window,
a ledger truncated in the window, and the control with nothing in the window. Offline: admission only, a temporary
home; the child process gets the same tree and a missing host program and never sends anything.
"""
import json
import os
import subprocess
import sys
import textwrap

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

P = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
    server = tmp_path / 'server'
    (server / 'project').mkdir(parents=True)
    monkeypatch.chdir(server)


def rows():
    return [(row['kind'], row['body'].get('source'))
            for row in map(json.loads, policy.ledger_path().read_text(encoding='utf-8').splitlines())]


def send(source):
    with policy.admission(P, (policy.Source.text(source, 'file', 'synthetic file bytes'),), policy.sha256('payload')):
        pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def in_window(monkeypatch, action):
    lookup = policy._negative_sources

    def window(source):
        found = lookup(source)
        action()
        return found
    monkeypatch.setattr(policy, '_negative_sources', window)


def test_control_with_nothing_in_the_window_the_extra_folder_record_is_written(monkeypatch):
    assert policy._grant('earlier', P, '', 'person') == 'granted'
    result = policy.revoke('project', P)
    assert len(result['sources']) == 2 and result['message'].startswith('A folder of that name was recorded too.')
    assert rows()[-1][0] == 'revoke' and rows()[-1][1].startswith('repository:')


def test_a_grant_written_by_another_process_in_the_window_is_not_withdrawn(monkeypatch, tmp_path):
    script = textwrap.dedent(f"""
        from g6.core import cloud_consent as policy
        assert policy._grant('child-source', {P!r}, '', 'synthetic attribution') == 'granted'
    """)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if p.endswith('src')),
               PYTHONDONTWRITEBYTECODE='1', G6_CLAUDE=r'C:\nonexistent\g6-no-host.exe',
               G6_CODEX=r'C:\nonexistent\g6-no-host.exe')

    def child():
        done = subprocess.run([sys.executable, '-c', script], env=env, cwd=tmp_path, capture_output=True, text=True,
                              timeout=120)
        assert done.returncode == 0, done.stderr[-800:]
    in_window(monkeypatch, child)
    result = policy.revoke('project', P)
    assert result['sources'] == ['project'] and 'A folder of that name' not in result['message']
    assert rows()[-1] == ('grant', 'child-source')
    assert send('child-source') == 'grant'


def test_a_disclosure_in_the_window_skips_the_extra_record_and_the_reply_does_not_claim_it(monkeypatch):
    assert policy._grant('other-provider-source', 'openai:api', '', 'person') == 'granted'

    def a_send():                                   # another provider's send writes its disclosure row in the window
        with policy.admission('openai:api', (policy.Source.text('other-provider-source', 'file', 'bytes'),),
                              policy.sha256('payload')):
            pass
    in_window(monkeypatch, a_send)
    result = policy.revoke('project', P)
    assert result['sources'] == ['project']
    assert 'A folder of that name' not in result['message']
    assert not any(source and source.startswith('repository:') for _, source in rows())


def test_a_ledger_truncated_in_the_window_gets_no_extra_row(monkeypatch):
    def truncate():
        folder = policy.ledger_path().parent
        lines = policy.ledger_path().read_text(encoding='utf-8').splitlines(keepends=True)
        policy.ledger_path().write_text(''.join(lines[:1]), encoding='utf-8', newline='')
        (folder / 'head').write_text(json.loads(lines[0])['entry_sha256'], encoding='ascii', newline='')
    in_window(monkeypatch, truncate)
    result = policy.revoke('project', P)
    assert result['sources'] == ['project']
    assert len(rows()) == 1
