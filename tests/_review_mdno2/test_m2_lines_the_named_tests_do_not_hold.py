"""M-2: rule-carrying lines whose single-line mutants survived the named tests. Each test passes at 8f0d78b8 and kills
its mutant on a copy (mutation ids from this review's table).

- C16: D-6, a revoke for ``cloud:unknown`` writes only the named row (``extra = () if unnamed else ...``).
- A03: R-N6(b), the revoke tool's success reply carries "The "no" for P was recorded before this reply ..." as its
  ``rollback_or_containment`` (``return after_no(value, revoking) if revoking else value``).
Offline: admission only, a temporary home.
"""
import json

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm
from g6.mcp import cloud_consent as adapter


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(policy, '_FRESH_GRANTS', {})
    (tmp_path / 'server' / 'project').mkdir(parents=True)
    monkeypatch.chdir(tmp_path / 'server')


def tools():
    found = {}

    class Server:
        def tool(self):
            return lambda fn: found.setdefault(fn.__name__, fn)
    adapter.register(Server(), object)
    return found


def test_c16_an_unnamed_clients_revoke_of_a_folder_name_writes_the_named_row_only():
    result = policy.revoke('project', 'cloud:unknown')            # 'project' is also a folder under the server folder
    assert result['sources'] == ['project']
    rows = [json.loads(line) for line in policy.ledger_path().read_text(encoding='utf-8').splitlines()]
    assert [(row['kind'], row['body']['source'], row['body']['provider']) for row in rows] == [
        ('revoke', 'project', 'cloud:unknown')]


def test_a03_the_revoke_tools_success_reply_says_the_no_was_recorded_before_it():
    reply = tools()['g6_cloud_revoke']('notes', 'openai:codex')
    assert reply['result']['status'] == 'revoked'
    assert reply['rollback_or_containment'] == ('The "no" for openai:codex was recorded before this reply; '
                                                'nothing needs to be rolled back.')
