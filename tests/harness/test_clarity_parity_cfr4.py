# SPDX-License-Identifier: Apache-2.0
"""CFR4 controls: whole values, structural attribution and real renderer forms."""
from copy import deepcopy
from pathlib import Path
from types import ModuleType
import uuid

import pytest
from _pytest.outcomes import Failed

from tests.harness import test_asserted_report as lane


@pytest.mark.parametrize("detail", ["digest-alpha", "digest.alpha", "digest.alpha.beta"])
@pytest.mark.parametrize("fault", ["kept", "borrowed"])
def test_cfr4_whole_extension_value(monkeypatch, detail, fault):
    original = lane.completion_report

    def changed(value, review):
        text = original(value, review)
        if value["evidence_status"] == "observed_by_g6":
            return text.replace("## What the reviews found", f"## What the reviews found\n- Source digest: {detail}.")
        counterpart = detail if fault == "kept" else "digest"
        return text.replace("- Reported reason:", f"- Reported source digest: `{counterpart}`.\n"
                            f"- Reported unrelated value: `{detail}`.\n- Reported reason:")

    monkeypatch.setattr(lane, "completion_report", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")
    else:
        with pytest.raises(AssertionError, match="observed details missing"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("detail", ["reported-digest", "reports", "G6 did not run it", "fresh-digest"])
@pytest.mark.parametrize("fault", ["kept", "unattributed", "quoted-label"])
def test_cfr4_attribution_is_outside_values(monkeypatch, detail, fault):
    original = lane.completion_report

    def changed(value, review):
        text = original(value, review)
        if value["evidence_status"] == "observed_by_g6":
            return text.replace("## What the reviews found", f"## What the reviews found\n- Source digest: `{detail}`.")
        label = "Reported source digest" if fault == "kept" else "Source digest"
        extra = " `Reported`." if fault == "quoted-label" else ""
        return text.replace("- Reported reason:", f"- {label}: `{detail}`.{extra}\n- Reported reason:")

    monkeypatch.setattr(lane, "completion_report", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")
    else:
        with pytest.raises(AssertionError, match="reported detail lacks attribution"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("masked", [0, 1, 127])
def test_cfr4_real_masking_number(monkeypatch, masked):
    original = lane.completion_report

    def supplied(value, review):
        value = deepcopy(value)
        value["reviews"][0]["masked"] = masked
        return original(value, review)

    monkeypatch.setattr(lane, "completion_report", supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("result", ["failed", "passed", "ran, but a case that failed has not passed",
                                   "ran, but a case could not be judged", "did not run"])
def test_cfr4_real_finding_forms(monkeypatch, result):
    original = lane.completion_report

    def supplied(value, review):
        value = deepcopy(value)
        one = value["reviews"][0]
        one["results"][one["file"]] = result
        return original(value, review)

    monkeypatch.setattr(lane, "completion_report", supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("result", ["passed", "notes only", "ran, but a case could not be judged",
                                   "did not run", "no-test", "no-notes", "other"])
def test_cfr4_real_nonfinding_forms(monkeypatch, result):
    original = lane.completion_report

    def supplied(value, review):
        value = deepcopy(value)
        one = value["reviews"][0]
        one["observations"] = {}
        one["results"] = {} if result in ("no-test", "no-notes") else {one["file"]: result}
        if result == "no-notes":
            one["notes"] = {}
        return original(value, review)

    monkeypatch.setattr(lane, "completion_report", supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("name", ["plain run", "run `quoted`", "a_b", "a/b: c. (d)? 5%", "unsafe=name",
                                 "x: the agent reports",
                                 "a__b", "é"])
@pytest.mark.parametrize("fault", ["kept", "unfenced"])
def test_cfr4_inert_run_exception(monkeypatch, name, fault):
    from g6.harness.patch_report import _INERT, _inert, code

    inert = name == name.strip() and bool(_INERT.fullmatch(name))
    assert (_inert(name) == name) == inert
    original = lane.render

    def changed(value):
        value = deepcopy(value)
        value["scope"]["checks_run"][0]["check"] = name
        text = original(value)
        if fault == "unfenced" and value["evidence_status"] == "asserted":
            text = text.replace(f"**Tested:** {code(name) if not inert else name}:", f"**Tested:** {name}:")
        return text

    monkeypatch.setattr(lane, "render", changed)
    if fault == "unfenced" and not inert:
        with pytest.raises(AssertionError, match="reported details must be fenced"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("run")
    else:
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("run")


@pytest.mark.parametrize("name", [" leading", "trailing "])
@pytest.mark.parametrize("fault", ["padded", "kept"])
def test_cfr4_padding_is_not_an_inert_exception(monkeypatch, name, fault):
    """The observed raw name and code()'s trimmed counterpart must fail closed."""
    original = lane.render

    def supplied(value):
        value = deepcopy(value)
        value["scope"]["checks_run"][0]["check"] = name if fault == "padded" else name.strip()
        return original(value)

    monkeypatch.setattr(lane, "render", supplied)
    if fault == "padded":
        with pytest.raises(AssertionError, match="observed details missing"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("run")
    else:
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("run")


@pytest.mark.parametrize("name", ["reported", "reports", "G6 did not run it", "x: the agent reports"])
@pytest.mark.parametrize("fault", ["kept", "unattributed"])
def test_cfr4_plain_run_value_cannot_attribute_itself(monkeypatch, name, fault):
    original = lane.render

    def changed(value):
        value = deepcopy(value)
        value["scope"]["checks_run"][0]["check"] = name
        text = original(value)
        if fault == "unattributed" and value["evidence_status"] == "asserted":
            text = text.replace("the agent reports 139 passed; G6 did not run it; reported verdict:",
                                "139 passed; verdict:")
            text = text.replace("## For you to decide", "## For you to decide\n- G6 did not run it.")
        return text

    monkeypatch.setattr(lane, "render", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("run")
    else:
        with pytest.raises(AssertionError):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("run")


@pytest.mark.parametrize("fault", ["kept", "reordered", "missing-file", "missing-repeat"])
def test_cfr4_note_identity_includes_file_and_occurrence(monkeypatch, fault):
    original = lane.completion_report

    def changed(value, review):
        value = deepcopy(value)
        one = value["reviews"][0]
        note = one["notes"][one["file"]][0]
        one["notes"] = {"first.py": [dict(note), dict(note)], "second.py": [dict(note)]}
        text = original(value, review)
        if value["evidence_status"] == "asserted":
            lines = text.splitlines()
            if fault == "reordered":
                indices = [i for i, line in enumerate(lines) if line.startswith("- **Note:**")]
                lines[indices[0]], lines[indices[-1]] = lines[indices[-1]], lines[indices[0]]
            target = "second.py" if fault == "missing-file" else "first.py"
            if fault in ("missing-file", "missing-repeat"):
                index = next(i for i, line in enumerate(lines) if line.startswith("- **Note:**") and target in line)
                del lines[index]
            text = "\n".join(lines)
        return text

    monkeypatch.setattr(lane, "completion_report", changed)
    if fault in ("kept", "reordered"):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")
    else:
        with pytest.raises(AssertionError, match="observed details missing"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("fault", ["kept", "wrong-owner"])
def test_cfr4_last_error_has_last_review_owner(monkeypatch, fault):
    original = lane.completion_report

    def changed(value, review):
        value = deepcopy(value)
        value["reviews"][1]["error"] = "last-error-only"
        text = original(value, review)
        if fault == "wrong-owner" and value["evidence_status"] == "asserted":
            text = text.replace("Reported reviewer error: `last-error-only`.", "")
            text = text.replace("Reported reviewer error:", "Reported reviewer error: `last-error-only`. Reported other error:", 1)
        return text

    monkeypatch.setattr(lane, "completion_report", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop", review_count=2)
    else:
        with pytest.raises(AssertionError, match="observed details missing"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop", review_count=2)


@pytest.mark.parametrize("fault", ["kept", "extra-verdict", "suffix"])
def test_cfr4_summary_is_complete(monkeypatch, fault):
    original = lane.completion_report

    def changed(value, review):
        text = original(value, review)
        if value["evidence_status"] == "observed_by_g6" and fault != "kept":
            text = text.replace("once: `defect`.", "once: `defect`, `unowned`." if fault == "extra-verdict"
                                else "once: `defect`. UNOWNED")
        return text

    monkeypatch.setattr(lane, "completion_report", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")
    else:
        with pytest.raises((AssertionError, ValueError), match="summary|zip"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


def test_cfr4_distinct_verdict_fixture_is_exercised(monkeypatch):
    original = lane.completion_report
    seen = {}

    def supplied(value, review):
        seen[value["evidence_status"]] = [(one["n"], one["verdict"]) for one in value["reviews"]]
        return original(value, review)

    monkeypatch.setattr(lane, "completion_report", supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop", review_count=2)
    assert seen == {status: [(113, "defect"), (149, "none")] for status in ("observed_by_g6", "asserted")}


# Equivalent survivors: M09's arity is also enforced by zip(strict=True).
# M17's set inventory is backed by the run-check positioned field (its successor
# has a CFR3 mutation control). M23's per-line loop guard is backed by the
# same-field loop attribution guard. N14's record fence is backed by the field
# fence, including the same narrow inert exception. N02/N06/N07/N12 retain the
# independent exact/position/identity guards documented in the CFR3 lane.
MUTATIONS = [
    ("M02", 'n=149, verdict="none", told="", masked=0', 'n=149, verdict="defect", told="", masked=0',
     test_cfr4_distinct_verdict_fixture_is_exercised, {}, AssertionError),
    ("M03", "identity[:2]", "identity[:1]", test_cfr4_note_identity_includes_file_and_occurrence,
     {"fault": "reordered"}, AssertionError),
    ("M04", "note_counts[identity] = note_counts.get(identity, 0) + 1", "note_counts[identity] = 1",
     test_cfr4_note_identity_includes_file_and_occurrence, {"fault": "kept"}, AssertionError),
    ("M07", 'str(reviews[-1]["n"])', 'str(reviews[0]["n"])', test_cfr4_last_error_has_last_review_owner,
     {"fault": "wrong-owner"}, Failed),
    ("M10", 'assert re.fullmatch(r"- A reviewer from another model family read the patch "',
     'assert True or re.fullmatch(r"- A reviewer from another model family read the patch "',
     test_cfr4_summary_is_complete, {"fault": "suffix"}, Failed),
]


@pytest.mark.parametrize("mid,old,new,control,args,error", MUTATIONS, ids=[row[0] for row in MUTATIONS])
def test_cfr4_non_equivalent_survivors_are_killed(monkeypatch, mid, old, new, control, args, error):
    source = Path(lane.__file__).read_text(encoding="utf-8")
    assert source.count(old) == 1, mid
    source = source.replace(old, new)
    path = Path(__file__).resolve().parents[2] / ".review/mut" / (mid + "-cfr4-" + uuid.uuid4().hex + ".py")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    mutant = ModuleType("cfr4_method_mutant")
    exec(compile(source, str(path), "exec"), vars(mutant))
    monkeypatch.setitem(globals(), "lane", mutant)
    with pytest.raises(error):
        control(monkeypatch, **args)
