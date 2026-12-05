"""N-4: after the first "no" every source is a granted source, and for a granted source name matching still decides.

The rule: one "no" suspends the exemption, and from then on each source needs its own exact grant. So the ordinary
state of a home after its first "no" is: the repository is shared on ``grant``. When the person then says "no" again in
the same forms reviews 2 and 4 used (the project's own name, W-2; a relative name, T-2; a folder inside the repository,
W-4), ``g6_cloud_revoke`` answers ``revoked`` with the words "Automatic sharing with <P> was switched off ...; each
source now needs its own grant", and the repository goes on being sent on the grant made BEFORE this "no". Nothing in
the reply says that a grant for this provider is still in force. The own-name and folder-inside shapes are the
release's exact-scope meaning (they fail at the base too); what is new is that one "no" now makes this the ordinary
state. The relative-name shape is a regression: at the base (523a7788) the tool looked the name up
under the roots the client declared and recorded the folder's own revoke (this file passes there for that shape); this
change removed that look-up ("negatives no longer look up client roots") and passes no roots to a revoke at all.
Offline: admission only, nothing is sent; a temporary home.
"""
import asyncio
import os

import pytest

os.environ['FASTMCP_ENV_FILE'] = os.devnull
os.environ['FASTMCP_CHECK_FOR_UPDATES'] = 'off'

from g6.core import cloud_consent as policy  # noqa: E402
from g6.core import llm  # noqa: E402

OWN = 'openai:codex'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)       # admission and the two consent tools only: no backend
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})


def rooted_send(root, repo):
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = (root,)
        policy.client_repository(repo)
        source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
        with policy.admission(OWN, (source,), policy.sha256('payload'), calling_client=True):
            pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def revoke_over_mcp(root, source):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp import build_server

    async def run():
        async with Client(build_server(), roots=[root.as_uri()],
                          client_info=Implementation(name='codex', version='test')) as client:
            return await client.call_tool('g6_cloud_revoke', {'source': source, 'provider': OWN},
                                          raise_on_error=False)
    return asyncio.run(run()).structured_content


def layout(shape, tmp_path):
    """(the server's folder, the client's root, the repository, the name the person gives in the second "no")."""
    root = tmp_path / 'workspace'
    project = root / 'project-mdno'
    project.mkdir(parents=True)
    elsewhere = tmp_path / 'server-folder'
    elsewhere.mkdir()
    if shape == 'own-name':                 # W-2's layout: the server runs in the project, which is the client's root
        return project, project, project, project.name
    if shape == 'relative-under-the-client-root':       # T-2's name, the server started in some other folder
        return elsewhere, root, project, project.name
    if shape == 'folder-inside':            # W-4's layout: a folder of the repository, whose files the grant covers
        (project / 'secrets').mkdir()
        return project, project, project, 'secrets'
    return elsewhere, root, project, str(project)       # 'exact-path': the control


def first_no_then_the_exact_grant(root, project):
    """What the rule asks of the person: after a "no", share the repository again by its own exact grant."""
    assert rooted_send(root, project) == 'calling_client'
    policy.revoke('something-else', OWN)                                   # the first "no"
    scope = policy.repository_source(project)
    assert policy._grant(scope, OWN, policy.preview(scope, OWN)[1], 'synthetic attribution') == 'granted'
    assert rooted_send(root, project) == 'grant'


def test_control_the_second_no_by_the_exact_path_stops_the_granted_repository(tmp_path, monkeypatch):
    folder, root, project, name = layout('exact-path', tmp_path)
    monkeypatch.chdir(folder)
    first_no_then_the_exact_grant(root, project)
    reply = revoke_over_mcp(root, name)
    assert reply['result']['status'] == 'revoked'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(root, project)


@pytest.mark.parametrize('shape', ['own-name', 'relative-under-the-client-root', 'folder-inside'])
def test_a_second_no_that_answers_revoked_stops_the_granted_repository_or_says_a_grant_remains(tmp_path, monkeypatch,
                                                                                              shape):
    folder, root, project, name = layout(shape, tmp_path)
    monkeypatch.chdir(folder)
    first_no_then_the_exact_grant(root, project)
    reply = revoke_over_mcp(root, name)                      # the person's second "no", through the real tool
    print('reply:', reply.get('result') or reply.get('error'))
    result = reply.get('result') or {}
    if reply.get('ok') is not True or result.get('status') != 'revoked':
        return                                               # refused loudly: nothing claimed to be revoked
    words = str(result.get('message', '')).lower()
    if 'remain' in words or 'still' in words or 'no grant' in words or 'only an identifier' in words:
        return                                               # told in words that sharing with this provider goes on
    before = policy.disclosures()
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(root, project)                           # observed: admitted, basis grant
    assert policy.disclosures() == before
