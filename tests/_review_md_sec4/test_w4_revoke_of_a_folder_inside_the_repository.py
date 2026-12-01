"""W-4 (a limit to state, or a conservative gate): a "no" for a folder INSIDE the repository does not touch the exemption.

Sources are scoped by the repository a tool names; a file's item id is a hash, so admission cannot tell which folder a
file sits in. A containing folder's negative gates the exemption (``client_repository_parents``); a contained folder's
does not. ``g6_cloud_revoke(source='secrets')`` made in the project answers ``revoked`` and "A folder of that name was
recorded too.", and the next tool-less send of the project (scope: the project, its items the files under it, those
under ``secrets`` among them) is admitted on ``calling_client``. In the release nothing of the project went out without
the person's own grant of the project, so the question did not arise. This test asks for the conservative reading (a
negative on record for a folder inside the declared repository withholds the exemption; an exact grant of the
repository still admits). If the owner rules it a limit, state it in the spec and in the revoke reply's words instead.
Offline: admission only, nothing is sent.
"""
from uuid import uuid4

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})


@pytest.fixture
def project(tmp_path, monkeypatch):
    folder = tmp_path / ('project-' + uuid4().hex)     # unique: a process-lifetime veto must not meet another test
    (folder / 'secrets').mkdir(parents=True)
    (folder / 'docs').mkdir()
    monkeypatch.chdir(folder)                          # the server's folder is the project, and so is the client's root
    return folder


def project_send(project):
    """A tool-less send of the project: its scope is the project, one of its items a file under ``secrets``."""
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = (project,)
        policy.client_repository('.')
        scope = policy.repository_source('.')
        sources = (policy.Source.text(scope, 'secrets/token.txt', 'synthetic secret bytes'),
                   policy.Source.text(scope, 'docs/readme.md', 'synthetic public bytes'))
        with policy.admission(OWN, sources, policy.sha256('payload'), calling_client=True):
            pass
    return [row['basis'] for row in policy.disclosures()[-1]['sources']]


def revoke_in_request(project, name):
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = (project,)
        return policy.revoke(name, OWN)


def test_control_an_exact_grant_of_the_project_admits_whatever_is_revoked_inside_it(project):
    revoke_in_request(project, 'docs')
    assert policy._grant(policy.repository_source('.'), OWN, '', 'synthetic attribution') == 'granted'
    assert project_send(project) == ['grant', 'grant']


@pytest.mark.parametrize('name', ['secrets', './secrets'])
def test_a_no_for_a_folder_inside_the_project_withholds_the_exemption_for_the_project(project, name):
    assert project_send(project) == ['calling_client', 'calling_client']    # exempt before the "no"
    reply = revoke_in_request(project, name)
    assert reply['status'] == 'revoked'
    assert policy.repository_source(project / 'secrets') in reply['sources']    # the folder's own scope is on record
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        project_send(project)                              # current code: admitted, basis calling_client for both
