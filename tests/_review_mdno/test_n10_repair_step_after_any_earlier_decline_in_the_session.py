"""N-10: once a session holds any earlier decline or cancel, every suspended refusal tells the agent "the person
declined sharing this source with this provider ... do not reopen the dialog", for a source the person was never asked
about, and withdraws the grant template.

This change adds a branch to ``repair.block``: a consent-required refusal of a suspended provider gets
``consent_block(session, provider=...)`` with NO sources, although the capture holds the refused send's sources. With
no sources ``consent_block`` takes the first decision of ANY pair the session remembers. A dialog decline is the
ordinary way a suspension starts, so in that very session the next refused send of a different source carries the step
of the declined one. The rule's cost line says one "no" brings back per-source dialogs; here the repair step tells the
agent not to open them. (The tree's ``test_no_r7_suspended_repair_keeps_words_with_prior_session_decline`` pins these
words for a decline of another source to ANOTHER provider.) The direction is safe (nothing is shared); the statement is
false and the person is not offered the dialog. Offline: admission only; a temporary home.
"""
import pytest

from g6.core import cloud_consent as policy
from g6.core import llm

OWN = 'openai:codex'


class Session:
    """A stand-in for one MCP session (weakly referenceable, as the real one is)."""


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    from g6.mcp import repair
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)       # admission only: no backend is built in this file
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(policy, '_LOCAL_CONSENT', {})
    monkeypatch.setattr(repair, '_LOCAL', policy._LOCAL_CONSENT)
    monkeypatch.setattr(repair, '_log', lambda row: None)     # the repair log is not this test's subject
    monkeypatch.chdir(tmp_path)


def refused_tool_reply(session, repo):
    """A tool-less send of ``repo`` refused for consent inside a request of the calling client, and the repair block
    its tool reply gets (``repair.block``, as ``_repaired`` calls it through ``observed``)."""
    from g6.core.guidance_builders import blocked_reply
    from g6.mcp import repair
    with policy.collect_sources() as capture:
        capture.client = (OWN, session)
        capture.client_roots = (repo.parent,)
        policy.client_repository(repo)
        source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic file bytes')
        with pytest.raises(llm.LLMError, match=policy.REQUIRED) as refused:
            with policy.admission(OWN, (source,), policy.sha256('payload'), calling_client=True):
                pass
        code, _, words = str(refused.value).partition(': ')
        return repair.block('g6_review_patch', blocked_reply(f'[{code}] {words}'))


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / 'workspace' / 'repository'
    folder.mkdir(parents=True)
    return folder


def test_control_a_suspended_refusal_offers_the_dialog_when_the_session_declined_nothing(repo):
    policy.revoke('unrelated-name', OWN)
    found = refused_tool_reply(Session(), repo)
    assert found['step'] == (policy.suspension_words(OWN) +
                             ' Call g6_cloud_grant for each source; the person answers in the client dialog.')
    assert found['call']['tool'] == 'g6_cloud_grant'


@pytest.mark.parametrize('earlier', [('notes-about-something-else', OWN, 'declined'),
                                     ('notes-about-something-else', 'anthropic:api', 'cancelled')])
def test_a_suspended_refusal_does_not_say_the_person_declined_a_source_they_were_never_asked_about(repo, earlier):
    from g6.mcp import repair
    session = Session()
    source, provider, status = earlier
    repair.declined(session, source, provider, status)       # what request_grant remembers when a dialog is not accepted
    policy.revoke('unrelated-name', OWN)                      # the provider is suspended (by any "no")
    found = refused_tool_reply(session, repo)
    print('step:', found['step'])
    assert 'sharing this source with this provider in this session' not in found['step']    # observed: it says so
    assert found['call'] is not None and found['call']['tool'] == 'g6_cloud_grant'
