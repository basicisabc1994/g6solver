"""U-1: a person's "no" must be recorded (or vetoed) even when one folder look-up for its name refuses.

Repair 2 makes every negative look its name up as a folder under the server's folder and under EVERY root the calling
client declared (``cloud_consent._negative_sources``), before anything is written and outside the block that sets the
process veto. One look-up that refuses (a root on a drive that is not there, a root or server folder reached through a
junction or symbolic link, a name Windows keeps for a device) raises ``PathRefused`` and the whole negative is dropped:
the named scope is not written (the release always wrote it), no veto is set, the dialog's decline is not remembered,
and the reply says only "Sharing state is unavailable". The exemption then still admits the send, and for any other
provider an existing grant stays in force. Offline: admission only, nothing is sent; any link made here is removed.
"""
import asyncio
import os
import string
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'
OTHER = 'openai:api'


@pytest.fixture(autouse=True)
def workspace(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    folder = tmp_path / 'workspace'
    folder.mkdir()
    monkeypatch.chdir(folder)                      # the server's folder is the client's first root
    return folder


@pytest.fixture(params=['absent-drive', 'linked-folder'])
def unresolvable(request, tmp_path):
    """A second root the client declares that ``contained(..., refuse_links=True)`` refuses."""
    if request.param == 'absent-drive':
        if os.name != 'nt':
            pytest.skip('drive letters are a Windows matter')
        letter = next((c for c in reversed(string.ascii_uppercase) if not os.path.exists(f'{c}:\\')), None)
        if letter is None:
            pytest.skip('every drive letter is in use')
        yield Path(f'{letter}:\\project')
        return
    target, link = tmp_path / 'real', tmp_path / 'link'
    (target / 'project').mkdir(parents=True)
    if os.name == 'nt':
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)
    try:
        yield link / 'project'
    finally:
        (os.rmdir if os.name == 'nt' else os.unlink)(link)        # the junction or link itself, never its target


def repository(folder):
    name = 'repository-' + uuid4().hex             # unique: a process-lifetime veto must not meet another test
    (folder / name).mkdir()
    return name


def say_no(roots, operation):
    """The person's negative, made inside a request of the calling client; a loud refusal is still their "no"."""
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = tuple(roots)
        try:
            return operation()
        except (ValueError, llm.LLMError):
            return None


def rooted_send(roots, name):
    with policy.collect_sources() as capture:
        capture.client = (OWN, object())
        capture.client_roots = tuple(roots)
        policy.client_repository(name)
        source = policy.Source.text(policy.repository_source(name), 'file', 'synthetic file bytes')
        with policy.admission(OWN, (source,), policy.sha256('payload'), calling_client=True):
            pass


def test_control_the_relative_name_revoke_stops_the_send_when_every_root_resolves(workspace):
    name = repository(workspace)
    rooted_send([workspace], name)                                  # exempt before the "no"
    assert say_no([workspace], lambda: policy.revoke(name, OWN))['status'] == 'revoked'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        rooted_send([workspace], name)


def test_a_relative_name_revoke_still_stops_the_send_when_another_root_cannot_be_resolved(workspace, unresolvable):
    name = repository(workspace)
    roots = [workspace, unresolvable]
    rooted_send(roots, name)                                        # exempt before the "no"
    before = len(policy.disclosures())
    say_no(roots, lambda: policy.revoke(name, OWN))                 # what g6_cloud_revoke runs
    with pytest.raises(llm.LLMError):
        rooted_send(roots, name)                                    # current code: admitted, basis calling_client
    assert len(policy.disclosures()) == before


def test_the_generic_scope_revoke_is_recorded_or_vetoed_when_a_root_cannot_be_resolved(workspace, unresolvable):
    """``model_inputs`` is in every tool-less send; revoking it is the ledger's off switch for the exemption."""
    roots = [workspace, unresolvable]
    say_no(roots, lambda: policy.revoke('model_inputs', OWN))
    assert policy.preview('model_inputs', OWN)[1] or policy.unsaved_decline('model_inputs', OWN), \
        'the revoke of an opaque scope id was neither written nor vetoed'


def test_a_dialog_decline_is_not_dropped_when_a_root_cannot_be_resolved(workspace, unresolvable, monkeypatch):
    from g6.mcp import cloud_consent as adapter
    from g6.mcp.consent import Consent

    async def decline(*a, **k):
        return Consent('declined')

    monkeypatch.setattr(adapter, 'request_consent', decline)
    name = repository(workspace)
    roots = [workspace, unresolvable]
    say_no(roots, lambda: asyncio.run(adapter.request_grant(SimpleNamespace(session=SimpleNamespace()), name, OWN)))
    assert policy.preview(name, OWN)[1] or policy.unsaved_decline(name, OWN), \
        'the explicit decline was neither written nor vetoed'
    with pytest.raises(llm.LLMError):
        rooted_send(roots, name)


def test_another_providers_grant_can_still_be_revoked_when_a_root_cannot_be_resolved(workspace, unresolvable):
    """No exemption involved: the release wrote this revoke without looking at any folder."""
    scope = 'notes-' + uuid4().hex                                  # an opaque source id; no folder has this name
    assert policy._grant(scope, OTHER, '', 'synthetic attribution') == 'granted'
    say_no([workspace, unresolvable], lambda: policy.revoke(scope, OTHER))
    source = policy.Source.text(scope, 'record', 'synthetic record')
    with pytest.raises(llm.LLMError):
        with policy.admission(OTHER, (source,), policy.sha256('payload')):   # current code: admitted, basis grant
            pass


def test_the_real_revoke_tool_with_protocol_roots(workspace, unresolvable):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp import build_server

    name = repository(workspace)
    roots = [workspace, unresolvable]
    server = build_server()

    async def revoke_in_client():
        async with Client(server, roots=[root.as_uri() for root in roots],
                          client_info=Implementation(name='codex', version='test')) as client:
            return await client.call_tool('g6_cloud_revoke', {'source': name, 'provider': OWN}, raise_on_error=False)

    asyncio.run(revoke_in_client())                                 # the person's "no" through the real tool
    with pytest.raises(llm.LLMError):
        rooted_send(roots, name)                                    # current code: admitted, basis calling_client
