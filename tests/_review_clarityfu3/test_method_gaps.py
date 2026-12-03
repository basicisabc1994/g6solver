"""Review 3 probes; only in-memory output wrappers or .review/mut copies change."""
from copy import deepcopy
import pytest
from tests.harness import test_asserted_report as lane


@pytest.mark.parametrize('value', ['fresh-digest-alpha', 'contested'])
def test_unknown_span_cannot_borrow_existing_value(monkeypatch, value):
    original = lane.completion_report

    def changed(loop, review):
        text = original(loop, review)
        if loop['evidence_status'] == 'observed_by_g6':
            text = text.replace('## What the reviews found',
                                f'## What the reviews found\n- Source digest: `{value}`.')
        return text

    monkeypatch.setattr(lane, 'completion_report', changed)
    with pytest.raises(AssertionError, match='observed details missing'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')


@pytest.mark.parametrize('value', ['fresh-digest-alpha', 'defect'])
def test_note_detail_cannot_borrow_its_own_case_text(monkeypatch, value):
    original = lane.completion_report

    def changed(loop, review):
        loop = deepcopy(loop)
        one = loop['reviews'][0]
        notes = one['notes'][one['file']]
        notes[0]['case'] = 'defect'
        text = original(loop, review)
        if loop['evidence_status'] == 'observed_by_g6':
            text = '\n'.join(line + f' Source digest: `{value}`.' if line.startswith('- **Note:**') else line
                             for line in text.splitlines())
        return text

    monkeypatch.setattr(lane, 'completion_report', changed)
    with pytest.raises(AssertionError, match='observed details missing'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')


@pytest.mark.parametrize('frame', [
    '- Future digest equals fresh-digest-alpha.',
    '- **Found:** no reviewer\'s case failed at the parent and on the patch.',
    'A model wrote these probes, so none of them passes a requirement.',
], ids=['unknown-control', 'found-frame', 'closing-frame'])
def test_framing_cannot_be_new_unowned_detail(monkeypatch, frame):
    original = lane.completion_report

    def changed(loop, review):
        text = original(loop, review)
        if loop['evidence_status'] == 'observed_by_g6':
            # A new top-level line next to the card is not the original Found/closing line.
            text = text.replace('## What the reviews found', '## What the reviews found\n' + frame)
        return text

    monkeypatch.setattr(lane, 'completion_report', changed)
    with pytest.raises(AssertionError, match='observed details missing'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')


@pytest.mark.parametrize('same_verdict', [False, True])
@pytest.mark.parametrize('fault', ['kept', 'moved'])
def test_indented_record_head_is_owned_by_its_parent(monkeypatch, same_verdict, fault):
    original = lane.completion_report

    def changed(loop, review):
        loop = deepcopy(loop)
        if same_verdict:
            loop['reviews'][1]['verdict'] = 'defect'
        text = original(loop, review)
        if loop['evidence_status'] == 'asserted':
            if fault == 'moved':
                # Reindent the complete second record beneath review 113.
                text = '\n'.join('  ' + line if line.startswith('- Reported review `149`:') else line
                                 for line in text.splitlines())
        return text

    monkeypatch.setattr(lane, 'completion_report', changed)
    if fault == 'kept':
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop', review_count=2)
    else:
        with pytest.raises(AssertionError, match='observed details missing'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop', review_count=2)


@pytest.mark.parametrize('payload', ['plain reason', 'reason: colon', 'reason `nested`'])
def test_real_reason_values_are_accepted(monkeypatch, payload):
    original = lane.completion_report

    def supplied(loop, review):
        loop = deepcopy(loop)
        loop['reason'] = payload
        return original(loop, review)

    monkeypatch.setattr(lane, 'completion_report', supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')


@pytest.mark.parametrize('destination', ['unrelated-control', 'reviewer-prefix'])
@pytest.mark.parametrize('same_verdict', [False, True])
def test_unrelated_reviewer_line_cannot_supply_record_verdict(monkeypatch, destination, same_verdict):
    original = lane.completion_report

    def changed(loop, review):
        loop = deepcopy(loop)
        if same_verdict:
            loop['reviews'][1]['verdict'] = 'defect'
        text = original(loop, review)
        if loop['evidence_status'] == 'asserted':
            text = text.replace('Reported reviewer verdict: `defect`.', '', 1)
            label = 'Reported unrelated note' if destination == 'unrelated-control' else 'Reported reviewer note'
            text = text.replace('## What this loop does not show',
                                f'- {label}: `defect`.\n\n## What this loop does not show')
        return text

    monkeypatch.setattr(lane, 'completion_report', changed)
    with pytest.raises(AssertionError, match='observed details missing'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop', review_count=2)


@pytest.mark.parametrize('masked', [0, 19])
def test_real_two_masked_reviews_are_accepted(monkeypatch, masked):
    from pathlib import Path
    from types import ModuleType
    root = Path(__file__).resolve().parents[2]
    source = (root / 'tests/harness/test_asserted_report.py').read_text(encoding='utf-8')
    anchor = 'n=149, verdict="none", told="", masked=0'
    assert source.count(anchor) == 1
    source = source.replace(anchor, f'n=149, verdict="none", told="", masked={masked}')
    path = root / '.review/mut' / f'two-masked-{masked}.py'
    path.write_text(source, encoding='utf-8')
    fixture = ModuleType('two_masked_fixture')
    exec(compile(source, str(path), 'exec'), vars(fixture))
    fixture.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop', review_count=2)

@pytest.mark.parametrize('fault', ['kept', 'missing-second'])
def test_each_identical_scout_record_requires_a_clause(monkeypatch, fault):
    original = lane.completion_report
    def changed(loop, review):
        loop = deepcopy(loop)
        loop['sets'][0]['late'] = False
        loop['sets'].append(deepcopy(loop['sets'][0]))
        text = original(loop, review)
        if fault == 'missing-second' and loop['evidence_status'] == 'asserted':
            seen = 0
            lines = []
            for line in text.splitlines():
                if line.startswith('- Reported set '):
                    seen += 1
                    if seen == 2:
                        continue
                lines.append(line)
            assert seen == 2
            text = '\n'.join(lines)
        return text
    monkeypatch.setattr(lane, 'completion_report', changed)
    if fault == 'kept':
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('scout-ran')
    else:
        with pytest.raises(AssertionError, match='observed details missing'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('scout-ran')

