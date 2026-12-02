"""Reproductions for review 2; renderer mutations are confined to .review/mut."""
from pathlib import Path
from types import ModuleType
import uuid
import pytest
from tests.harness import test_asserted_report as lane

ROOT = Path(__file__).resolve().parents[2]
HEAD = 'f"{code(one.get(\'file\'))}. {prefix}reviewer verdict: {code(one.get(\'verdict\'))}."'
NO_VERDICT = ('f"{code(one.get(\'file\'))}." + '
              '(f" reviewer verdict: {code(one.get(\'verdict\'))}." if observed else "")')
INSERT = ('                *_note_lines(notes),\n'
          '                f"- Reported reason: {code(loop.get(\'reason\'))}.",')

def copied_renderer(*replacements):
    source = (ROOT / 'src/g6/harness/patch_report.py').read_text(encoding='utf-8')
    for old, new in replacements:
        assert source.count(old) == 1
        source = source.replace(old, new)
    path = ROOT / '.review/mut' / ('fu2-' + uuid.uuid4().hex + '.py')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding='utf-8')
    module = ModuleType('fu2_renderer_mutant')
    exec(compile(source, str(path), 'exec'), vars(module))
    return module

@pytest.mark.parametrize('quote', [False, True], ids=['control', 'quoted-family'])
def test_verdict_in_other_review_is_rejected_even_if_it_quotes_family(monkeypatch, quote):
    label = 'reviewer from another model family' if quote else 'other-rule'
    added = f'                "- Reported review `149`: `{label}`; `other.py`. Reported verdict: `defect`.",\n'
    mutant = copied_renderer((HEAD, NO_VERDICT), (INSERT, added + INSERT))
    monkeypatch.setattr(lane, 'completion_report', mutant.completion_report)
    with pytest.raises(AssertionError, match='observed details missing'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')

@pytest.mark.parametrize('form', ['control', 'checked-card', 'not-checked-card', 'after-limits'])
def test_new_observed_detail_is_not_discarded_before_inventory(monkeypatch, form):
    if form == 'control':
        old = 'lines = ["## What the reviews found"]'
        new = 'lines = ["## What the reviews found", "- Source digest: future-digest-alpha."]'
    elif form in ('checked-card', 'not-checked-card'):
        label = 'Checked' if form == 'checked-card' else 'Not checked'
        old = 'lines = ["## What the reviews found"]'
        new = f'lines = ["## What the reviews found", "- **{label}:** source digest: future-digest-alpha."]'
    else:
        old = 'return [*lines, "", "## What this loop does not show", *LOOP_LIMITS]'
        new = 'return [*lines, "", "## What this loop does not show", "- Source digest: future-digest-alpha.", *LOOP_LIMITS]'
    mutant = copied_renderer((old, new))
    monkeypatch.setattr(lane, 'completion_report', mutant.completion_report)
    with pytest.raises(AssertionError, match='observed details missing'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')

@pytest.mark.parametrize('detail', ['control-digest', 'assessment.source_digest', 'reproduction.command', '[REDACTED]'])
def test_new_observed_span_is_not_silently_exempted(monkeypatch, detail):
    old = 'lines = ["## What the reviews found"]'
    new = f'lines = ["## What the reviews found", "- Source digest: `{detail}`."]'
    mutant = copied_renderer((old, new))
    monkeypatch.setattr(lane, 'completion_report', mutant.completion_report)
    with pytest.raises(AssertionError, match='observed details missing'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')
@pytest.mark.parametrize('payload', ['', '<value>'], ids=['control', 'literal-placeholder'])
def test_real_fenced_detail_with_placeholder_text_is_accepted(monkeypatch, payload):
    # No renderer mutation: both attributions render the same legitimate caller text.
    from copy import deepcopy
    original = lane.completion_report
    def supplied(loop, review):
        loop = deepcopy(loop)
        loop['reason'] += payload
        return original(loop, review)
    monkeypatch.setattr(lane, 'completion_report', supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')

@pytest.mark.parametrize('form', ['code-control', 'plain-note', 'table', 'list'])
def test_unfamiliar_note_details_are_rejected_with_original_line(monkeypatch, form):
    shown = {'code-control': ' Observed digest: `future-digest-alpha`.',
             'plain-note': ' Future digest equals future-digest-alpha.',
             'table': '\\n| source digest | future-digest-alpha |',
             'list': '\\n  * future-digest-alpha'}[form]
    old = 'f"- **Note:** {code(note.get(\'case\') or file, 200)} ({code(file)}): {code(note.get(\'reason\', \'\'), 300)}."'
    new = old[:-1] + shown + '"'
    mutant = copied_renderer((old, new))
    # _note_lines is shared. Remove only the new detail from the asserted copy.
    original = mutant.completion_report
    def changed(loop, review):
        text = original(loop, review)
        if loop['evidence_status'] == 'asserted':
            return text.replace(shown.replace('\\n', '\n'), '')
        return text
    monkeypatch.setattr(lane, 'completion_report', changed)
    with pytest.raises(AssertionError, match='observed details missing'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')
@pytest.mark.parametrize('destination', ['control', 'quoted-family', 'quoted-note', 'no-clause'])
@pytest.mark.parametrize('same_verdict', [False, True])
def test_real_second_record_cannot_supply_first_records_verdict(monkeypatch, destination, same_verdict):
    replacements = [(HEAD, ('f"{code(one.get(\'file\'))}." + '
                            '(f" {prefix}reviewer verdict: {code(one.get(\'verdict\'))}." '
                            'if observed or one["n"] == 149 else "")'))]
    if destination == 'no-clause':
        replacements = []
    if destination == 'quoted-note':
        extra = '                "- **Note:** `reviewer from another model family` (`other.py`): Reported verdict: `defect`.",\n'
        replacements.append((INSERT, extra + INSERT))
    elif destination != 'no-clause':
        phrase = 'reviewer from another model family' if destination == 'quoted-family' else 'unrelated reviewer'
        old = '    return [head, *[f"  - {code(test)}: " + ('
        new = ('    if not observed and one["n"] == 149:\n'
               f'        head += "\\n  - Reported quote: `{phrase}`. Reported other verdict: `defect`."\n' + old)
        replacements.append((old, new))
    mutant = copied_renderer(*replacements)
    original = mutant.completion_report
    def changed(loop, review):
        from copy import deepcopy
        loop = deepcopy(loop)
        if same_verdict:
            loop['reviews'][1]['verdict'] = 'defect'
        text = original(loop, review)
        if destination == 'no-clause' and loop['evidence_status'] == 'asserted':
            text = '\n'.join(line for line in text.splitlines() if not line.startswith('- Reported review `149`:'))
        return text
    monkeypatch.setattr(lane, 'completion_report', changed)
    with pytest.raises(AssertionError, match='observed details missing'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop', review_count=2)
@pytest.mark.parametrize('placement', ['before-isolation-control', 'after-isolation'])
def test_new_run_detail_is_not_lost_at_isolation_cut(monkeypatch, placement):
    old = 'f"- **Tested:** {ran}; isolation {code(backend or \'none\')}; {float(scope.get(\'seconds\') or 0):.1f} "'
    detail = "{(' Source digest: future-digest-alpha.' if _observed(assessment) else '')}"
    if placement == 'before-isolation-control':
        new = old.replace('{ran}; isolation ', '{ran}' + detail + '; isolation ')
    else:
        new = old.replace('; {float(', detail + '; {float(')
    mutant = copied_renderer((old, new))
    monkeypatch.setattr(lane, 'render', mutant.render)
    with pytest.raises(AssertionError, match='observed details missing'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('run')
