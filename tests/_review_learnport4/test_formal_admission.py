"""A hash-valid outcome must still agree with the formal judge of its receipted traces."""
import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h, verification_search as vs
from tests.harness.test_learning_fu_review2_retention import formal_case, search


@pytest.mark.parametrize('base_mode', ['holds', 'not_replayable'], ids=['control', 'unplayable-base'])
def test_counterexample_admission_checks_the_formal_judge_even_when_base_passed(monkeypatch, base_mode):
    change, check, placed, origin, mode = formal_case(monkeypatch)
    mode['base'] = base_mode
    done = search(change, [check], {check.id: origin})
    actual = 'counterexample' if base_mode == 'holds' else 'check_error'
    assert done.activities[0]['result'] == actual, done.activities
    one, node, patch, base, classification, label, differs = done.outcomes[0]
    assert classification == actual
    # The base's pytest call passed even when its trace could not be replayed.
    assert vs.reading(base, node)['result'] == 'passed'
    # Capture the writer's own row, then corrupt only its classification in a valid chain.
    # Its original receipts, check bytes, observations and compiler metadata stay unchanged.
    rows = []
    with monkeypatch.context() as local:
        local.setattr(h, '_record', lambda root, row: rows.append(row))
        h.record_check(change, one, node, patch, base, classification, origin=label,
                       refuted_by_difference=differs)
    [row] = rows
    row['classification'] = 'counterexample'
    h.ChainLedger(h.store_path(h.repository_id(change.repo))).append(h.KIND, digest(row), row)
    loaded = h.read(change.repo)
    assert bool(loaded.retained) is (actual == 'counterexample'), (
        actual, [row['classification'] for row in loaded.rows])
