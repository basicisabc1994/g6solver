"""W-1: a person's "no" must be recorded (or vetoed) even when its name is not an opaque id and the server's folder refuses.

Repair 3 writes the named scope first and looks folders up afterwards, best-effort. That closes U-1 for a name made of
letters, digits and ``_ . : -`` (kept as an opaque id). For every other name (``.``, ``project/sub``, ``my project``,
a name with a letter outside ASCII) the named scope IS a folder look-up: ``source_id`` -> ``repository_source`` ->
``contained(Path.cwd(), name, refuse_links=True)``, against the server's folder only, on the first line of
``_record_negative`` and outside the block that sets the veto. When that look-up refuses (here: the server's folder is
reached through a junction, review 3's probe 4), the negative is dropped whole: nothing is written, no veto is set, the
client's roots are never looked at, and the reply is "Sharing state is unavailable". The same folder under the root the
client declared by its real path is still exempt, so the send goes on. Offline: admission only, nothing is sent; the
junction made here is removed.
"""
import asyncio
import os
from uuid import uuid4

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='a POSIX process reads its folder with links resolved')


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})


@pytest.fixture
def linked(tmp_path, monkeypatch):
    """``real`` is the workspace; ``link`` is a junction to it, the way the server's folder is reached."""
    import _winapi
    real, link = tmp_path / 'real', tmp_path / 'link'
    real.mkdir()
    _winapi.CreateJunction(str(real), str(link))
    try:
        yield real, link
    finally:
        os.chdir(tmp_path)                 # leave the junction before removing it
        os.rmdir(link)                     # the junction itself, never its target


def layout(shape, real, link):
    """(server folder, client roots, the repository a tool names by its real path, the name the person revokes)."""
    tag = uuid4().hex                      # unique: a process-lifetime veto must not meet another test
    if shape == 'dot':                     # "this project": the server runs in the project, reached through the link
        project = real / f'project-{tag}'
        project.mkdir()
        return link / project.name, [project], project, '.'
    if shape == 'two-part':
        project = real / f'project-{tag}'
        (project / 'sub').mkdir(parents=True)
        return link, [real], project / 'sub', f'{project.name}/sub'
    if shape == 'spaced':
        project = real / f'my project {tag}'
        project.mkdir()
        return link, [real], project, project.name
    project = real / f'project-{tag}'      # 'one-part-id': the control, an opaque id that repair 3 covers
    project.mkdir()
    return link, [real], project, project.name


def rooted_send(roots, repo):
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = tuple(roots)
        policy.client_repository(repo)
        source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
        with policy.admission(OWN, (source,), policy.sha256('payload'), calling_client=True):
            pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def say_no(roots, name):
    """The person's revoke, made inside a request of the calling client; a loud refusal is still their "no"."""
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = tuple(roots)
        try:
            return policy.revoke(name, OWN)                         # what g6_cloud_revoke runs
        except (ValueError, llm.LLMError):
            return None


def test_control_an_opaque_id_name_is_recorded_when_the_server_folder_is_linked(linked, monkeypatch):
    folder, roots, repo, name = layout('one-part-id', *linked)
    monkeypatch.chdir(folder)
    assert rooted_send(roots, repo) == 'calling_client'             # exempt before the "no"
    assert say_no(roots, name)['status'] == 'revoked'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send(roots, repo)


@pytest.mark.parametrize('shape', ['dot', 'two-part', 'spaced'])
def test_a_no_whose_name_is_not_an_opaque_id_still_stops_the_send(linked, monkeypatch, shape):
    folder, roots, repo, name = layout(shape, *linked)
    monkeypatch.chdir(folder)
    assert rooted_send(roots, repo) == 'calling_client'             # exempt before the "no"
    before = len(policy.disclosures())
    say_no(roots, name)
    with pytest.raises(llm.LLMError):
        rooted_send(roots, repo)                                    # current code: admitted, basis calling_client
    assert len(policy.disclosures()) == before


def test_the_real_revoke_tool_naming_this_folder(linked, monkeypatch):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp import build_server

    folder, roots, repo, name = layout('dot', *linked)
    monkeypatch.chdir(folder)
    server = build_server()

    async def revoke_in_client():
        async with Client(server, roots=[root.as_uri() for root in roots],
                          client_info=Implementation(name='codex', version='test')) as client:
            return await client.call_tool('g6_cloud_revoke', {'source': name, 'provider': OWN}, raise_on_error=False)

    reply = asyncio.run(revoke_in_client())                         # the person's "no" through the real tool
    print('reply:', reply.structured_content)
    with pytest.raises(llm.LLMError):
        rooted_send(roots, repo)                                    # current code: admitted, basis calling_client
