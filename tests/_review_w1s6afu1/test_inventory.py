"""Tip inventory regressions; only scan the named committed files."""
import json
from pathlib import Path

import pytest
from tests.s16r1.test_source_test_inventory import scan, MANIFEST

ROOT = Path(__file__).resolve().parents[2]

@pytest.mark.parametrize('path', [
    'tests/_review_w1s6a2/test_remaining_boundaries.py',
    'tests/harness/test_model_free_repair3.py',
    'tests/harness/test_model_free_followup1.py',
], ids=['lead-stub-correction', 'repair3-control', 'followup-control'])
def test_committed_source_inventory_matches_tip(path):
    recorded = json.loads(MANIFEST.read_text(encoding='utf-8'))
    actual = scan([ROOT / path])
    assert actual, 'control: the selected committed source has inventory entries'
    mismatches = {node: {'expected': recorded[node]['fingerprint'], 'actual': row['fingerprint']}
                  for node, row in actual.items() if recorded[node]['fingerprint'] != row['fingerprint']}
    assert not mismatches, mismatches


def test_followup_source_is_not_certificate_bound():
    # The sole changed source path is read directly from the reviewed three-commit diff.
    import subprocess
    changed = subprocess.check_output(['git', 'diff', '--name-only', '70e44e1d', '4891fb9c'], encoding='utf-8').splitlines()
    sources = [p.removeprefix('src/') for p in changed if p.startswith('src/')]
    assert sources == ['g6/harness/model_free_probes.py']
    certificates = list((ROOT / 'src').glob('**/certificate/certificate.json'))
    assert len(certificates) == 5
    for certificate in certificates:
        body = certificate.read_text(encoding='utf-8')
        assert all(path not in body for path in sources), certificate
