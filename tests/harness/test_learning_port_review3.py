"""Review 3: receipt consistency, formal admission and selector identity controls."""
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h
from g6.workforce import receipt_store as rs, repo_tests as rt
from tests.harness.test_learning_review4 import REPOSITORY, memory_stores
from tests.harness.test_proposed_checks import result


@pytest.fixture(autouse=True)
def _lead_learning_allowed(monkeypatch):
    # LEAD NOTE 2026-12-04 (0.4.0 wave 4, ruling L2): outcome history now holds learning unless a checked session
    # frame allows it, so a plain Python call records nothing. These tests are about what is recorded and reused,
    # not the hold (tests/harness/test_outcome_history_wiring.py covers it): learning is allowed here, and every
    # assertion stays as written.
    from g6.harness import outcome_history
    monkeypatch.setattr(outcome_history, "learning_reason", lambda: "")

FILE = 'test_pair.py'
A, B = FILE + '::test_a', FILE + '::test_b'
SOURCE = 'def test_a():\n    assert False\n\ndef test_b():\n    assert False\n'
SHA = hashlib.sha256(SOURCE.encode()).hexdigest()


def body(monkeypatch, *, passed=False):
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    raw = result([A] if passed else [B], [] if passed else [A])
    raw['completed'] = passed
    return rs._body(started_at='start', finished_at='finish', before={}, after={}, base_commit='b' * 40,
                    python='', requested=[FILE], found=raw)


@pytest.mark.parametrize('case,allowed', [
    ('honest-failure', True), ('honest-pass', True), ('invent-failure', False),
    ('invent-uncollected-pass', False), ('pass-failed-node', False), ('omitted-node', False),
    ('incomplete-pass', False), ('degraded-failure', False), ('wrong-verdict', False),
    ('bare-invented-pass', False),
])
def test_sidecar_reading_must_agree_with_original_receipt(monkeypatch, case, allowed):
    memory_stores(monkeypatch)
    passed = case in {'honest-pass', 'invent-uncollected-pass', 'incomplete-pass', 'bare-invented-pass'}
    original = body(monkeypatch, passed=passed)
    node = B if case in {'invent-failure', 'invent-uncollected-pass', 'bare-invented-pass'} else A
    if case == 'omitted-node':
        original['tests']['omitted'] = [node]
    if case == 'incomplete-pass':
        original['result']['completed'] = False
    if case == 'degraded-failure':
        original['result']['degraded'] = True
    if case == 'wrong-verdict':
        original['result']['verdict'] = 'timeout'
    reading = {'result': 'passed' if passed or case == 'pass-failed-node' else 'failed', 'collection': False}
    if case == 'bare-invented-pass':
        reading = 'passed'
    ident = rs._record(original, learning={'repository_id': REPOSITORY, 'check_digests': {FILE: SHA},
                                         'readings': {node: reading}})
    admitted = rs.lookup_learning(ident, artifact_digest=original['source_before'])
    status = h._status(admitted, node) if admitted else (False, False)
    assert any(status) is allowed
    assert rs.lookup(ident, artifact_digest=original['source_before']) == original


def stored_row(original, node=A, *, explicit=False):
    ident = rs._record(original)
    return {'schema': h.SCHEMA, 'repository_id': REPOSITORY, 'receipt': ident,
            'artifact_digest': original['source_before'], 'source_after': original['source_after'],
            'classification': 'defect_detected', 'origin': 'proposed', 'node': node,
            'modules': [], 'finding': 'R', 'method': 'review',
            'check': {'file': FILE, 'source': SOURCE, 'sha256': SHA, 'intent': 'preserve',
                      **({'test': node.partition('::')[2]} if explicit else {})}}


def traces(*outcomes):
    return [{'input': i, 'output': {'outcome': outcome}} for i, outcome in enumerate(outcomes)]


def formal_receipt(monkeypatch, outcomes):
    passed = outcomes == ('holds', 'holds')
    raw = result([A] if passed else [], [] if passed else [A])
    raw.update(completed=passed, probe_observations=traces(*outcomes) if outcomes is not None else None)
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    original = rs._body(started_at='start', finished_at='finish', before={}, after={}, base_commit='b' * 40,
                        python='', requested=[A], found=raw)
    rs._record(original, learning=rt._learning_binding(raw, [A], repository=REPOSITORY, check_digests={FILE: SHA}))
    return original


@pytest.mark.parametrize('base_traces,judge,allowed', [
    (('holds', 'holds'), True, True), (('holds', 'broken'), True, True),
    (('broken', 'broken'), True, False), (('not_replayable', 'broken'), True, False),
    (('holds', 'broken'), False, False), (None, True, False),
], ids=['passing-base', 'new-break-on-failed-base', 'no-new-break', 'unknown-base', 'no-judge', 'no-observations'])
def test_formal_admission_rejudges_receipted_traces(monkeypatch, base_traces, judge, allowed):
    memory_stores(monkeypatch)
    patch = formal_receipt(monkeypatch, ('broken', 'broken'))
    row = stored_row(patch)
    row['classification'] = 'counterexample'
    if judge:
        row['check']['judging'] = {'judge': {'call': 'g6.harness.verification_formal._judge', 'args': [2]},
                                  'keep_observations': True, 'patch_only': False}
    base = formal_receipt(monkeypatch, base_traces)
    row.update(base_receipt=rs._record(base), base_artifact_digest=base['source_before'],
               base_source_after=base['source_after'])
    assert h._admitted(row, REPOSITORY) is allowed


def test_receipt_binding_keeps_formal_observations(monkeypatch):
    memory_stores(monkeypatch)
    raw = result([A])
    raw.update(completed=True, probe_observations=traces('holds', 'holds'))
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    original = rs._body(started_at='start', finished_at='finish', before={}, after={}, base_commit='b' * 40,
                        python='', requested=[A], found=raw)
    binding = rt._learning_binding(raw, [A], repository=REPOSITORY, check_digests={FILE: SHA})
    assert binding.get('probe_observations') == raw['probe_observations']
    ident = rs._record(original, learning=binding)
    learned = rs.lookup_learning(ident, artifact_digest=original['source_before'])
    assert learned['probe_observations'] == raw['probe_observations']
    assert rs.lookup(ident, artifact_digest=original['source_before']) == original


@pytest.mark.parametrize('explicit', [False, True], ids=['fallback', 'explicit'])
def test_retention_and_identity_use_the_replayed_selector(monkeypatch, explicit):
    memory_stores(monkeypatch)
    for node in (A, B, A):
        original = body(monkeypatch)
        original.update(repository_id=REPOSITORY, check_digests={FILE: SHA},
                        readings={node: {'result': 'failed', 'collection': False}})
        original['result']['failed_ids'] = [node]
        # LEAD NOTE 2026-12-02 (ruling LPF2-R): the replayed node really failed its call, matching failed_ids.
        original['test_outcomes'][node]['call'] = 'failed'
        row = stored_row(original, node, explicit=explicit)
        h.ChainLedger(h.store_path(REPOSITORY)).append(h.KIND, digest(row), row)
    checks, origins, skipped = h.retained_checks(SimpleNamespace(repo=Path.cwd(), files=[]), 'R')
    assert not skipped and {check.test for check in checks} == {'test_a', 'test_b'}
    assert len(checks) == len(origins) == 2
    assert {check.id for check in checks} == {
        'retained-' + digest([SHA, FILE, selector])[:20] for selector in ('test_a', 'test_b')}
