"""U-2: revoking one of G6's own scope names writes no revoke row naming a repository that shares the name.

LEAD NOTE 2026-12-01 (model-default follow-up review 2, T-1): under the owner's ruling N-4 ("a no withdraws them
all") any revoke for a provider withdraws every earlier grant for it, the same-named repository's included, so the
repository's admission is no longer what this file pins. What stays of U-2 is the ledger: the scope name's revoke
writes no row naming the repository. The text below is the original finding.

``jobs``, ``workflows``, ``missions``, ``improvement`` and the other names ``withheld_message`` prints are G6's own
record scopes, and a withheld reply tells the person to name them. Repair 2 reads any such name as a folder too
(``cloud_consent._negative_sources``): when the server's folder (or a client root) holds a folder called ``jobs``,
``g6_cloud_revoke(source='jobs', provider=P)`` also writes a revoke for that repository's path scope and so cancels
the person's exact grant of that repository, for every provider and with no exemption involved. In the release the
revoke touched the named scope only ("positive grants remain exact-scope"). Offline: admission only.
"""
import json

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

PROVIDER = 'openai:api'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})


def send(scope, item):
    source = policy.Source.text(scope, item, 'synthetic bytes')
    with policy.admission(PROVIDER, (source,), policy.sha256('payload')):
        pass
    return policy.disclosures()[-1]['sources'][0]['basis']


@pytest.mark.parametrize('name', ['jobs', 'workflows'])
def test_revoking_a_g6_scope_name_writes_no_row_for_the_same_named_repository(tmp_path, monkeypatch, name):
    workspace = tmp_path / 'workspace'
    (workspace / name).mkdir(parents=True)
    monkeypatch.chdir(workspace)
    repository = policy.repository_source(workspace / name)
    assert policy._grant(repository, PROVIDER, '', 'synthetic attribution') == 'granted'   # the repository, exactly
    assert policy._grant(name, PROVIDER, '', 'synthetic attribution') == 'granted'         # G6's own record scope
    assert send(repository, 'file') == 'grant' and send(name, 'record') == 'grant'
    before = len(policy.ledger_path().read_text(encoding='utf-8').splitlines())
    policy.revoke(name, PROVIDER)                               # "stop sharing G6's job records with this provider"
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send(name, 'record')                                    # the named scope is revoked, as in the release
    # LEAD NOTE 2026-12-01 (owner ruling N-4, "a no withdraws them all"): any revoke for a provider now withdraws every
    # earlier grant for that provider, the repository's included, so its admission is no longer the check. U-2's point
    # stays pinned on the ledger: revoking the scope name writes no row naming the same-named repository.
    written = [json.loads(line) for line in policy.ledger_path().read_text(encoding='utf-8').splitlines()[before:]]
    assert written and repository not in {row['body']['source'] for row in written}
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send(repository, 'file')                                # N-4: the earlier repository grant is withdrawn
