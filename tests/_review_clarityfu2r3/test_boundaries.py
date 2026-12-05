"""Passing boundary controls for the review's targeted checks."""
from copy import deepcopy

import pytest

from tests.harness import test_asserted_report as lane


@pytest.mark.parametrize('kind,observed_prefix,asserted_prefix', [
    ('review-loop', '- **Boundary:**', '- Reported boundary:'),
    ('review-loop', '- **Open:**', '- Reported review '),
    ('review-loop', '- **Note:**', '- **Note:**'),
    ('scout-ran', '- Ran ', '- Reported set '),
    ('failing-probe', '- `` parity_', '- Reported failing probe:'),
    ('base-run', '- **Tested:** 1 of', '- **Tested:** the stated checks'),
    ('activity', '- **Tested:** the proposed', '- **Tested:** the proposed'),
    ('demonstrated', '- `` parity_', '- `` parity_'),
])
@pytest.mark.parametrize('fault', ['kept', 'unattributed'])
def test_inline_extensions_have_their_own_attribution(monkeypatch, kind, observed_prefix, asserted_prefix, fault):
    loop = kind in ('review-loop', 'scout-ran', 'failing-probe')
    original = lane.completion_report if loop else lane.render
    seen = set()

    def changed(value, *args):
        text = original(value, *args)
        status = value['evidence_status']
        seen.add(status)
        prefix = observed_prefix if status == 'observed_by_g6' else asserted_prefix
        lines = text.splitlines()
        target = next(i for i, line in enumerate(lines) if line.startswith(prefix))
        label = 'Reported source digest' if status == 'asserted' and fault == 'kept' else 'Source digest'
        if kind == 'demonstrated' and status == 'asserted':
            lines[target] += ';'
        lines[target] += f' {label}: `fresh-digest`.'
        return '\n'.join(lines)

    monkeypatch.setattr(lane, 'completion_report' if loop else 'render', changed)
    if fault == 'kept':
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind)
    else:
        with pytest.raises(AssertionError, match='reported detail lacks attribution'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind)
    assert seen == {'observed_by_g6', 'asserted'}


@pytest.mark.parametrize('line', [
    '- Reported source digest: `fresh-digest`.',
    '- Unrelated value: Reported source digest: `fresh-digest`.',
    '| Reported source digest: `fresh-digest` |',
    '- `Reported source digest`: `fresh-digest`.',
    '- Source digest: `fresh-digest`.\n- Reported unrelated value: `fresh-digest`.',
    '- Source digest: `fresh-digest`. `Reported`.',
])
def test_digest_cannot_borrow_attribution_from_nonstructural_text(monkeypatch, line):
    original = lane.completion_report

    def changed(value, review):
        text = original(value, review)
        if value['evidence_status'] == 'observed_by_g6':
            return text.replace('## What the reviews found', '## What the reviews found\n- Source digest: `fresh-digest`.')
        return text.replace('- Reported reason:', line + '\n- Reported reason:')

    monkeypatch.setattr(lane, 'completion_report', changed)
    if line.startswith('- Reported source digest:'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')
    else:
        with pytest.raises(AssertionError, match='reported detail lacks attribution|observed details missing'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')


@pytest.mark.parametrize('fault', ['kept', 'wrong-owner'])
@pytest.mark.parametrize('error', ['', 'last-error-only'])
def test_fixed_reason_keeps_last_review_error_ownership(monkeypatch, error, fault):
    original = lane.completion_report

    def changed(value, review):
        value = deepcopy(value)
        value.update(reason='a review failed')
        value['reviews'][1]['error'] = error
        text = original(value, review)
        if fault == 'wrong-owner' and error and value['evidence_status'] == 'asserted':
            text = text.replace('Reported reviewer error: `last-error-only`.', '')
            text = text.replace('Reported reviewer error:', 'Reported reviewer error: `last-error-only`. Reported other error:', 1)
        return text

    monkeypatch.setattr(lane, 'completion_report', changed)
    if fault == 'wrong-owner' and error:
        with pytest.raises(AssertionError, match='observed details missing'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop', review_count=2)
    else:
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop', review_count=2)
