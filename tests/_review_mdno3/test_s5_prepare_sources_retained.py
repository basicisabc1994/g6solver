"""Settles the rerun observation on ``tests/s16r1/test_prepare_sources.py::...[retained]``.

That test sets its own ``G6_HOME`` under a fresh folder (its directory's ``conftest.py`` gives every test a new
``tmp_path``) and grants ``model_inputs``, the repository and the task input BEFORE it revokes the retained source for
``openai:codex``. Under the owner's rule that revoke withdraws every earlier grant for ``openai:codex``, so after the
test grants the retained source again the other three are still withdrawn and the second ``prepare`` is refused with
the suspension words. These nodes reproduce that from the same steps in this folder's own temporary home (no shared
home, the process-local consent state reset), and show the same steps pass when the revoke comes first, as commit 5
corrected other older tests. Offline: the host programs are stand-ins; nothing is sent.
"""
from dataclasses import asdict
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud, consent_callers, host_models
from g6.core import llm
from g6.core.llm import LLMError
from g6.harness import completion_loop as loop
from tests.host_stand_in import stand_in_hosts
from tests.s16r1.test_roots import grant


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    # G6_DISABLE_LLM is not set: it would refuse before consent. The hosts are the tree's stand-ins (no program runs)
    # and run.ps1 points G6_CLAUDE / G6_CODEX at a path that does not exist.
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(cloud, '_UNSAVED_NEGATIVES', {})
    monkeypatch.setattr(cloud, '_NEGATIVES_IN_PROGRESS', {})
    monkeypatch.setattr(cloud, '_FRESH_GRANTS', {})


def run(tmp_path, monkeypatch, *, revoke_first):
    marker, sent, saved = 'PRIVATE_BEFORE_FIX_CONTEXT', [], []
    observed = cloud.Source.text('document:scout-read', 'file', marker)
    carried = cloud.Source.text('document:retained', 'passage', marker)
    state = {'sets': {}, 'consent_sources': [asdict(carried)]}
    if revoke_first:
        cloud.revoke(carried.source_id, 'openai:codex')
    for source in ('model_inputs', cloud.repository_source(tmp_path)):
        grant(source)
    grant(cloud.input_source(marker))
    if not revoke_first:
        cloud.revoke(carried.source_id, 'openai:codex')
    monkeypatch.setattr(loop, '_before_fix', lambda: True)
    monkeypatch.setattr(loop, 'critic_host', lambda: None)
    monkeypatch.setattr(loop.repo_tests, 'checked_repo', lambda repo: tmp_path)
    monkeypatch.setattr(loop.repo_tests, '_git', lambda *args: b'mod.py\0')
    monkeypatch.setattr(loop.repo_tests, 'change', lambda *args: SimpleNamespace(repo=tmp_path))
    monkeypatch.setattr(loop.proposer, 'boundary', lambda *args: '')
    monkeypatch.setattr(loop, 'harness', lambda: SimpleNamespace(sources=()))
    monkeypatch.setattr(loop, '_load', lambda *args: state)

    def save(*args):
        frame = loop._SOURCE_STATE.get()
        saved.append(tuple(frame.sources) if frame is not None else None)
    monkeypatch.setattr(loop, '_save', save)
    monkeypatch.setattr(loop, '_told', lambda *args: '')
    stand_in_hosts(monkeypatch, lambda *args: sent.append(marker) or 'fake')

    def scouts(*args):
        consent_callers.guard(host_models.CodexCaller()).complete('', marker)
        cloud.record_sources((observed,))
    monkeypatch.setattr(loop, '_scouts', scouts)
    with pytest.raises(LLMError, match=cloud.REQUIRED):
        loop.prepare(tmp_path, marker, 'HEAD', tmp_path / 'session', scout=lambda *args: '')
    assert sent == []
    grant(carried.source_id)
    withdrawn = [s for s in ('model_inputs', cloud.repository_source(tmp_path), cloud.input_source(marker))
                 if not cloud.preview(s, 'openai:codex')[0]]
    return marker, sent, withdrawn


def test_the_original_order_fails_because_its_revoke_withdraws_its_own_earlier_grants(tmp_path, monkeypatch):
    marker, sent, withdrawn = run(tmp_path, monkeypatch, revoke_first=False)
    assert len(withdrawn) == 3                          # all three earlier grants are withdrawn by the rule
    with pytest.raises(LLMError, match='was switched off by an earlier'):
        loop.prepare(tmp_path, marker, 'HEAD', tmp_path / 'session', scout=lambda *args: '')
    assert sent == []


def test_revoking_first_the_same_steps_pass(tmp_path, monkeypatch):
    marker, sent, withdrawn = run(tmp_path, monkeypatch, revoke_first=True)
    assert withdrawn == []
    loop.prepare(tmp_path, marker, 'HEAD', tmp_path / 'session', scout=lambda *args: '')
    assert sent == [marker]
