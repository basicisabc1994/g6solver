"""Adversarial checks of CF-3; mutations are copies, never the checked-out source."""
from pathlib import Path
from types import ModuleType
import uuid

import pytest

from tests.harness import test_asserted_report as lane

ROOT = Path(__file__).resolve().parents[2]

def copied_renderer(old, new, extra=()):
    source = (ROOT / 'src/g6/harness/patch_report.py').read_text(encoding='utf-8')
    assert source.count(old) == 1
    source = source.replace(old, new)
    for old_extra, new_extra in extra:
        assert source.count(old_extra) == 1
        source = source.replace(old_extra, new_extra)
    path = ROOT / '.review/mut' / ('fu-parity-' + uuid.uuid4().hex + '.py')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding='utf-8')
    module = ModuleType('fu_parity_mutant')
    exec(compile(path.read_text(encoding='utf-8'), str(path), 'exec'), vars(module))
    return module

@pytest.mark.parametrize('placement', ['standalone-control', 'inline', 'unlabelled'])
def test_parity_rejects_new_observed_plain_detail(monkeypatch, placement):
    if placement == 'standalone-control':
        old = 'lines = ["## What the reviews found"]'
        new = 'lines = ["## What the reviews found", "- Observed source digest: future-digest-alpha"]'
    elif placement == 'inline':
        old = 'f"- **Ending:** {code(loop[\'ending\'])}: {ENDINGS[loop[\'ending\']]}.")'
        new = 'f"- **Ending:** {code(loop[\'ending\'])}: {ENDINGS[loop[\'ending\']]}. Source digest: future-digest-alpha.")'
    else:
        old = 'lines = ["## What the reviews found"]'
        new = 'lines = ["## What the reviews found", "- Source digest is future-digest-alpha."]'
    mutant = copied_renderer(old, new)
    monkeypatch.setattr(lane, 'completion_report', mutant.completion_report)
    with pytest.raises(AssertionError, match='observed details missing'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')

@pytest.mark.parametrize('destination', ['loop-control', 'unrelated-note'])
def test_parity_rejects_verdict_moved_out_of_review_record(monkeypatch, destination):
    old = 'f"{code(one.get(\'file\'))}. {prefix}reviewer verdict: {code(one.get(\'verdict\'))}."'
    new = ('f"{code(one.get(\'file\'))}." + '
           '(f" reviewer verdict: {code(one.get(\'verdict\'))}." if observed else "")')
    if destination == 'loop-control':
        extra = [('                f"- Reported reviews: {code(len(reviews))}; repairs:',
                  '                "- Reported unrelated verdict: `defect`.",\n'
                  '                f"- Reported reviews: {code(len(reviews))}; repairs:')]
    else:
        extra = [('                *_note_lines(notes),',
                  '                *[note + " Reported unrelated verdict: `defect`." for note in _note_lines(notes)],')]
    mutant = copied_renderer(old, new, extra)
    monkeypatch.setattr(lane, 'completion_report', mutant.completion_report)
    with pytest.raises(AssertionError, match='observed details missing'):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer('review-loop')
