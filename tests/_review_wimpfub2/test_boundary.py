"""Adversarial wire tests. Run with run_review.py REV; every test has a 45s kill timer."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core.ledger import canonical, ChainLedger
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig
from tests._review_wimprover2.test_malformed import server_for, request

CAP = 1_048_576


def surface_for(tmp_path):
    wf, _ = rig.build(7)
    surface = Surface({'arith': {'workflow': wf, 'workspace': tmp_path / 'ws'}},
                      workflow_root=tmp_path / 'workflows')
    assert surface.harness('arith').confirm('Fixture person')['code'] == 'G6_E_META_CONFIRMED'
    return surface


# LEAD NOTE 2026-12-10 (wimp-fu-b r3 F1): the fix needs a hunk in the bound cloud_consent.py; strict xfail until issuance.
@pytest.mark.xfail(strict=True, reason='F1: bound cloud_consent.py hunk held for issuance (RELEASE_LIMITS_050)')
def test_repair_enrichment_cannot_push_measured_reply_over_cap(tmp_path, monkeypatch):
    surface = surface_for(tmp_path)
    count = [1]

    def failed_load():
        raise ValueError('R' * count[0])

    monkeypatch.setattr(surface, '_load', failed_load)
    # Keep the actual discovery-error path; fit its complete library envelope just below the cap.
    first = len(canonical(surface.inspect('arith')).encode())
    count[0] = 2
    slope = len(canonical(surface.inspect('arith')).encode()) - first
    count[0] = 1 + (CAP - 64 - first) // slope
    before = surface.inspect('arith')
    assert CAP - 100 < len(canonical(before).encode()) < CAP
    reply = request(surface, 'metaharness_inspect', {'workflow': 'arith'})
    assert check_envelope(reply) == []
    size = len(canonical(reply).encode())
    assert size <= CAP, f'final MCP reply exceeds canonical cap after enrichment: {size} > {CAP}'


def test_saved_workflow_is_measured_before_json_decoder(tmp_path, monkeypatch):
    from g6.metaharness import declarative
    surface = Surface(workflow_root=tmp_path / 'workflows')
    folder = surface.workflow_root / 'saved'
    folder.mkdir(parents=True)
    text = json.dumps({'oversized': 'X' * (CAP + 1)})
    (folder / 'workflow.json').write_text(text, encoding='utf-8')
    decoder = declarative._decode_json
    decoded = []

    def observe(raw):
        decoded.append(len(raw.encode()))
        return decoder(raw)

    monkeypatch.setattr(declarative, '_decode_json', observe)
    reply = request(surface, 'metaharness_inspect', {'workflow': 'saved'})
    assert check_envelope(reply) == []
    assert not any(size > CAP for size in decoded), f'over-cap saved JSON reached decoder first: {decoded}'


def test_oversized_retained_candidate_is_withheld_before_evaluation(tmp_path):
    surface = surface_for(tmp_path)
    proposal = surface.propose('arith', session='fixture', profile={
        'routing': {'answer': 'local'},
        'prompt': 'CAREFUL: add the two numbers digit by digit.'})['proposal_digest']
    mh = surface.harness('arith')
    path = mh.workspace / 'ledger.jsonl'
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    path.unlink()
    chain = ChainLedger(path)
    for row in rows:
        if row['kind'] == 'candidate' and row['id'] == proposal:
            row['body']['retained_metadata'] = 'Z' * (CAP + 1)
            assert len(canonical(row['body']).encode()) > CAP
        chain.append(row['kind'], row['id'], row['body'])
    # Fresh process-like surface: no previously rebuilt candidate can mask the read.
    fresh = Surface(surface._config, workflow_root=surface.workflow_root)
    assert fresh.harness('arith').ledger.rows('evaluation') == []
    reply = request(fresh, 'metaharness_evaluate', {'workflow': 'arith', 'proposal_digest': proposal})
    assert reply['code'] == 'G6_E_META_WORKFLOW_INVALID', (
        f'over-cap retained candidate was used; reply code={reply.get("code")}, '
        f'evaluations={len(fresh.harness("arith").ledger.rows("evaluation"))}')
    assert fresh.harness('arith').ledger.rows('evaluation') == []


@pytest.mark.parametrize('depth', [72, 160])
def test_deep_retained_json_still_returns_full_mcp_envelope(tmp_path, depth):
    surface = surface_for(tmp_path)
    mh = surface.harness('arith')
    value = 'small leaf'
    for _ in range(depth):
        value = [value]
    ChainLedger(mh.workspace / 'ledger.jsonl').append('evaluation', 'deep-evidence', {'nested': value})
    reply = request(surface, 'metaharness_inspect', {'workflow': 'arith'})
    assert {'completion_state', 'warning_card', 'evidence', 'request_id', 'run_id'} <= reply.keys(), reply
    assert check_envelope(reply) == []


def test_g6_improve_status_oversized_folder_is_withheld(tmp_path):
    from g6.mcp.cloud_consent import request_grant

    class Dialog:
        async def elicit_form(self, **kwargs):
            return SimpleNamespace(action='accept', content={'value': 'Fixture person'})

    async def flow():
        context = SimpleNamespace(session=Dialog(), request_id='fixture')
        assert (await request_grant(context, 'improvement', 'openai:codex'))['status'] == 'granted'
        async with Client(server_for(Surface(workflow_root=tmp_path / 'workflows')),
                          client_info=Implementation(name='codex', version='fub2')) as client:
            # Absolute locator stays below this test's own folder, even on malformed-path handling.
            folder = str(tmp_path / ('FUB2_OVERSIZE_' * 85_000))
            result = await client.call_tool('g6_improve_status', {'folder': folder}, raise_on_error=False)
            assert not result.is_error, result.content
            return result.data if isinstance(result.data, dict) else result.structured_content

    reply = asyncio.run(flow())
    assert check_envelope(reply) == []
    size = len(canonical(reply).encode())
    assert size <= CAP, f'g6_improve_status echoed over-cap content: {size} > {CAP}'
    assert reply['completion_state'] == 'blocked-escalated'
    assert reply['measured_bytes'] > reply['cap_bytes'] == CAP
