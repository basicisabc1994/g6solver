"""Independent parity boundary reproductions; all renderer changes are in memory."""
from copy import deepcopy
import pytest
from tests.harness import test_asserted_report as lane


@pytest.mark.parametrize('fault', ['kept', 'unattributed'])
@pytest.mark.parametrize('placement', ['inline-loop', 'inline-joined', 'assessment', 'value-label'])
def test_each_extension_needs_its_own_attribution(monkeypatch, placement, fault):
    original = lane.render if placement == 'assessment' else lane.completion_report
    seen = set()

    def changed(value, *args):
        text = original(value, *args)
        status = value['evidence_status']
        seen.add(status)
        if status == 'observed_by_g6':
            if placement in ('inline-loop', 'inline-joined'):
                target = next(x for x in text.splitlines() if x.startswith('- **Boundary:**'))
                return text.replace(target, target + ' Source digest: `fresh-digest`.')
            if placement == 'value-label':
                return text.replace('## What the reviews found', '## What the reviews found\n- Source digest: `fresh-digest`.')
            return text.replace('## Reproduced findings', '## Reproduced findings\n- Source digest: `fresh-digest`.')
        label = 'Reported source digest' if fault == 'kept' else 'Source digest'
        if placement in ('inline-loop', 'inline-joined'):
            target = next(x for x in text.splitlines() if x.startswith('- Reported boundary:'))
            return text.replace(target, (target.removesuffix('.') if placement == 'inline-joined' else target) + f' {label}: `fresh-digest`.')
        if placement == 'value-label':
            prefix = 'plain; ' if fault == 'kept' else ''
            return text.replace('- Reported reason:', f'- Reported unrelated value: {prefix}{label}: `fresh-digest`.\n- Reported reason:')
        return text.replace('## Reproduced findings', f'## Reproduced findings\n- {label}: `fresh-digest`.')

    monkeypatch.setattr(lane, 'render' if placement == 'assessment' else 'completion_report', changed)
    kind = 'static-finding' if placement == 'assessment' else 'review-loop'
    if fault == 'kept':
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind)
    else:
        with pytest.raises(AssertionError, match='reported detail lacks attribution|observed details missing'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind)
    assert seen == {'observed_by_g6', 'asserted'}


@pytest.mark.parametrize('reason', ['a review failed', 'other reason'])
def test_real_no_clean_reason_is_accepted(monkeypatch, reason):
    original = lane.completion_report
    seen = set()
    def supplied(value, review):
        value = deepcopy(value)
        value['reason'] = reason
        seen.add(value['evidence_status'])
        return original(value, review)
    monkeypatch.setattr(lane, 'completion_report', supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')
    assert seen == {'observed_by_g6', 'asserted'}


@pytest.mark.parametrize('verdict', ['failed', 'crashed', 'run_inconsistent'])
def test_real_run_verdict_forms_are_accepted(monkeypatch, verdict):
    original = lane.render
    seen = set()
    def supplied(value):
        value = deepcopy(value)
        value['scope']['checks_run'][0]['verdict'] = verdict
        seen.add(value['evidence_status'])
        return original(value)
    monkeypatch.setattr(lane, 'render', supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('run')
    assert seen == {'observed_by_g6', 'asserted'}
