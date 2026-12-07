"""Separate residual pre-existing boundaries from repair-3 regressions."""
import subprocess
from types import ModuleType
import pytest
from _pytest.outcomes import Failed
from tests._review_clarityfu2r4 import test_candidates as candidates
from tests._review_clarityfu2r4.test_audit import ROOT

@pytest.mark.parametrize('case', ['activity-label', 'crash-explanation', 'inconsistent-explanation'])
def test_boundary_also_existed_at_followup_base(monkeypatch, case):
    source = subprocess.check_output(['git', 'show', '4a2d68cc:tests/harness/test_asserted_report.py']).decode('utf-8')
    path = ROOT / '.review/mut' / ('base-' + case + '.py')
    path.write_text(source, encoding='utf-8')
    base = ModuleType('base_parity')
    exec(compile(source, str(path), 'exec'), vars(base))
    monkeypatch.setattr(candidates, 'lane', base)
    with pytest.raises(Failed, match='DID NOT RAISE'):
        if case == 'activity-label':
            candidates.test_enclosing_attribution_requires_the_own_field_label(monkeypatch, 'activity', 'wrong-label')
        else:
            candidates.test_fixed_run_explanation_cannot_be_silently_omitted(
                monkeypatch, 'crashed' if case == 'crash-explanation' else 'run_inconsistent', 'omitted-explanation')
