"""A missing enum detail must be noticed by the committed all-details test."""
from pathlib import Path
from types import ModuleType
import uuid

import pytest

from tests.harness import test_asserted_report as lane


@pytest.mark.parametrize('detail', ['verdict', 'rule', 'new-observed-detail'])
def test_committed_parity_rejects_a_missing_reported_detail(monkeypatch, detail):
    root = Path(__file__).resolve().parents[2]
    source = (root / 'src/g6/harness/patch_report.py').read_text(encoding='utf-8')
    old, new = {
        'verdict': (
            'f"{code(one.get(\'file\'))}. {prefix}reviewer verdict: {code(one.get(\'verdict\'))}."',
            'f"{code(one.get(\'file\'))}."'),
        'rule': ('{code(one.get(\'rule\'))}; ', '{code(\'\')}; '),
        'new-observed-detail': ('lines = ["## What the reviews found"]',
            'lines = ["## What the reviews found", "- Observed source digest: " + code("new-source-digest-2030")]'),
    }[detail]
    assert source.count(old) == 1
    path = root / '.review/mut' / ('parity-' + detail + '-' + uuid.uuid4().hex + '.py')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source.replace(old, new), encoding='utf-8')
    mutant = ModuleType('review4_parity_mutant')
    exec(compile(path.read_text(encoding='utf-8'), str(path), 'exec'), vars(mutant))
    monkeypatch.setattr(lane, 'completion_report', mutant.completion_report)
    # The observed branch still prints the reviewer verdict; only the asserted
    # record loses it. The method must catch both enum and free-text omissions.
    with pytest.raises(AssertionError, match='observed details missing'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')
