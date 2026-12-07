"""Exercise admission with original receipts, source, and trace observations."""
import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h
from tests.harness.test_learning_fu_review2_retention import formal_case, search
from tests.harness.test_learning_review4 import REPOSITORY


def captured(monkeypatch, *, intent='preserve', base='holds'):
    change, check, _, origin, mode = formal_case(monkeypatch, intent=intent)
    mode['base'] = base
    done = search(change, [check], {check.id: origin})
    one, node, patch, before, classification, label, differs = done.outcomes[0]
    rows = []
    with monkeypatch.context() as local:
        local.setattr(h, '_record', lambda root, row: rows.append(row))
        h.record_check(change, one, node, patch, before, classification, origin=label,
                       refuted_by_difference=differs)
    [row] = rows
    return change, row, classification


@pytest.mark.parametrize('missing', [False, True], ids=['control-intact', 'missing-descriptor'])
def test_formal_missing_descriptor_cannot_fall_back_to_pytest(monkeypatch, missing):
    change, row, actual = captured(monkeypatch, base='not_replayable')
    assert actual == 'check_error'
    row['classification'] = 'counterexample'
    assert h._judged_its_own_way(row['check']['template_instance'])
    if missing:
        del row['check']['judging']
    h.ChainLedger(h.store_path(REPOSITORY)).append(h.KIND, digest(row), row)
    loaded = h.read(change.repo)
    assert not loaded.rows, [r['classification'] for r in loaded.rows]


@pytest.mark.parametrize('metadata', ['intact', 'wrong-count', 'no-judge', 'no-args'],
                         ids=['control-judge', 'judge-check-error', 'no-judge', 'judge-unusable'])
def test_patch_only_counterexample_must_agree_with_its_judge(monkeypatch, metadata):
    change, row, actual = captured(monkeypatch, intent='change')
    assert actual == 'counterexample' and 'base_receipt' not in row
    judging = row['check']['judging']
    if metadata == 'wrong-count':
        judging['judge']['args'] = [2]
    elif metadata == 'no-judge':
        judging['judge'] = None
    elif metadata == 'no-args':
        judging['judge']['args'] = []
    restored = h._judging(judging)
    assert restored is not None
    if metadata == 'wrong-count':
        receipt = h._receipt(row)
        assert restored['judge']('change', {'result': 'failed', 'detail': '',
            'observations': receipt['probe_observations']}, None)['result'] == 'check_error'
    elif metadata == 'no-args':
        with pytest.raises(TypeError):
            restored['judge']('change', {'result': 'failed', 'detail': ''}, None)
    h.ChainLedger(h.store_path(REPOSITORY)).append(h.KIND, digest(row), row)
    loaded = h.read(change.repo)
    assert bool(loaded.rows) is (metadata == 'intact'), [r['classification'] for r in loaded.rows]
