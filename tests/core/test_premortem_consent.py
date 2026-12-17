# SPDX-License-Identifier: Apache-2.0
"""An optional saved proposal must not refuse a shared review."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud, host_models, keys
from g6.core.llm import LLMError
from g6.harness import completion_defaults as defaults, completion_loop as loop, premortem_store as store
from g6.harness import verification_proposer as proposer
from g6.mcp import review_loop
from g6.workforce import patch_checks


@pytest.mark.parametrize('granted', [False, True])
def test_final_review_selects_only_shared_premortem(tmp_path, monkeypatch, accepted_cloud_dialog, granted):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setattr(keys, 'read', lambda: {})
    task, provider = 'double the value', 'openai:codex'
    marker = 'PLANTED_PRIVATE_PREMORTEM'
    source = cloud.Source.text('fixture:premortem', 'saved-proposal', marker)
    with cloud.request_sources((source,)):
        store.save(tmp_path, task, store.ProposalIntent(goal=task, success_criteria=[marker]))
    accepted_cloud_dialog(defaults.review_scope(tmp_path), provider, text='synthetic review purpose')
    if granted:
        accepted_cloud_dialog(source.source_id, provider, text='synthetic proposal')
    # Only select a recipient; no host method or model is called.
    monkeypatch.setattr(proposer, 'default_caller', lambda: host_models.CodexCaller.__new__(host_models.CodexCaller))
    monkeypatch.setattr(patch_checks, 'review_change', lambda *a, **kw: {'status': 'not_run'})
    monkeypatch.setattr(loop.repo_tests, 'change', lambda *a: SimpleNamespace())
    received = []

    def reviewed(repo, task, **asked):
        received.append(asked['intent'])
        with cloud.admission(provider, cloud.prompt_sources(), cloud.sha256('synthetic review'), calling_client=True):
            return {'assessment': {'report': 'SHARED REVIEW FINISHED', 'outcome': 'insufficient_evidence'}}

    monkeypatch.setattr(loop, 'review_patch', reviewed)
    with defaults.client_scope('anthropic:claude_code', str(tmp_path), task):
        result = loop._final_review(tmp_path, task, 'synthetic-base')
        assert source not in cloud.prompt_sources() or granted
    assert marker in str(received) if granted else received == [None]
    assert 'SHARED REVIEW FINISHED' in result
    disclosures = result.assessment.get('completion', {}).get('premortem_omitted', [])
    if granted:
        assert not disclosures
    else:
        assert disclosures
        call = f'g6_cloud_grant(source="{source.source_id}", provider="{provider}")'
        assert call in result and call in str(disclosures)
        assert 'saved premortem was not sent' in result.lower()


def test_omitting_optional_context_keeps_an_enclosing_unshared_origin(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    source = cloud.Source.text('fixture:enclosing-premortem', 'saved-proposal', 'private')
    with cloud.request_sources((source,)):
        store.save(tmp_path, 'task', store.ProposalIntent(goal='task'))
    with cloud.collect_sources(), cloud.request_sources((source,)):
        assert store.load(tmp_path, 'task', provider='openai:codex', disclosures=[]) is None
        assert source in cloud.prompt_sources()
        with pytest.raises(LLMError, match=cloud.REQUIRED):
            with cloud.admission('openai:codex', cloud.prompt_sources(), cloud.sha256('review')):
                pytest.fail('an enclosing origin was erased')


def test_premortem_revoked_after_selection_still_refuses_the_send(tmp_path, monkeypatch, accepted_cloud_dialog):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    source = cloud.Source.text('fixture:revoked-premortem', 'saved-proposal', 'private')
    with cloud.request_sources((source,)):
        store.save(tmp_path, 'task', store.ProposalIntent(goal='task'))
    accepted_cloud_dialog(source.source_id, 'openai:codex', text='synthetic proposal')
    with cloud.collect_sources():
        assert store.load(tmp_path, 'task', provider='openai:codex', disclosures=[]) is not None
        cloud.revoke(source.source_id, 'openai:codex')
        with pytest.raises(LLMError, match=cloud.REQUIRED):
            with cloud.admission('openai:codex', cloud.prompt_sources(), cloud.sha256('review')):
                pytest.fail('the selection preview replaced send-time consent')


def test_loop_reply_discloses_the_omitted_premortem(tmp_path, monkeypatch):
    from g6.harness import completion_hook, patch_report

    notice = {'provider': 'openai:codex', 'sources': ['fixture:premortem'],
              'calls': ['g6_cloud_grant(source="fixture:premortem", provider="openai:codex")'],
              'message': 'A saved premortem was not sent.'}
    state = {'final_assessment': {'completion': {'premortem_omitted': [notice]}}}
    monkeypatch.setattr(completion_hook, 'folder', lambda *a: tmp_path)
    monkeypatch.setattr(loop, '_held', lambda *a: nullcontext())
    monkeypatch.setattr(review_loop, '_asked', lambda *a: {'repo': str(tmp_path), 'task': 'task', 'base': 'base'})
    monkeypatch.setattr(loop, 'advance', lambda *a, **kw: loop.Step(loop.STOP, text='SHARED REVIEW FINISHED'))
    monkeypatch.setattr(loop, '_load', lambda *a, **_: dict(state))
    monkeypatch.setattr(patch_report, 'card', lambda *a: {'justification': False})
    result = review_loop._step(str(tmp_path), 'task', 'session')
    assert result['action'] == 'stop' and result['egress_notice'] == [notice]


@pytest.mark.usefixtures('declared_mcp_grants')
@pytest.mark.parametrize('granted', [False, True])
def test_consented_loop_finishes_with_optional_premortem(tmp_path, monkeypatch, accepted_cloud_dialog, granted):
    from tests.core.test_mcp_review_loop import Rig, TASK, reviewer

    rig = Rig(tmp_path, monkeypatch)
    rig.approve(reviewer('none'))
    rig.failing = set()
    rig.edit()
    marker = 'PLANTED_LOOP_PREMORTEM'
    source = cloud.Source.text('fixture:loop-premortem', 'saved-proposal', marker)
    with cloud.request_sources((source,)):
        store.save(rig.repo, TASK, store.ProposalIntent(goal=TASK, success_criteria=[marker]))
    if granted:
        accepted_cloud_dialog(source.source_id, 'openai:codex', text='synthetic proposal')
    received = []

    def reviewed(repo, **asked):
        received.append(asked['intent'])
        return {'assessment': {'report': 'SHARED REVIEW FINISHED'}}

    monkeypatch.setattr(loop, 'review_patch', reviewed)
    monkeypatch.setattr(proposer, 'default_caller', lambda: host_models.CodexCaller.__new__(host_models.CodexCaller))
    result = rig.step()
    assert result.get('action') == 'stop', result
    assert marker in str(received) if granted else received == [None]
    assert 'SHARED REVIEW FINISHED' in result['report']
    if not granted:
        call = 'g6_cloud_grant(source="fixture:loop-premortem", provider="openai:codex")'
        assert call in result['report'] and call in str(result['egress_notice'])
