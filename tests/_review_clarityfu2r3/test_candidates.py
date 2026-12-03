"""Review 3 reproductions; mutate renderer output only in memory."""
from copy import deepcopy

import pytest

from tests.harness import test_asserted_report as lane


@pytest.mark.parametrize('form', ['crashed', 'run_inconsistent'])
@pytest.mark.parametrize('fault', ['kept', 'wrong-fixed-verdict'])
def test_run_explanations_require_their_exact_verdict(monkeypatch, form, fault):
    original = lane.render
    seen = set()

    def changed(value):
        value = deepcopy(value)
        value['scope']['checks_run'][0]['verdict'] = form if fault == 'kept' else 'failed'
        seen.add(value['evidence_status'])
        text = original(value)
        if fault != 'kept' and value['evidence_status'] == 'observed_by_g6':
            explanation = ('the test process crashed (`failed`), so this run counts neither way'
                           if form == 'crashed' else
                           "passed by pytest's own count, but the process exited with an error afterwards "
                           '(`failed`), so they are not counted as passed')
            text = text.replace(': `failed`; isolation', f': {explanation}; isolation')
        return text

    monkeypatch.setattr(lane, 'render', changed)
    if fault == 'kept':
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('run')
    else:
        with pytest.raises(AssertionError, match='unrecognised|observed details missing'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('run')
    assert seen == {'observed_by_g6', 'asserted'}


@pytest.mark.parametrize('fault', ['no-extension', 'reported-extension', 'unattributed-extension'])
def test_correct_inline_run_extension_is_accepted(monkeypatch, fault):
    original = lane.render
    seen = set()

    def changed(value):
        text = original(value)
        status = value['evidence_status']
        seen.add(status)
        if fault == 'no-extension':
            return text
        lines = text.splitlines()
        index = next(i for i, line in enumerate(lines) if line.startswith('- **Tested:**') and 'parity_' in line)
        label = 'Reported source digest' if status == 'asserted' and fault == 'reported-extension' else 'Source digest'
        lines[index] += f' {label}: `fresh-digest`.'
        return '\n'.join(lines)

    monkeypatch.setattr(lane, 'render', changed)
    if fault == 'unattributed-extension':
        with pytest.raises(AssertionError, match='reported detail lacks attribution'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('run')
    else:
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('run')
    assert seen == {'observed_by_g6', 'asserted'}


@pytest.mark.parametrize('verdict', ['failed', 'crashed', 'run_inconsistent'])
@pytest.mark.parametrize('name', [
    'plain run',
    'x: the agent reports `inner`; G6 did not run it; reported verdict: `failed`; isolation `none`; 0.0 seconds. tail',
], ids=['plain-name', 'suffix-in-name'])
def test_real_run_name_may_contain_a_complete_asserted_suffix(monkeypatch, name, verdict):
    from g6.harness.patch_report import code, _inert

    original = lane.render
    seen = set()

    def supplied(value):
        value = deepcopy(value)
        value['scope']['checks_run'][0].update(check=name, verdict=verdict)
        seen.add(value['evidence_status'])
        text = original(value)
        assert (name if value['evidence_status'] == 'observed_by_g6' else _inert(name)) + ':' in text
        assert len(name) < 140 and (name == 'plain run' or name in code(name))
        return text

    monkeypatch.setattr(lane, 'render', supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('run')
    assert seen == {'observed_by_g6', 'asserted'}


@pytest.mark.parametrize('kind', ['static-finding', 'proposed-reproduction', 'confirmed-reproduction',
                                 'stated-reproduction', 'regression-reproduction'])
@pytest.mark.parametrize('fault', ['kept', 'unrelated-neighbor', 'no-neighbor'])
def test_finding_head_requires_its_own_recognised_enclosing_record(monkeypatch, kind, fault):
    original = lane.render
    seen = set()

    def changed(value):
        text = original(value)
        seen.add(value['evidence_status'])
        if value['evidence_status'] == 'asserted' and fault != 'kept':
            lines = text.splitlines()
            section = lines.index('## Reproduced findings')
            index = next(i for i in range(section + 1, len(lines)) if lines[i].startswith('- **'))
            head, explanation = lines[index:index + 2]
            assert explanation.startswith('  - the agent reports ')
            replacement = [explanation, head]
            if fault == 'unrelated-neighbor':
                replacement.append('  - the agent reports `unrelated-detail`.')
            lines[index:index + 2] = replacement
            text = '\n'.join(lines)
        return text

    monkeypatch.setattr(lane, 'render', changed)
    if fault == 'kept':
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind)
    else:
        with pytest.raises(AssertionError, match='reported detail lacks attribution'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(kind)
    assert seen == {'observed_by_g6', 'asserted'}
