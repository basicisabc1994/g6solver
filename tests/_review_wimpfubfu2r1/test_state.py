"""State controls for the empty refused ledger, exercised through MCP."""
import json

import pytest

from g6.core.ledger import ChainLedger, LedgerError
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig
from test_edges import CAP, server_for, call, refusal


def candidate_fixture(tmp_path):
    workflow, stub = rig.build(7)
    config = {'arith': {'workflow': workflow, 'workspace': tmp_path / 'workspace'}}
    surface = Surface(config, workflow_root=tmp_path / 'workflows')
    mh = surface.harness('arith')
    assert mh.confirm('Fixture person')['code'] == 'G6_E_META_CONFIRMED'
    proposed = surface.propose('arith', session='fixture', profile={
        'routing': {'answer': 'local'}, 'prompt': 'CAREFUL: add the two numbers digit by digit.'})
    return surface, proposed['proposal_digest'], mh.workspace / 'ledger.jsonl', stub


def oversize(path, proposal):
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    path.unlink()
    chain = ChainLedger(path)
    for row in rows:
        if row['kind'] == 'candidate' and row['id'] == proposal:
            row['body']['extra_retained_metadata'] = 'Z' * (CAP + 1)
        chain.append(row['kind'], row['id'], row['body'])


@pytest.mark.parametrize('writer', ['append', 'add_vault', 'add_incident'])
def test_empty_refused_view_rejects_all_public_writers(tmp_path, monkeypatch, declared_mcp_grants, writer):
    surface, proposal, path, stub = candidate_fixture(tmp_path)
    oversize(path, proposal)
    fresh = Surface(surface._config, workflow_root=surface.workflow_root)
    before, calls = path.read_bytes(), stub.calls
    result, schema = call(server_for(fresh, monkeypatch), 'metaharness_evaluate', {
        'workflow': 'arith', 'proposal_digest': proposal})
    reply = refusal(result, schema)
    assert reply['measured_bytes'] > reply['cap_bytes'] == CAP
    retained = fresh.harness('arith').ledger
    assert retained.rows() == []
    with pytest.raises(LedgerError):
        if writer == 'append':
            retained.append('evaluation', 'forbidden', {})
        elif writer == 'add_vault':
            retained.add_vault('forbidden', 'digest', files=1, roots=1)
        else:
            retained.add_incident('fixture', digest='digest')
    assert retained.rows() == []
    assert path.read_bytes() == before and stub.calls == calls


def test_valid_candidate_can_append_evaluation_after_fresh_read(tmp_path, monkeypatch, declared_mcp_grants):
    surface, proposal, path, stub = candidate_fixture(tmp_path)
    fresh = Surface(surface._config, workflow_root=surface.workflow_root)
    before, calls = path.read_bytes(), stub.calls
    result, _ = call(server_for(fresh, monkeypatch), 'metaharness_evaluate', {
        'workflow': 'arith', 'proposal_digest': proposal})
    assert not result.is_error
    assert result.structured_content['code'] == 'G6_E_META_EVALUATED'
    assert len(fresh.harness('arith').ledger.rows('evaluation')) == 1
    assert path.read_bytes().startswith(before) and path.read_bytes() != before
    assert stub.calls > calls


def test_a_new_surface_recovers_after_retained_bytes_are_repaired(tmp_path, monkeypatch, declared_mcp_grants):
    surface, proposal, path, _ = candidate_fixture(tmp_path)
    ordinary = path.read_bytes()
    oversize(path, proposal)
    fresh = Surface(surface._config, workflow_root=surface.workflow_root)
    refusal(*call(server_for(fresh, monkeypatch), 'metaharness_inspect', {'workflow': 'arith'}))
    path.write_bytes(ordinary)
    repaired = Surface(surface._config, workflow_root=surface.workflow_root)
    result, _ = call(server_for(repaired, monkeypatch), 'metaharness_evaluate', {
        'workflow': 'arith', 'proposal_digest': proposal})
    assert not result.is_error
    assert result.structured_content['code'] == 'G6_E_META_EVALUATED'
