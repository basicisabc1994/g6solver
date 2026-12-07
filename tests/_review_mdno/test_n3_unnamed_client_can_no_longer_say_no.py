"""N-3: the person behind a client G6 cannot name has lost the only "no" the product offered them.

``g6.mcp.cloud_consent`` still says (``CATALOGUE_TOOLS``): a catalogue reply to a client G6 cannot name "may send that
client back the exact bytes it supplied, unless the person revoked them". At the base that revoke was
``g6_cloud_revoke(source=<the input's id>, provider='cloud:unknown')`` and the tree pinned it
(``tests/core/test_mcp_delivery_review.py::test_unknown_catalogue_respects_revoked_input``: ``status == 'revoked'``, then
the selector's reply is withheld). This change refuses ``cloud:unknown`` as "no provider" and the pinned test was
rewritten to append the row by hand. Through the real tool there is now no way to record that "no": a send the base
refused (the reply to the unnamed client, holding the revoked bytes) goes out. Offline: G6's built-in selector only;
``G6_DISABLE_LLM`` is set here so no backend can be built; a temporary home.
"""
import asyncio
import json
import os

import pytest

os.environ['FASTMCP_ENV_FILE'] = os.devnull
os.environ['FASTMCP_CHECK_FOR_UPDATES'] = 'off'

from g6.core import cloud_consent as policy  # noqa: E402
from g6.core import llm  # noqa: E402

SECRET = 'MDNO_PRIVATE_REQUEST'
ARGUMENTS = {'task': 'review my patch', 'phase': 'verify',
             'considering': [{'hypothesis': SECRET, 'predicts': 'the check fails'}]}


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')                # the selector is plain code; this only makes sure of it
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.delenv('G6_MCP_SENSITIVE', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.chdir(tmp_path)


def session(revoke_first):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp import build_server

    scope = policy.input_source(json.dumps(ARGUMENTS, sort_keys=True, default=str))

    async def run():
        async with Client(build_server(), client_info=Implementation(name='unnamed-test', version='test')) as client:
            revoked = None
            if revoke_first:
                revoked = (await client.call_tool('g6_cloud_revoke', {'source': scope, 'provider': 'cloud:unknown'},
                                                  raise_on_error=False)).structured_content
            selected = (await client.call_tool('g6_select', ARGUMENTS, raise_on_error=False)).structured_content
            return revoked, selected

    return asyncio.run(run())


def test_control_without_a_no_the_unnamed_client_gets_its_own_request_back():
    _, selected = session(revoke_first=False)
    assert selected.get('cloud_consent_code') != policy.REQUIRED
    assert SECRET in json.dumps(selected)


def test_the_person_behind_an_unnamed_client_can_still_revoke_their_own_request():
    revoked, selected = session(revoke_first=True)
    print('revoke reply:', json.dumps(revoked)[:400])
    assert selected.get('cloud_consent_code') == policy.REQUIRED, {       # observed: the reply is delivered
        'revoke_error': revoked.get('error'), 'secret_returned': SECRET in json.dumps(selected)}
    assert SECRET not in json.dumps(selected)
