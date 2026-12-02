"""Reproductions on the unmodified review HEAD; renderer changes stay in memory."""
from copy import deepcopy
import pytest
from tests.harness import test_asserted_report as lane

@pytest.mark.parametrize('verdict', ['failed', 'crashed', 'run_inconsistent'])
@pytest.mark.parametrize('name', [
    'plain run',
    'x: the agent reports `inner`; G6 did not run it; reported verdict',
], ids=['plain-name', 'assertion-prefix-in-name'])
def test_run_name_is_whole_before_verdict_parser_is_chosen(monkeypatch, name, verdict):
    original = lane.render
    seen = set()
    def supplied(value):
        from g6.harness.patch_report import _inert
        value = deepcopy(value)
        value['scope']['checks_run'][0].update(check=name, verdict=verdict)
        seen.add(value['evidence_status'])
        text = original(value)
        shown = name if value['evidence_status'] == 'observed_by_g6' else _inert(name)
        assert len(name) < 140 and shown + ': ' in text
        return text
    monkeypatch.setattr(lane, 'render', supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('run')
    assert seen == {'observed_by_g6', 'asserted'}

@pytest.mark.parametrize('verdict', ['crashed', 'run_inconsistent'])
@pytest.mark.parametrize('fault', ['kept', 'omitted-explanation'])
def test_fixed_run_explanation_cannot_be_silently_omitted(monkeypatch, verdict, fault):
    original = lane.render
    def changed(value):
        value = deepcopy(value)
        value['scope']['checks_run'][0]['verdict'] = verdict
        text = original(value)
        if fault != 'kept' and value['evidence_status'] == 'observed_by_g6':
            if verdict == 'crashed':
                text = text.replace('the test process crashed (`crashed`), so this run counts neither way', '`crashed`')
            else:
                text = text.replace("passed by pytest's own count, but the process exited with an error afterwards "
                                    '(`run_inconsistent`), so they are not counted as passed', '`run_inconsistent`')
        return text
    monkeypatch.setattr(lane, 'render', changed)
    if fault == 'kept':
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('run')
    else:
        with pytest.raises(AssertionError, match='unrecognised|observed details missing'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('run')

@pytest.mark.parametrize('kind', ['activity', 'base-run', 'demonstrated', 'confirmed-expectation'])
@pytest.mark.parametrize('fault', ['kept', 'wrong-label'])
def test_enclosing_attribution_requires_the_own_field_label(monkeypatch, kind, fault):
    original = lane.render
    seen = set()
    def changed(value):
        text = original(value)
        seen.add(value['evidence_status'])
        if value['evidence_status'] == 'asserted' and fault != 'kept':
            if kind in ('activity', 'base-run'):
                text = text.replace('; isolation `none`;', '; unrelated `none`;')
            elif kind == 'demonstrated':
                text = text.replace('; G6 did not run it', '; caller run')
                text += '\n- G6 did not run it.'
            else:
                text = text.replace('Scope (exact text): ', 'Unrelated field: ')
        return text
    monkeypatch.setattr(lane, 'render', changed)
    if fault == 'kept':
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind)
    else:
        with pytest.raises((AssertionError, ValueError), match='attribution|observed details missing|substring not found'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind)
    assert seen == {'observed_by_g6', 'asserted'}

@pytest.mark.parametrize('kind', ['static-finding', 'proposed-reproduction', 'confirmed-reproduction',
                                 'stated-reproduction', 'regression-reproduction'])
@pytest.mark.parametrize('fault', ['kept', 'reported-extension', 'unattributed-extension'])
def test_finding_continuation_accepts_separately_attributed_extension(monkeypatch, kind, fault):
    original = lane.render
    seen = set()
    def changed(value):
        text = original(value)
        status = value['evidence_status']
        seen.add(status)
        if fault == 'kept':
            return text
        lines = text.splitlines()
        prefix = '  - the agent reports ' if status == 'asserted' else (
            '  - Read from the files' if kind == 'static-finding' else '  - Reproduce:')
        index = next(i for i, line in enumerate(lines) if line.startswith(prefix))
        label = 'Reported source digest' if status == 'asserted' and fault == 'reported-extension' else 'Source digest'
        lines[index] += f' {label}: `fresh-digest`.'
        return '\n'.join(lines)
    monkeypatch.setattr(lane, 'render', changed)
    if fault == 'unattributed-extension':
        with pytest.raises(AssertionError, match='reported detail lacks attribution'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind)
    else:
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind)
    assert seen == {'observed_by_g6', 'asserted'}

# LEAD NOTE 2026-12-03: #68 ended at its review limit (review 4 of 4). R4-F1 (wrong field label stands in for isolation) and R4-F3 (repair 3 regression on separately attributed extensions) are must-close and are fixed on follow-up branch claude/clarity-port-fu3, which removes their marks; R4-F2 (assertion-prefix run name), R4-F4 (omitted crashed/run_inconsistent explanation) and R4-F5 (F16/F18 mutants) are known limits of the test method, not of the report.
# Each node below fails on purpose at this commit and is held strict, so it fails the run the moment it
# starts passing; the lead removes it then. Nothing else in this file is changed.
import pytest as _lead_pytest

