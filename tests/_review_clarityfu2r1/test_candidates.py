"""Independent positive and negative controls for the parity method."""
from copy import deepcopy
import pytest
from tests.harness import test_asserted_report as lane


@pytest.mark.parametrize('name', ['plain run', 'run 123', 'reported verdict: x',
    'reported verdict x', 'source digest: x', 'note digest is x',
    'x: `inner`', 'x: the agent reports', 'x: the agent reports 3 passed',
    'a/b: c. (d)? 5%', 'run `quoted`', 'run: `nested` rest',
    'reported verdict: x: `inner`'])
def test_real_run_name_is_accepted(monkeypatch, name):
    from g6.harness.patch_report import _INERT, _inert, code
    inert = bool(_INERT.fullmatch(name)) and name == name.strip()
    assert _inert(name) == (name if inert else code(name, 140))
    original = lane.render
    def supplied(value):
        value = deepcopy(value)
        value['scope']['checks_run'][0]['check'] = name
        return original(value)
    monkeypatch.setattr(lane, 'render', supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('run')


@pytest.mark.parametrize('fault', ['kept', 'missing'])
@pytest.mark.parametrize('detail', ['digest.alpha', 'reported-digest'])
def test_unfenced_value_cannot_supply_attribution(monkeypatch, fault, detail):
    original = lane.completion_report
    def changed(value, review):
        text = original(value, review)
        if value['evidence_status'] == 'observed_by_g6':
            return text.replace('## What the reviews found',
                                f'## What the reviews found\n- Source digest: `{detail}`.')
        label = 'Reported source digest' if fault == 'kept' else 'Source digest'
        return text.replace('- Reported reason:',
            f'- {label}: `{detail}`.\n- Reported reason:')
    monkeypatch.setattr(lane, 'completion_report', changed)
    if fault == 'kept':
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')
    else:
        with pytest.raises(AssertionError, match='reported detail lacks attribution'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')


@pytest.mark.parametrize('line', [
    'future-digest-alpha',
    '- Future digest equals future-digest-alpha.',
    '- `future-digest-alpha`',
    '- **Ending:** `contested`: details. fresh-digest-alpha',
    '| Source digest | `future-digest-alpha` |',
    '1. Source digest: `future-digest-alpha`.',
    '> Source digest: `future-digest-alpha`.',
    '- **Note:** `new-case` (`new.py`): `reason`. UNOWNED',
])
@pytest.mark.parametrize('fault', ['absent', 'repeated-elsewhere'])
def test_unknown_forms_fail_with_original_line(monkeypatch, line, fault):
    original = lane.completion_report
    def changed(value, review):
        text = original(value, review)
        if value['evidence_status'] == 'observed_by_g6':
            return text.replace('## What the reviews found', '## What the reviews found\n' + line)
        if line.startswith('- **Note:**'):
            text = text.replace('- Reported reason:',
                '- **Note:** `new-case` (`new.py`): `reason`.\n- Reported reason:')
        if fault == 'repeated-elsewhere':
            return text.replace('- Reported reason:',
                '- Reported unrelated value: `future-digest-alpha`.\n- Reported reason:')
        return text
    monkeypatch.setattr(lane, 'completion_report', changed)
    with pytest.raises(AssertionError) as error:
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')
    assert line in str(error.value)


@pytest.mark.parametrize('prefix_value', ['fresh', 'reported', 'reports', 'G6 did not run it'])
@pytest.mark.parametrize('fault', ['kept', 'unattributed'])
def test_plain_prefix_value_cannot_attribute_digest(monkeypatch, prefix_value, fault):
    original = lane.completion_report
    def changed(value, review):
        text = original(value, review)
        if value['evidence_status'] == 'observed_by_g6':
            return text.replace('## What the reviews found',
                '## What the reviews found\n- Source digest: `fresh-digest`.')
        label = 'Reported source digest' if fault == 'kept' else 'Source digest'
        return text.replace('- Reported reason:',
            f'- Unrelated value: {prefix_value}; {label}: `fresh-digest`.\n- Reported reason:')
    monkeypatch.setattr(lane, 'completion_report', changed)
    if fault == 'kept':
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')
    else:
        with pytest.raises(AssertionError, match='reported detail lacks attribution'):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')
