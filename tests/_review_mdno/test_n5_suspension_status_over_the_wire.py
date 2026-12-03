"""N-5: "the person can see it" (rule 7) holds for the tool function, not for the tool as a client reaches it.

Rule 7: "The existing disclosure/status reply lists each suspended provider and the first recorded negative's time."
The tree's test for it calls the registered function directly (``tools['g6_disclosures']()``). Through the server, the
replies of ``g6_disclosures`` and ``g6_cloud_grants`` carry the source ``consent_metadata``, which the calling client's
provider has no grant for, so the whole reply (with ``suspended_providers``) is withheld from the very client the person
just said "no" in. The person can read "suspended, since when" only after granting ``consent_metadata`` to the provider
they said "no" to. Offline: the two consent tools and the two status tools; ``G6_DISABLE_LLM`` is set so no backend can
be built; a temporary home.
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
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.chdir(tmp_path)


def over_mcp(*calls):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp import build_server

    async def run():
        async with Client(build_server(), client_info=Implementation(name='codex', version='test')) as client:
            return [(await client.call_tool(tool, arguments, raise_on_error=False)).structured_content
                    for tool, arguments in calls]
    return asyncio.run(run())


def functions():
    from g6.mcp import cloud_consent as adapter
    found = {}

    class Server:
        def tool(self):
            return lambda fn: found.setdefault(fn.__name__, fn)

    adapter.register(Server(), object)
    return found


def test_control_the_tool_function_lists_the_suspended_provider():
    revoked, = over_mcp(('g6_cloud_revoke', {'source': 'unrelated', 'provider': OWN}))
    assert revoked['result']['status'] == 'revoked'
    listed = functions()['g6_disclosures']()['suspended_providers']
    assert [row['provider'] for row in listed] == [OWN]


def test_control_with_a_grant_of_consent_metadata_the_client_is_told():
    # LEAD NOTE 2026-12-01 (N-4, owner ruling): a "no" withdraws every earlier grant for its provider, so the
    # grant of consent_metadata is made after the "no".
    revoked, = over_mcp(('g6_cloud_revoke', {'source': 'unrelated', 'provider': OWN}))
    assert revoked['result']['status'] == 'revoked'
    assert policy._grant('consent_metadata', OWN, '', 'synthetic attribution') == 'granted'
    shown, = over_mcp(('g6_disclosures', {}))
    assert [row['provider'] for row in shown['suspended_providers']] == [OWN]


@pytest.mark.parametrize('status_tool', ['g6_disclosures', 'g6_cloud_grants'])
def test_the_client_the_person_said_no_in_is_told_which_provider_is_suspended_and_since_when(status_tool):
    # LEAD NOTE 2026-12-01 (N-5): a stated Limit. Over MCP the status reply carries consent_metadata and is
    # withheld without a grant of it; the revoke reply itself says that automatic sharing is off.
    revoked, shown = over_mcp(('g6_cloud_revoke', {'source': 'unrelated', 'provider': OWN}), (status_tool, {}))
    assert revoked['result']['status'] == 'revoked'
    assert revoked['result']['message'].startswith(policy.suspension_words(OWN))
    print('status reply:', shown.get('error'))
    assert shown.get('suspended_providers') is None
    assert shown.get('cloud_consent_code') == policy.REQUIRED and 'consent_metadata' in shown['error']
