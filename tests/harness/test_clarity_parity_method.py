# SPDX-License-Identifier: Apache-2.0
"""Mutation controls for CFR1-1 and CFR1-2; only copies of the renderer change."""
from pathlib import Path
from types import ModuleType
import uuid

import pytest

from tests.harness import test_asserted_report as lane


def copied_renderer(*replacements):
    root = Path(__file__).resolve().parents[2]
    source = (root / "src/g6/harness/patch_report.py").read_text(encoding="utf-8")
    for old, new in replacements:
        assert source.count(old) == 1
        source = source.replace(old, new)
    path = root / ".review/mut" / ("cfr1-" + uuid.uuid4().hex + ".py")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    module = ModuleType("cfr1_renderer_mutant")
    exec(compile(source, str(path), "exec"), vars(module))
    return module


@pytest.mark.parametrize("form", ["labelled", "standalone", "inline", "unlabelled"])
@pytest.mark.parametrize("fault", ["dropped", "unfenced", "unattributed", "kept"])
def test_cfr1_new_plain_details_require_presence_fencing_and_attribution(monkeypatch, form, fault):
    detail = "future-digest-alpha"
    if form == "inline":
        old = 'f"- **Ending:** {code(loop[\'ending\'])}: {ENDINGS[loop[\'ending\']]}."'
        new = old[:-1] + f' Source digest: {detail}."'
    else:
        shown = {"labelled": f"- Source digest: {detail}.",
                 "standalone": f"- Observed source digest: {detail}.",
                 "unlabelled": f"- Source digest is {detail}."}[form]
        old = 'lines = ["## What the reviews found"]'
        new = f'lines = ["## What the reviews found", "{shown}"]'
    replacements = [(old, new)]
    if fault != "dropped":
        label = "Source digest" if fault == "unattributed" else "Reported source digest"
        value = detail if fault == "unfenced" else f"`{detail}`"
        old = ('                *_note_lines(notes),\n'
               '                f"- Reported reason: {code(loop.get(\'reason\'))}.",')
        replacements.append((old, f'                "- {label}: {value}.",\n' + old))
    mutant = copied_renderer(*replacements)
    monkeypatch.setattr(lane, "completion_report", mutant.completion_report)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")
    else:
        message = {"dropped": "observed details missing", "unfenced": "reported details must be fenced",
                   "unattributed": "reported detail lacks attribution"}[fault]
        with pytest.raises(AssertionError, match=message):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("line", ["- Future digest equals future-digest-alpha.",
                                  "- Source digest: <value>.", "- Source digest: <number>."])
def test_cfr1_unknown_plain_detail_fails_with_its_line(monkeypatch, line):
    mutant = copied_renderer(('lines = ["## What the reviews found"]',
                              f'lines = ["## What the reviews found", "{line}"]'))
    monkeypatch.setattr(lane, "completion_report", mutant.completion_report)
    with pytest.raises(AssertionError, match="unrecognised.*" + line):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("destination", ["note", "other-review", "loop"])
def test_cfr1_verdict_cannot_move_to_a_different_clause(monkeypatch, destination):
    old = 'f"{code(one.get(\'file\'))}. {prefix}reviewer verdict: {code(one.get(\'verdict\'))}."'
    new = ('f"{code(one.get(\'file\'))}." + '
           '(f" reviewer verdict: {code(one.get(\'verdict\'))}." if observed else "")')
    if destination == "note":
        extra = ('                *_note_lines(notes),',
                 '                *[line + " Reported verdict: `defect`." for line in _note_lines(notes)],')
    else:
        old_extra = ('                *_note_lines(notes),\n'
                     '                f"- Reported reason: {code(loop.get(\'reason\'))}.",')
        line = ('- Reported review `149`: `other-rule`; `other.py`. Reported verdict: `defect`.'
                if destination == "other-review" else '- Reported unrelated verdict: `defect`.')
        extra = (old_extra, f'                "{line}",\n' + old_extra)
    mutant = copied_renderer((old, new), extra)
    monkeypatch.setattr(lane, "completion_report", mutant.completion_report)
    with pytest.raises(AssertionError, match="observed details missing"):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("fault", ["moved", "kept"])
def test_cfr1_each_note_has_its_own_clause(monkeypatch, fault):
    old = 'f"- **Note:** {code(note.get(\'case\') or file, 200)} ({code(file)}): {code(note.get(\'reason\', \'\'), 300)}."'
    new = old[:-1] + ' Observed note digest: note-digest-alpha."'
    mutant = copied_renderer((old, new))
    original = mutant.completion_report

    def changed(loop, review):
        text = original(loop, review)
        if loop["evidence_status"] == "asserted":
            target = "Observed note digest: note-digest-alpha."
            text = text.replace(target, "Reported note digest: `note-digest-alpha`." if fault == "kept" else "")
            if fault == "moved":
                text = text.replace("- Reported reason:",
                                    "- **Note:** `other-case` (`other.py`): Reported note digest: `note-digest-alpha`.\n"
                                    "- Reported reason:")
        return text

    monkeypatch.setattr(lane, "completion_report", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")
    else:
        with pytest.raises(AssertionError, match="observed details missing"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("fault", ["moved", "kept"])
def test_cfr1_multiple_reviews_keep_their_own_verdicts(monkeypatch, fault):
    replacements = []
    if fault == "moved":
        old = 'f"{code(one.get(\'file\'))}. {prefix}reviewer verdict: {code(one.get(\'verdict\'))}."'
        new = ('f"{code(one.get(\'file\'))}." + '
               '(f" {prefix}reviewer verdict: {code(one.get(\'verdict\'))}." '
               'if observed or one["n"] == 149 else "") + '
               '(" Reported other verdict: `defect`." if not observed and one["n"] == 149 else "")')
        replacements.append((old, new))
    mutant = copied_renderer(*replacements)
    monkeypatch.setattr(lane, "completion_report", mutant.completion_report)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop", review_count=2)
    else:
        with pytest.raises(AssertionError, match="observed details missing"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop", review_count=2)
