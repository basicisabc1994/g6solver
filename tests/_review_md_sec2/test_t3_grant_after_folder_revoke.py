"""T-3: a containing-folder revoke stops the exemption; it must not silently cancel a later exact grant.

Repair 1 checks the containing folders' negatives at the top of ``_basis``, before the source's own decision, and only
when a calling capture declared the repository inside its roots. So after ``revoke(<workspace>)``, the person's later
dialog grant for ``<workspace>/repository`` is written, previewed and reported as ``granted``, and every send inside an
MCP request is still refused with G6_E_CLOUD_CONSENT_REQUIRED (whose repair step is the grant that already exists),
while the same ledger admits the same source from the Python API. For any provider other than the caller's own this
also departs from the release, where grants are exact-scope ("every other provider needs the person's grant exactly as
in the release"; spec: "Positive grants remain exact-scope"). Offline: admission only.
"""
import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

CLIENT = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})


def workspace(tmp_path):
    root = tmp_path / 'workspace'
    repo = root / 'repository'
    repo.mkdir(parents=True)
    return root, repo


def rooted_send(provider, root, repo):
    with policy.collect_sources() as capture:
        capture.client = (CLIENT, object())
        capture.client_roots = (root,)
        policy.client_repository(repo)
        source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
        with policy.admission(provider, (source,), policy.sha256('payload'), calling_client=True):
            pass


def test_control_the_folder_revoke_alone_stops_the_exemption(tmp_path):
    root, repo = workspace(tmp_path)
    policy.revoke(str(root), CLIENT)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(CLIENT, root, repo)


@pytest.mark.parametrize('provider', [CLIENT, 'anthropic:claude_code', 'openai:api'])
def test_an_exact_grant_written_after_the_folder_revoke_is_honoured(tmp_path, provider):
    root, repo = workspace(tmp_path)
    scope = policy.repository_source(repo)
    policy.revoke(str(root), provider)                                   # the older, wider "no"
    assert policy._grant(scope, provider, '', 'synthetic attribution') == 'granted'   # the person's later exact "yes"
    assert policy.preview(scope, provider)[0] is True                    # what g6_cloud_grant answers "granted" from
    rooted_send(provider, root, repo)                                    # current code: G6_E_CLOUD_CONSENT_REQUIRED
    assert [row['basis'] for row in policy.disclosures()[-1]['sources']] == ['grant']
