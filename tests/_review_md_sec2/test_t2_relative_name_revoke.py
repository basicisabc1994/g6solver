"""T-2: a revoke that names the repository by a relative folder name must not report success and change nothing.

``cloud_consent.source_id`` keeps any text of letters, digits and ``_ . : -`` as an opaque id, so
``g6_cloud_revoke(source='repository')`` records a revoke of the id ``repository`` and answers ``revoked``, while a
tool's ``repo='repository'`` is read as a path (``repository_source``). Before the merge that mismatch failed closed
(no grant, no send). With the exemption it fails open: the person's recorded "no" names nothing, and the rooted
repository is still sent to the caller's own provider. Either outcome below is acceptable: the revoke refuses (so the
person knows nothing was recorded), or it stops the send. Offline: admission only.
"""
import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

PROVIDER = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})


def rooted_send(root, repo):
    with policy.collect_sources() as capture:
        capture.client = (PROVIDER, object())
        capture.client_roots = (root,)
        policy.client_repository(repo)
        source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
        with policy.admission(PROVIDER, (source,), policy.sha256('payload'), calling_client=True):
            pass


@pytest.mark.parametrize('named', ['repository', 'my-project.v2'])
def test_a_relative_name_revoke_is_refused_or_stops_the_exempted_send(tmp_path, monkeypatch, named):
    root = tmp_path / 'workspace'
    (root / named).mkdir(parents=True)
    monkeypatch.chdir(root)                                   # the server's folder is the client's root
    try:
        reply = policy.revoke(named, PROVIDER)               # what g6_cloud_revoke runs
    except (ValueError, llm.LLMError):
        return                                               # refused loudly: nothing claimed to be revoked
    assert reply['status'] == 'revoked'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(root, named)                             # current code: admitted, basis calling_client
    assert policy.disclosures() == []


def test_control_the_same_revoke_by_absolute_path_stops_the_send(tmp_path, monkeypatch):
    root = tmp_path / 'workspace'
    (root / 'repository').mkdir(parents=True)
    monkeypatch.chdir(root)
    policy.revoke(str(root / 'repository'), PROVIDER)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(root, 'repository')
    assert policy.disclosures() == []
