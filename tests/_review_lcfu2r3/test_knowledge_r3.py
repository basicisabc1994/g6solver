"""Review 3 of follow-up 2: knowledge deletion after LC3-1, and whether a pre-upgrade registration is reachable."""
import os
from dataclasses import replace

import pytest

from g6._context_engine import _engine as engine
from g6._context_engine._registry import ProjectStore
from tests._review_lcfu2r3.test_cleanup_r3 import base_id
from tests.knowledge.corpus.rig import make, serve

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')


def _corrupt_earlier(rig):
    old = ProjectStore(replace(rig.binding, project=base_id(rig.project)))
    old.folder.mkdir(parents=True)
    old.path.write_bytes(b'not a database ' * 64)   # a pre-upgrade registry G6 cannot read, and never will
    return old


def test_control_a_second_run_finishes_once_the_earlier_registry_is_readable(files, monkeypatch):
    rig = make(files, monkeypatch, name='Repo')
    source = rig.add(backends=())['source']
    old = _corrupt_earlier(rig)
    with pytest.raises(engine.Refused):
        engine.delete(rig.local('delete'), source, complete=True, attribution='Reviewer')
    old.path.unlink()                                 # the person repairs the earlier registry
    again = engine.delete(rig.local('delete'), source, complete=True, attribution='Reviewer')
    assert again['state'] == 'deleted' and again['audit_copies'] == 'removed'


def test_run_the_deletion_again_never_finishes_when_the_earlier_registry_is_damaged(files, monkeypatch):
    """R3-2: LC3-1's refusal says "run the deletion again", but a damaged (not merely locked) pre-upgrade registry
    stays damaged: every later run deletes nothing new and refuses again with the same words, so the person can never
    get a reply that the deletion they asked for happened, and the refusal never says that the current source WAS
    deleted (removed from search, grants revoked)."""
    rig = make(files, monkeypatch, name='Repo')
    source = rig.add(backends=())['source']
    _corrupt_earlier(rig)
    reasons = []
    for _ in range(3):
        try:
            engine.delete(rig.local('delete'), source, complete=True, attribution='Reviewer')
            reasons.append('deleted')
        except engine.Refused as exc:
            reasons.append(exc.reason)
    assert ProjectStore(rig.binding).registration(source).state == 'deleted'
    told = reasons[-1]
    assert told == 'deleted' or ('run the deletion again' not in told and 'deleted' in told), (
        f'three runs: {reasons}; the current source is deleted, yet each reply refuses and asks for another run')


def test_mcp_a_pre_upgrade_registration_can_be_deleted_as_the_limit_says(files, monkeypatch):
    """R3-3 (follow-up wide, not repair 2): project_id's Limit says older records "stay readable to deletion", and
    _engine.delete looks in the pre-upgrade store; but g6_knowledge_delete first looks the id up in the CURRENT store
    only (mcp/knowledge.py:399-404) and refuses G6_E_KNOWLEDGE_SOURCE. Registration ids are random, so a pre-upgrade
    registration is only ever in the pre-upgrade store: through MCP it can never be deleted."""
    pytest.importorskip('fastmcp')
    from g6.mcp import build_server
    from tests.core.test_mcp_knowledge import Dialog, call

    rig = make(files, monkeypatch, name='Repo')
    serve(rig, monkeypatch)
    current = rig.binding
    rig.binding = replace(current, project=base_id(rig.project))
    source = rig.add(backends=())['source']           # registered before the upgrade
    old = ProjectStore(rig.binding)
    rig.binding = current
    reply = call(build_server(), 'g6_knowledge_delete', {'source': source, 'complete': True}, Dialog()).data
    assert old.registration(source).state == 'deleted', (
        f'the pre-upgrade registration stays {old.registration(source).state!r}; the reply: {reply.get("error")}')


def test_control_mcp_deletes_a_current_registration(files, monkeypatch):
    pytest.importorskip('fastmcp')
    from g6.mcp import build_server
    from tests.core.test_mcp_knowledge import Dialog, call

    rig = make(files, monkeypatch, name='Repo')
    serve(rig, monkeypatch)
    source = rig.add(backends=())['source']
    reply = call(build_server(), 'g6_knowledge_delete', {'source': source, 'complete': True}, Dialog()).data
    assert reply['ok'] is True and ProjectStore(rig.binding).registration(source).state == 'deleted'


def test_mcp_lc3_1_refusal_does_not_say_the_source_was_deleted(files, monkeypatch):
    """R3-2 through the surface of record: the reply is blocked-escalated with only "[G6_E_KNOWLEDGE_STATE] the earlier
    registry could not be read; run the deletion again", while the current source has been deleted."""
    pytest.importorskip('fastmcp')
    import json

    from g6.mcp import build_server
    from tests.core.test_mcp_knowledge import Dialog, call

    rig = make(files, monkeypatch, name='Repo')
    serve(rig, monkeypatch)
    source = rig.add(backends=())['source']
    _corrupt_earlier(rig)
    reply = call(build_server(), 'g6_knowledge_delete', {'source': source, 'complete': True}, Dialog()).data
    assert ProjectStore(rig.binding).registration(source).state == 'deleted'
    said = json.dumps(reply)
    assert reply.get('ok') is True or 'deleted' in said.lower(), (
        f'the source is deleted, but the person is told only: {reply.get("error")}')
