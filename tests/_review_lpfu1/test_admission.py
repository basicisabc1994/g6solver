"""Review-only receipt and judge disagreement probes; no execution boundary replaced."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h, verification_search as vs
from g6.workforce import receipt_store as rs, repo_tests as rt
from tests.harness.test_learning_port_followup import FILE, SHA, SOURCE
from tests.harness.test_learning_review4 import memory_stores, REPOSITORY
from tests.harness.test_proposed_checks import result
from tests.harness.test_learning_fu_review2_retention import formal_case, search


@pytest.mark.parametrize('skipped', [False, True], ids=['control-pass', 'skipped-leaf'])
def test_aggregate_pass_cannot_hide_a_skipped_leaf(monkeypatch, skipped):
    memory_stores(monkeypatch)
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    a, b = FILE + '::test_a', FILE + '::test_b'
    raw = result([a, b])
    raw['completed'] = True
    if skipped:
        raw['test_outcomes'][b]['call'] = 'skipped'
        raw.update(passed=1, not_passed=1, total=1)
    assert rt.read_report(raw).valid
    assert vs.reading(raw, FILE)['result'] == ('error' if skipped else 'passed')
    body = rs._body(started_at='s', finished_at='f', before={}, after={}, base_commit='b' * 40,
                    python='', requested=[FILE], found=raw)
    binding = rt._learning_binding(raw, [FILE], repository=REPOSITORY, check_digests={FILE: SHA})
    # Corrupt only the mutable sidecar, leaving the immutable run's skipped count intact.
    binding['readings'][FILE] = {'result': 'passed', 'collection': False}
    ident = rs._record(body, learning=binding)
    learned = rs.lookup_learning(ident, artifact_digest=body['source_before'])
    h.record_stated(SimpleNamespace(repo=Path.cwd(), files=[]), {FILE: SOURCE},
                    [{'receipt': ident, 'provenance': 'stated'}], artifact=body['source_before'])
    loaded = h.read(Path.cwd())
    assert h._status(learned, FILE) == ((False, False) if skipped else (True, False)), (
        body['result'], learned['readings'], [row['classification'] for row in loaded.rows])


@pytest.mark.parametrize('corrupt', [False, True], ids=['control-judge', 'unreadable-judge'])
def test_unreadable_formal_judge_descriptor_cannot_admit_counterexample(monkeypatch, corrupt):
    change, check, _, origin, mode = formal_case(monkeypatch)
    mode['base'] = 'not_replayable'
    found = search(change, [check], {check.id: origin})
    one, node, patch, base, classification, label, differs = found.outcomes[0]
    assert classification == 'check_error'
    rows = []
    with monkeypatch.context() as local:
        local.setattr(h, '_record', lambda root, row: rows.append(row))
        h.record_check(change, one, node, patch, base, classification, origin=label,
                       refuted_by_difference=differs)
    [row] = rows
    row['classification'] = 'counterexample'
    if corrupt:
        row['check']['judging']['judge']['call'] = ['unreadable']
        assert h._judging(row['check']['judging']) is None
    h.ChainLedger(h.store_path(REPOSITORY)).append(h.KIND, digest(row), row)
    loaded = h.read(change.repo)
    assert not loaded.retained, [r['classification'] for r in loaded.rows]


@pytest.mark.parametrize('scope', ['leaf', 'file'], ids=['control-leaf', 'expanded-file'])
def test_sidecar_cannot_expand_a_leaf_run_to_whole_file(monkeypatch, scope):
    memory_stores(monkeypatch)
    # LEAD NOTE 2026-12-04 (0.4.0 wave 4, ruling L2): outcome history now holds learning unless a checked session
    # frame allows it, so a plain Python call records nothing. This test is about sidecar scope, not the hold:
    # learning is allowed here so the leaf control can record; every assertion stays as written.
    monkeypatch.setattr(h, 'learning_reason', lambda: '')
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    leaf = FILE + '::test_a'
    raw = result([leaf])
    raw['completed'] = True
    body = rs._body(started_at='s', finished_at='f', before={}, after={}, base_commit='b' * 40,
                    python='', requested=[leaf], found=raw)
    selector = leaf if scope == 'leaf' else FILE
    ident = rs._record(body, learning={'repository_id': REPOSITORY, 'check_digests': {FILE: SHA},
                      'readings': {selector: {'result': 'passed', 'collection': False}}})
    learned = rs.lookup_learning(ident, artifact_digest=body['source_before'])
    # The downstream row gate protects itself separately; this defect is the learning lookup's broader reading.
    h.record_stated(SimpleNamespace(repo=Path.cwd(), files=[]), {selector: SOURCE},
                    [{'receipt': ident, 'provenance': 'stated'}], artifact=body['source_before'])
    assert bool(h.read(Path.cwd()).rows) is (scope == 'leaf')
    assert h._status(learned, selector) == ((True, False) if scope == 'leaf' else (False, False)), learned['readings']
