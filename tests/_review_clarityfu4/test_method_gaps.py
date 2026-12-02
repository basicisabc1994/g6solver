"""Review 4 independent reproductions. No production files are edited."""
from copy import deepcopy
import re

import pytest

from tests.harness import test_asserted_report as lane

# LEAD NOTE 2026-12-02 (ruling CFR4): review 4 was this loop's last. Its six failing nodes are gaps in the test-side
# parity method, not in src/, and go to the follow-up branch claude/clarity-port-fu2, which removes these marks.
# R4-4 is ruled a missing exception, not a renderer defect: patch_report._inert leaves a value unfenced only when it
# holds inert characters alone (letters, digits, spaces, plain punctuation), by design.
_FOLLOW_UP = {
    'test_dotted_plain_detail_keeps_its_whole_field[borrowed-digest.alpha]': 'R4-1: a dotted value loses its field',
    'test_dotted_plain_detail_keeps_its_whole_field[kept-digest.alpha]': 'R4-1: a dotted value loses its field',
    'test_value_text_cannot_supply_its_own_attribution[unattributed-reported-digest-alpha]':
        'R4-2: value text supplies attribution',
    'test_real_single_masked_value_is_accepted[1]': 'R4-3: the singular masking form is unrecognised',
    'test_real_fixed_review_is_accepted[passed]': 'R4-3: the Fixed review form is unrecognised',
    'test_real_run_name_is_fenced[plain run]': 'R4-4: inert plain values need an explicit fencing exception',
}


@pytest.fixture(autouse=True)
def _known_until_follow_up(request):
    reason = _FOLLOW_UP.get(request.node.name)
    if reason:
        request.applymarker(pytest.mark.xfail(strict=True, reason=reason))


@pytest.mark.parametrize('name', ['plain run', 'run `quoted`'])
def test_real_run_name_is_fenced(monkeypatch, name):
    original = lane.render
    texts = {}

    def supplied(value):
        value = deepcopy(value)
        value['scope']['checks_run'][0]['check'] = name
        texts[value['evidence_status']] = original(value)
        return texts[value['evidence_status']]

    monkeypatch.setattr(lane, 'render', supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('run')


@pytest.mark.parametrize('detail_value', ['digest-alpha', 'digest.alpha'])
@pytest.mark.parametrize('fault', ['kept', 'borrowed'])
def test_dotted_plain_detail_keeps_its_whole_field(monkeypatch, fault, detail_value):
    original = lane.completion_report

    def changed(value, review):
        text = original(value, review)
        if value['evidence_status'] == 'observed_by_g6':
            return text.replace('## What the reviews found',
                                f'## What the reviews found\n- Source digest: {detail_value}.')
        detail = detail_value if fault == 'kept' else 'digest'
        text = text.replace('- Reported reason:',
                            f'- Reported source digest: `{detail}`.\n- Reported reason:')
        if fault == 'borrowed':
            text = text.replace('- Reported ending:',
                                f'- Reported unrelated value: `{detail_value}`.\n- Reported ending:')
        return text

    monkeypatch.setattr(lane, 'completion_report', changed)
    if fault == 'kept':
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')
    else:
        with pytest.raises(AssertionError, match='observed details missing'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')


@pytest.mark.parametrize('fault', ['kept', 'dropped'])
def test_repeated_display_of_same_reason_field(monkeypatch, fault):
    original = lane.completion_report

    def changed(value, review):
        text = original(value, review)
        if value['evidence_status'] == 'observed_by_g6':
            text = '\n'.join(line + '\n' + line if line.startswith("  - The reviewer's reasons:") else line
                             for line in text.splitlines())
        elif fault == 'kept':
            line = next(line for line in text.splitlines() if line.startswith('- Reported review '))
            reason = re.search(r'Reported reviewer reason: (.*?)(?= Reported reviewer error:)', line)[1]
            text = text.replace(line, line + ' Reported reviewer reason: ' + reason)
        return text

    monkeypatch.setattr(lane, 'completion_report', changed)
    # Both occurrences name the same semantic field and value. This is a
    # boundary control, not evidence that a different field may borrow it.
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')


@pytest.mark.parametrize('masked', [0, 1, 127])
def test_real_single_masked_value_is_accepted(monkeypatch, masked):
    original = lane.completion_report

    def supplied(value, review):
        value = deepcopy(value)
        value['reviews'][0]['masked'] = masked
        return original(value, review)

    monkeypatch.setattr(lane, 'completion_report', supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')


@pytest.mark.parametrize('result', ['failed', 'passed'])
def test_real_fixed_review_is_accepted(monkeypatch, result):
    original = lane.completion_report

    def supplied(value, review):
        value = deepcopy(value)
        value['reviews'][0]['results'][value['reviews'][0]['file']] = result
        return original(value, review)

    monkeypatch.setattr(lane, 'completion_report', supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')


@pytest.mark.parametrize('detail', ['fresh-digest-alpha', 'reported-digest-alpha'])
@pytest.mark.parametrize('fault', ['kept', 'unattributed'])
def test_value_text_cannot_supply_its_own_attribution(monkeypatch, detail, fault):
    original = lane.completion_report

    def changed(value, review):
        text = original(value, review)
        if value['evidence_status'] == 'observed_by_g6':
            return text.replace('## What the reviews found',
                                f'## What the reviews found\n- Source digest: `{detail}`.')
        prefix = 'Reported source digest' if fault == 'kept' else 'Source digest'
        return text.replace('- Reported reason:', f'- {prefix}: `{detail}`.\n- Reported reason:')

    monkeypatch.setattr(lane, 'completion_report', changed)
    if fault == 'kept':
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')
    else:
        with pytest.raises(AssertionError, match='reported detail lacks attribution'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')
