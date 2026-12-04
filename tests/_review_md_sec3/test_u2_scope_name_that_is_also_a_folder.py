"""U-2: revoking one of G6's own scope names must not cancel an exact grant of a repository that shares the name.

``jobs``, ``workflows``, ``missions``, ``improvement`` and the other names ``withheld_message`` prints are G6's own
record scopes, and a withheld reply tells the person to name them. Repair 2 reads any such name as a folder too
(``cloud_consent._negative_sources``): when the server's folder (or a client root) holds a folder called ``jobs``,
``g6_cloud_revoke(source='jobs', provider=P)`` also writes a revoke for that repository's path scope and so cancels
the person's exact grant of that repository, for every provider and with no exemption involved. In the release the
revoke touched the named scope only ("positive grants remain exact-scope"). Offline: admission only.
"""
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
def test_revoking_a_g6_scope_name_leaves_the_same_named_repositorys_grant(tmp_path, monkeypatch, name):
    workspace = tmp_path / 'workspace'
    (workspace / name).mkdir(parents=True)
    monkeypatch.chdir(workspace)
    repository = policy.repository_source(workspace / name)
    assert policy._grant(repository, PROVIDER, '', 'synthetic attribution') == 'granted'   # the repository, exactly
    assert policy._grant(name, PROVIDER, '', 'synthetic attribution') == 'granted'         # G6's own record scope
    assert send(repository, 'file') == 'grant' and send(name, 'record') == 'grant'
    policy.revoke(name, PROVIDER)                               # "stop sharing G6's job records with this provider"
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        send(name, 'record')                                    # the named scope is revoked, as in the release
    assert send(repository, 'file') == 'grant'                  # current code: G6_E_CLOUD_CONSENT_REQUIRED
