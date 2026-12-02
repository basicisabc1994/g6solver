# SPDX-License-Identifier: Apache-2.0
"""Mutation controls for CFR1 and CFR2; only copies of the renderer change."""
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


@pytest.mark.parametrize("fault", ["moved", "kept"])
@pytest.mark.parametrize("same_verdict", [False, True])
@pytest.mark.parametrize("destination", ["head", "continuation", "note"])
def test_cfr2_quoted_family_text_cannot_change_record_ownership(monkeypatch, fault, same_verdict, destination):
    from copy import deepcopy

    original = copied_renderer().completion_report

    def changed(loop, review):
        loop = deepcopy(loop)
        if same_verdict:
            loop["reviews"][1]["verdict"] = "defect"
        text = original(loop, review)
        if loop["evidence_status"] == "asserted":
            if fault == "moved":
                text = text.replace("Reported reviewer verdict: `defect`.", "", 1)
            quote = "`reviewer from another model family`. Reported other verdict: `defect`."
            lines = text.splitlines()
            for index, line in enumerate(lines):
                if line.startswith("- Reported review `149`:"):
                    if destination == "head":
                        lines[index] += " Reported quote: " + quote
                    else:
                        prefix = ("  - Reported quote: " if destination == "continuation" else
                                  "- **Note:** `other-case` (`other.py`): Reported quote: ")
                        lines.insert(index + 1, prefix + quote)
                    break
            text = "\n".join(lines)
        return text

    monkeypatch.setattr(lane, "completion_report", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop", review_count=2)
    else:
        with pytest.raises(AssertionError, match="observed details missing"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop", review_count=2)


@pytest.mark.parametrize("fault", ["dropped", "repeated-elsewhere"])
@pytest.mark.parametrize("placement", ["checked-card", "not-checked-card", "after-limits"])
def test_cfr2_whole_loop_rendering_is_inventoried(monkeypatch, fault, placement):
    original = copied_renderer().completion_report

    def changed(loop, review):
        text = original(loop, review)
        if loop["evidence_status"] == "observed_by_g6":
            label = {"checked-card": "**Checked:**", "not-checked-card": "**Not checked:**",
                     "after-limits": "Source digest:"}[placement]
            line = f"- {label} source digest: `future-digest-alpha`."
            if placement == "after-limits":
                return text.replace("## What this loop does not show", "## What this loop does not show\n" + line)
            return text.replace("## What the reviews found", "## What the reviews found\n" + line)
        if fault == "repeated-elsewhere":
            text = text.replace("- Reported reason:", "- Reported source digest: `future-digest-alpha`.\n"
                                "- Reported reason:")
        return text

    monkeypatch.setattr(lane, "completion_report", changed)
    # Unknown card/limit text may fail closed even if its value is repeated elsewhere.
    with pytest.raises(AssertionError, match="observed details missing"):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("placement", ["before-isolation", "after-isolation", "after-seconds"])
def test_cfr2_whole_tested_line_is_inventoried(monkeypatch, placement):
    original = lane.render

    def changed(assessment):
        text = original(assessment)
        if assessment["evidence_status"] == "observed_by_g6":
            anchor = {"before-isolation": "; isolation", "after-isolation": "; 0.0 seconds",
                      "after-seconds": "0.0 seconds."}[placement]
            text = text.replace(anchor, anchor + " Source digest: `future-digest-alpha`.")
        return text

    monkeypatch.setattr(lane, "render", changed)
    with pytest.raises(AssertionError, match="observed details missing"):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("run")


@pytest.mark.parametrize("fault", ["dropped", "kept"])
@pytest.mark.parametrize("detail", ["assessment.source_digest", "reproduction.command", "[REDACTED]"])
def test_cfr2_navigation_and_redaction_values_are_details_elsewhere(monkeypatch, fault, detail):
    original = copied_renderer().completion_report

    def changed(loop, review):
        text = original(loop, review)
        if loop["evidence_status"] == "observed_by_g6":
            text = text.replace("## What the reviews found", "## What the reviews found\n"
                                f"- Source digest: `{detail}`.")
        elif fault == "kept":
            text = text.replace("- Reported reason:", f"- Reported source digest: `{detail}`.\n- Reported reason:")
        return text

    monkeypatch.setattr(lane, "completion_report", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")
    else:
        with pytest.raises(AssertionError, match="observed details missing"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("fault", ["kept"])
@pytest.mark.parametrize("token", ["<value>", "<number>", "<origin>", "<check>"])
def test_cfr2_real_fenced_parser_tokens_are_details(monkeypatch, fault, token):
    from copy import deepcopy

    original = lane.completion_report

    def supplied(loop, review):
        loop = deepcopy(loop)
        loop["reason"] += token
        return original(loop, review)

    monkeypatch.setattr(lane, "completion_report", supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")
