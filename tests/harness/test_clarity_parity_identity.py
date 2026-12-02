# SPDX-License-Identifier: Apache-2.0
"""CFR3 field identity and mutation controls; production files are never changed."""
from pathlib import Path
from types import ModuleType
import uuid

import pytest
from _pytest.outcomes import Failed

from tests.harness import test_asserted_report as lane


@pytest.mark.parametrize("placement", ["card", "fixed", "report", "no-clean", "partial-frame", "wrong-section"])
def test_cfr3_framing_is_exact_and_position_bound(monkeypatch, placement):
    """N02-N05, M18 and N12: framing owns no suffix or other occurrence."""
    original = lane.completion_report if placement != "report" else lane.render

    def changed(value, *args):
        text = original(value, *args)
        if value["evidence_status"] != "observed_by_g6":
            if placement == "report":
                text = text.replace("## Not established", "- Reported source digest: `future-digest-alpha`.\n## Not established")
            if placement == "partial-frame":
                text = text.replace("Reported reviewer verdict: `defect`.",
                                    "Reported reviewer verdict: `defect`. Reported source digest: `future-digest-alpha`.")
            return text
        if placement == "card":
            return text.replace("- **Caught:** not recorded.", "- **Caught:** not recorded. NEW-UNOWNED")
        if placement == "fixed":
            return text.replace("- A model wrote these tests, so none of them passes a requirement.",
                                "- A model wrote these tests, so none of them passes a requirement. NEW-UNOWNED")
        if placement == "report":
            return text.replace("## For you to decide", "## For you to decide\n- Source digest: `future-digest-alpha`.")
        if placement == "no-clean":
            return text.replace(" ``: `` parity_error", " ``; `` parity_error")
        if placement == "partial-frame":
            return text.replace("Not labelled by you.", "Not labelled by you.Source digest: future-digest-alpha.", 1)
        return text.replace("## What this loop does not show", "## What this loop does not show\n"
                            "- **Found:** no reviewer's case failed at the parent and on the patch.")

    monkeypatch.setattr(lane, "render" if placement == "report" else "completion_report", changed)
    with pytest.raises(AssertionError, match="observed details missing"):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer(
            "static-finding" if placement == "report" else "review-loop")


