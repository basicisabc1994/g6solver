"""Independent metadata signals and judge refusal paths on execution-owned rows."""
import pytest

from g6.harness import outcome_history as h, verification_formal as vf
from tests.harness.test_learning_port_followup import formal_row
from tests.harness.test_learning_review4 import REPOSITORY


@pytest.mark.parametrize('key', ['template_instance', 'template', 'template_id'])
@pytest.mark.parametrize('template', ['state_invariant.v1', 'unknown_template.v1'])
def test_each_template_signal_alone_requires_its_judge(monkeypatch, key, template):
    _, row = formal_row(monkeypatch)
    row['check'].pop('judging')
    row['check'].pop('template_instance')
    row['check'][key] = template
    assert not h._admitted(row, REPOSITORY)


@pytest.mark.parametrize('verdict', ['counterexample', 'check_error', 'not_refuted', 'fails_on_base_too',
                                    'defect_detected', 'raises'])
def test_patch_only_admission_requires_exact_judge_verdict(monkeypatch, verdict):
    _, row = formal_row(monkeypatch, intent='change')
    called = []

    def judge(*args):
        called.append(args)
        if verdict == 'raises':
            raise RuntimeError('review judge could not read trace')
        return {'result': verdict}

    monkeypatch.setattr(vf, '_judge', judge)
    assert h._admitted(row, REPOSITORY) is (verdict == 'counterexample')
    assert len(called) == 1
    receipt = h._receipt(row)
    assert called[0][2]['observations'] == receipt['probe_observations']
    assert called[0][3] is None