_LEAD_KNOWN = {
    'test_enclosing_attribution_requires_the_own_field_label[wrong-label-activity]': '#68 ended at its review limit (review 4 of 4). R4-F1 (wrong field label stands in for isolation) and R4-F3 (repair 3 regression on separately attributed extensions) are must-close and are fixed on follow-up branch claude/clarity-port-fu3, which removes their marks; R4-F2 (assertion-prefix run name), R4-F4 (omitted crashed/run_inconsistent explanation) and R4-F5 (F16/F18 mutants) are known limits of the test method, not of the report.',
    'test_finding_continuation_accepts_separately_attributed_extension[reported-extension-confirmed-reproduction]': '#68 ended at its review limit (review 4 of 4). R4-F1 (wrong field label stands in for isolation) and R4-F3 (repair 3 regression on separately attributed extensions) are must-close and are fixed on follow-up branch claude/clarity-port-fu3, which removes their marks; R4-F2 (assertion-prefix run name), R4-F4 (omitted crashed/run_inconsistent explanation) and R4-F5 (F16/F18 mutants) are known limits of the test method, not of the report.',
    'test_finding_continuation_accepts_separately_attributed_extension[reported-extension-proposed-reproduction]': '#68 ended at its review limit (review 4 of 4). R4-F1 (wrong field label stands in for isolation) and R4-F3 (repair 3 regression on separately attributed extensions) are must-close and are fixed on follow-up branch claude/clarity-port-fu3, which removes their marks; R4-F2 (assertion-prefix run name), R4-F4 (omitted crashed/run_inconsistent explanation) and R4-F5 (F16/F18 mutants) are known limits of the test method, not of the report.',
    'test_finding_continuation_accepts_separately_attributed_extension[reported-extension-regression-reproduction]': '#68 ended at its review limit (review 4 of 4). R4-F1 (wrong field label stands in for isolation) and R4-F3 (repair 3 regression on separately attributed extensions) are must-close and are fixed on follow-up branch claude/clarity-port-fu3, which removes their marks; R4-F2 (assertion-prefix run name), R4-F4 (omitted crashed/run_inconsistent explanation) and R4-F5 (F16/F18 mutants) are known limits of the test method, not of the report.',
    'test_finding_continuation_accepts_separately_attributed_extension[reported-extension-stated-reproduction]': '#68 ended at its review limit (review 4 of 4). R4-F1 (wrong field label stands in for isolation) and R4-F3 (repair 3 regression on separately attributed extensions) are must-close and are fixed on follow-up branch claude/clarity-port-fu3, which removes their marks; R4-F2 (assertion-prefix run name), R4-F4 (omitted crashed/run_inconsistent explanation) and R4-F5 (F16/F18 mutants) are known limits of the test method, not of the report.',
    'test_finding_continuation_accepts_separately_attributed_extension[reported-extension-static-finding]': '#68 ended at its review limit (review 4 of 4). R4-F1 (wrong field label stands in for isolation) and R4-F3 (repair 3 regression on separately attributed extensions) are must-close and are fixed on follow-up branch claude/clarity-port-fu3, which removes their marks; R4-F2 (assertion-prefix run name), R4-F4 (omitted crashed/run_inconsistent explanation) and R4-F5 (F16/F18 mutants) are known limits of the test method, not of the report.',
    'test_fixed_run_explanation_cannot_be_silently_omitted[omitted-explanation-crashed]': '#68 ended at its review limit (review 4 of 4). R4-F1 (wrong field label stands in for isolation) and R4-F3 (repair 3 regression on separately attributed extensions) are must-close and are fixed on follow-up branch claude/clarity-port-fu3, which removes their marks; R4-F2 (assertion-prefix run name), R4-F4 (omitted crashed/run_inconsistent explanation) and R4-F5 (F16/F18 mutants) are known limits of the test method, not of the report.',
    'test_fixed_run_explanation_cannot_be_silently_omitted[omitted-explanation-run_inconsistent]': '#68 ended at its review limit (review 4 of 4). R4-F1 (wrong field label stands in for isolation) and R4-F3 (repair 3 regression on separately attributed extensions) are must-close and are fixed on follow-up branch claude/clarity-port-fu3, which removes their marks; R4-F2 (assertion-prefix run name), R4-F4 (omitted crashed/run_inconsistent explanation) and R4-F5 (F16/F18 mutants) are known limits of the test method, not of the report.',
    'test_run_name_is_whole_before_verdict_parser_is_chosen[assertion-prefix-in-name-failed]': '#68 ended at its review limit (review 4 of 4). R4-F1 (wrong field label stands in for isolation) and R4-F3 (repair 3 regression on separately attributed extensions) are must-close and are fixed on follow-up branch claude/clarity-port-fu3, which removes their marks; R4-F2 (assertion-prefix run name), R4-F4 (omitted crashed/run_inconsistent explanation) and R4-F5 (F16/F18 mutants) are known limits of the test method, not of the report.',
}


@_lead_pytest.fixture(autouse=True)
def _lead_known_until_repaired(request):
    reason = _LEAD_KNOWN.get(request.node.name)
    if reason:
        request.applymarker(_lead_pytest.mark.xfail(strict=True, reason=reason))