@pytest.mark.parametrize("fault", ["dropped", "unfenced", "kept"])
def test_cfr3_run_name_has_its_own_field(monkeypatch, fault):
    """M17: a run name cannot borrow its equal verdict, even for fencing."""
    from copy import deepcopy

    original = lane.render

    def changed(value):
        value = deepcopy(value)
        value["scope"]["checks_run"][0].update(check="same=field=value", verdict="same=field=value")
        text = original(value)
        if value["evidence_status"] == "asserted":
            name = {"dropped": "omitted-name", "unfenced": "same=field=value",
                    "kept": "`same=field=value`"}[fault]
            text = text.replace("**Tested:** `same=field=value`:", f"**Tested:** {name}:")
        return text

    monkeypatch.setattr(lane, "render", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("run")
    else:
        with pytest.raises(AssertionError, match="observed details missing|reported details must be fenced"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("run")


@pytest.mark.parametrize("fault", ["extra-argument", "kept"])
def test_cfr3_reproduction_command_shape_is_accounted(monkeypatch, fault):
    """N11: extracting the node must not discard another command argument."""
    original = lane.render

    def changed(value):
        text = original(value)
        if fault == "extra-argument" and value["evidence_status"] == "observed_by_g6":
            text = text.replace("'``; not run at the base commit", "' --unowned-argument``; not run at the base commit")
        return text

    monkeypatch.setattr(lane, "render", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("stated-reproduction")
    else:
        with pytest.raises(AssertionError, match="observed details missing.*command"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("stated-reproduction")


@pytest.mark.parametrize("fault", ["changed", "kept"])
def test_cfr3_scalar_fencing_belongs_to_its_field(monkeypatch, fault):
    """N10: an unfenced count cannot borrow an equal, fenced neighbour."""
    from copy import deepcopy

    original = lane.completion_report

    def changed(value, review):
        value = deepcopy(value)
        value["repairs"] = value["max_repairs"] = 3
        text = original(value, review)
        if fault == "changed" and value["evidence_status"] == "asserted":
            text = text.replace("repairs: `3` of at most `3`", "repairs: 3 of at most `3`")
        return text

    monkeypatch.setattr(lane, "completion_report", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")
    else:
        with pytest.raises(AssertionError, match="reported details must be fenced"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


@pytest.mark.parametrize("fault", ["bad-total", "kept"])
def test_cfr3_masking_is_an_aggregate_of_owned_fields(monkeypatch, fault):
    """M13's retired single-owner guard is replaced by an aggregate relation."""
    from copy import deepcopy

    original = lane.completion_report

    def changed(value, review):
        value = deepcopy(value)
        value["reviews"][1]["masked"] = 19
        text = original(value, review)
        if fault == "bad-total" and value["evidence_status"] == "observed_by_g6":
            text = text.replace("in place of 146 values", "in place of 127 values")
        return text

    monkeypatch.setattr(lane, "completion_report", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop", review_count=2)
    else:
        with pytest.raises(AssertionError, match="observed details missing"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop", review_count=2)


# N02 is equivalent: even a broad card selector must pass the subsequent exact
# raw == frame comparison; its first malformed line still fails closed.
# N06 is equivalent: removing the indentation no-op reaches the same append().
# N07 is equivalent after CFR3: positioned() independently accounts for a pointer
# used as a file/node field; its original exemption cannot discard that identity.
# N12 is equivalent after CFR3: framing_position() applies the same section and
# record restrictions after the old candidates selection, even if it is broadened.
# M17's old set-inventory statement is redundant with positioned(). N10 is not:
# removing scalar inventory admits the wrong masking total (the control above).
# Their successor mutations below remove the actual run-name/scalar identity.
MUTATIONS = [
    ("M13", "total = sum(counts)", "total = counts[0]", "masking", {"fault": "kept"}),
    ("M17", 'put(("run-check", 0), fenced[2].strip() if fenced else text, bool(fenced), raw)',
     "pass", "run", {"fault": "unfenced"}),
    ("M18", 'if residual == frame or residual.startswith(frame + " "):',
     "if residual.startswith(frame):", "framing", {"placement": "partial-frame"}),
    ("N03", "if raw == frame:", "if raw.startswith(frame):", "framing", {"placement": "fixed"}),
    ("N04", 'and kind in ("run", "base-run", "activity") else "report")',
     'and kind in ("run", "base-run", "activity") else "record")', "framing", {"placement": "report"}),
    ("N05", 'assert re.fullmatch(r"- \\*\\*No clean review:\\*\\* <value>: <value>\\.",',
     'assert True or re.fullmatch(r"- \\*\\*No clean review:\\*\\* <value>: <value>\\.",',
     "framing", {"placement": "no-clean"}),
    ("N10", 'tokens += [(m.start(), m.end(), m[0]) for m in re.finditer(r"(?<![\\w.-])\\d+(?![\\w.])", plain)]',
     "pass", "scalar", {"fault": "kept"}),
    ("N11", 'assert len(words) == 4 and span == "python -m pytest " + shlex.quote(words[3]),',
     "assert True,", "command", {"fault": "extra-argument"}),
]


@pytest.mark.parametrize("mid,old,new,control,args", MUTATIONS, ids=[row[0] for row in MUTATIONS])
def test_cfr3_non_equivalent_method_mutants_are_killed(monkeypatch, mid, old, new, control, args):
    source = Path(lane.__file__).read_text(encoding="utf-8")
    assert source.count(old) == 1, mid
    source = source.replace(old, new)
    path = Path(__file__).resolve().parents[2] / ".review/mut" / (mid + "-cfr3-" + uuid.uuid4().hex + ".py")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    mutant = ModuleType("cfr3_method_mutant")
    exec(compile(source, str(path), "exec"), vars(mutant))
    controls = {"framing": test_cfr3_framing_is_exact_and_position_bound,
                "run": test_cfr3_run_name_has_its_own_field,
                "scalar": test_cfr3_scalar_fencing_belongs_to_its_field,
                "masking": test_cfr3_masking_is_an_aggregate_of_owned_fields,
                "command": test_cfr3_reproduction_command_shape_is_accounted}
    monkeypatch.setitem(globals(), "lane", mutant)
    with pytest.raises(AssertionError if args.get("fault") == "kept" else Failed):
        controls[control](monkeypatch, **args)


@pytest.mark.parametrize("fault", ["borrowed", "kept"])
def test_cfr3_masking_count_label_inside_a_value_owns_nothing(monkeypatch, fault):
    from copy import deepcopy

    original = lane.completion_report

    def changed(value, review):
        value = deepcopy(value)
        value["reviews"][0]["why"] = "prefix Reported masking count: `127`. suffix"
        text = original(value, review)
        if fault == "borrowed" and value["evidence_status"] == "asserted":
            text = text.replace(" Reported masking count: `127`.\n", "\n")
        return text

    monkeypatch.setattr(lane, "completion_report", changed)
    if fault == "kept":
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")
    else:
        with pytest.raises(AssertionError, match="observed details missing"):
            lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


def test_cfr3_field_labels_inside_values_do_not_create_fields(monkeypatch):
    from copy import deepcopy

    original = lane.completion_report

    def supplied(value, review):
        value = deepcopy(value)
        value["reviews"][0]["why"] = "prefix Source digest: same-value. suffix"
        return original(value, review)

    monkeypatch.setattr(lane, "completion_report", supplied)
    lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop")


def test_cfr3_found_count_cannot_borrow_total_review_count(monkeypatch):
    original = lane.completion_report

    def changed(value, review):
        text = original(value, review)
        if value["evidence_status"] == "observed_by_g6":
            lines, omit_reason = [], False
            for line in text.splitlines():
                if line.startswith("- **Open:** review 149:"):
                    omit_reason = True
                    continue
                if omit_reason and line.startswith("  - The reviewer's reasons:"):
                    omit_reason = False
                    continue
                lines.append(line)
            text = "\n".join(lines)
        return text

    monkeypatch.setattr(lane, "completion_report", changed)
    with pytest.raises(AssertionError, match="observed details missing"):
        lane.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer("review-loop", review_count=2)
