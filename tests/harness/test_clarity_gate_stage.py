# SPDX-License-Identifier: Apache-2.0
"""Rule 1 W11: withheld receipts may qualify the gate, never reject a passing review."""
from tests.harness.test_patch_review import ADD, GOOD, NEGATIVE, Recorded, repo, result, review  # noqa: F401


def test_rule1_withheld_receipt_keeps_passing_review_supported(repo, monkeypatch):  # noqa: F811 - imported pytest fixture
    (repo / 'calc.py').write_text(GOOD)
    passed = {**result([ADD, NEGATIVE]), 'receipt_withheld': 'synthetic withheld receipt'}
    Recorded(monkeypatch, {(ADD, NEGATIVE): passed, ('test_calc.py',): passed})
    reply = review(repo, claim='Fixed addition; all tests pass and it is production ready.')
    assert reply['assessment']['outcome'] == 'supported_within_scope'
    assert reply['completion_state'] == 'qualified-draft'
    assert reply['merge']['status'] == 'requires_separate_approval'
    assert reply['gate']['findings'] and reply['merge']['reasons']
    report = reply['assessment']['report']
    assert '**Supported within its stated scope**' in report
    assert 'every requirement passed a stated check' in report
    assert 'G6 did not run it' not in report
