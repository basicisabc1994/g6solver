"""N-1: a "no" the earlier tool recorded under another spelling of the calling client's provider is skipped by the history rule.

Before this change ``g6_cloud_revoke`` took any text as its provider and answered ``revoked`` (review 4, W-3:
``provider='codex'``, ``'openai'``, ``'OPENAI:CODEX'`` were each "written as a revoke row for a recipient that does not
exist"). Such rows are in a home's ledger history; they pass ``_validate`` (a provider is any ``_ID``). The new rule
reads suspension from "the home's ENTIRE negative history" by exact provider text (``_decisions``), so a person who said
that "no" before the upgrade is still sent to ``openai:codex`` on ``calling_client`` after it, although the same code now
recognises the very same spellings as that provider (``_provider_error``'s alias table). Offline: admission only,
nothing is sent; a temporary home.
"""
import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)       # admission only: no backend is built in this file
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})


def rooted_send(root, repo, provider=OWN):
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (root,)
        policy.client_repository(repo)
        source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
        with policy.admission(provider, (source,), policy.sha256('payload'), calling_client=True):
            pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def earlier_revoke(source, provider):
    """The row the tool wrote before this change for ``g6_cloud_revoke(source, provider)``: an ordinary revoke row."""
    with policy._locked() as ledger:
        policy._append(ledger, 'revoke', {'source': source, 'provider': provider, 'time': policy._time()})


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / 'workspace' / 'repository'
    folder.mkdir(parents=True)
    return folder


def test_control_no_history_is_exempt(tmp_path, repo):
    assert rooted_send(tmp_path / 'workspace', repo) == 'calling_client'


def test_control_an_earlier_no_under_the_exact_id_suspends(tmp_path, repo):
    earlier_revoke('unrelated', OWN)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(tmp_path / 'workspace', repo)


def test_control_the_tool_itself_knows_these_spellings_as_this_provider(tmp_path):
    from g6.mcp import cloud_consent as adapter
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        for spelling in ('codex', 'openai', 'OPENAI:CODEX'):
            assert adapter._provider_error(spelling)['message'].endswith('For this calling client, use openai:codex.')


@pytest.mark.parametrize('spelling', ['codex', 'openai', 'OPENAI:CODEX'])
def test_an_earlier_no_under_a_recognised_spelling_of_the_provider_suspends(tmp_path, repo, spelling):
    # the person named the repository itself, and the tool answered "revoked" (it wrote the path's own scope)
    earlier_revoke(policy.source_id(str(repo)), spelling)
    before = policy.disclosures()
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(tmp_path / 'workspace', repo)          # observed: admitted, basis calling_client
    assert policy.disclosures() == before
