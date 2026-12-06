"""Review 2 candidates, not findings: run with the normal repository fixtures.

The admission guard and the validator must examine the same id. No model or
repository execution is needed; the repository boundary is a tripwire.
"""
import copy
import inspect

import pytest

from g6.harness import patch_review, verification_search as search, verification_templates as templates


class HiddenReserved(str):
    def __str__(self):
        return "caller-safe"


class FalseReserved(str):
    def __str__(self):
        return "g6p-check-1"


def proposal(ident):
    return {"id": ident, "requirement_id": "R1", "intent": "change", "file": "test_case.py",
            "source": "def test_case():\n    assert True\n"}


def template(ident):
    data = copy.deepcopy(templates.EXAMPLES["example.v1"])
    data["id"] = ident
    return data


def validate_request(kind, ident):
    kwargs = {kind: [proposal(ident) if kind == "proposed_checks" else template(ident)]}
    return patch_review._inputs("Calculation", "", [], None, 30,
                                [{"id": "R1", "text": "calculation", "checks": []}], **kwargs)


@pytest.mark.parametrize("kind", ["proposed_checks", "template_instances"])
@pytest.mark.parametrize("prefix", ["g6p-check-1", "g6p-example-1", "g6p-scenario-1"])
@pytest.mark.parametrize("form", ["bytes", "bytearray", "lying-str"])
def test_coerced_reserved_id_refuses_at_input_validation(kind, prefix, form):
    ident = {"bytes": prefix.encode(), "bytearray": bytearray(prefix.encode()),
             "lying-str": HiddenReserved(prefix)}[form]
    with pytest.raises(patch_review._Refused, match="proposed check ids must be unique"):
        validate_request(kind, ident)


@pytest.mark.parametrize("kind", ["proposed_checks", "template_instances"])
@pytest.mark.parametrize("form", ["bytes", "bytearray", "lying-str"])
def test_coerced_reserved_id_never_reaches_repository(tmp_path, monkeypatch, kind, form):
    prefix = "g6p-check-1"
    ident = {"bytes": prefix.encode(), "bytearray": bytearray(prefix.encode()),
             "lying-str": HiddenReserved(prefix)}[form]

    def unexpected(*args, **kwargs):
        pytest.fail("reserved id crossed input validation into repository access")

    monkeypatch.setattr(patch_review.repo_tests, "checked_repo", unexpected)
    kwargs = {kind: [proposal(ident) if kind == "proposed_checks" else template(ident)]}
    got = patch_review.review_patch(tmp_path / "absent", task="Calculation",
        requirements=[{"id": "R1", "text": "calculation", "checks": []}], **kwargs)
    assert got["ok"] is False
    assert got["warning_card"]["code"] == "G6_E_INPUT_VALIDATION"
    assert "proposed check ids must be unique" in got["warning_card"]["message"]


@pytest.mark.parametrize("kind", ["proposed_checks", "template_instances"])
def test_legal_underlying_id_is_not_refused_by_display_hook(kind):
    parsed = validate_request(kind, FalseReserved("caller-safe"))
    [one] = parsed[3 if kind == "proposed_checks" else 4]
    assert type(one.id) is str
    assert one.id == "caller-safe"


# PROPOSED LEAD NOTE 2026-12-06: diagnose merge, lead ruling R1: G6P-check-1 and g6P-check-1 moved to the refused
# cases of test_control_plain_reserved_ids_refuse (g6p- is reserved after case folding).
@pytest.mark.parametrize("kind", ["proposed_checks", "template_instances"])
@pytest.mark.parametrize("ident", ["caller-safe"])
def test_control_legal_exact_ids_are_admitted(kind, ident):
    parsed = validate_request(kind, ident)
    [one] = parsed[3 if kind == "proposed_checks" else 4]
    assert one.id == ident


@pytest.mark.parametrize("kind", ["proposed_checks", "template_instances"])
@pytest.mark.parametrize("ident", ["g6p-check-1", "\uff47\uff16\uff50-check-1", "G6P-check-1", "g6P-check-1"])
def test_control_plain_reserved_ids_refuse(kind, ident):
    with pytest.raises(patch_review._Refused, match="proposed check ids must be unique"):
        validate_request(kind, ident)


@pytest.mark.parametrize("kind", ["proposed_checks", "template_instances"])
@pytest.mark.parametrize("form", ["bytes", "bytearray", "lying-str"])
def test_control_validator_decodes_underlying_reserved_id(kind, form):
    prefix = "g6p-check-1"
    ident = {"bytes": prefix.encode(), "bytearray": bytearray(prefix.encode()),
             "lying-str": HiddenReserved(prefix)}[form]
    # Establish whether this Python form is admitted, rather than attributing an
    # unrelated validation exception to a namespace bypass.
    if kind == "proposed_checks":
        one = search.ProposedCheck.model_validate(proposal(ident))
    else:
        # PROPOSED LEAD NOTE 2026-12-06: diagnose merge, lead ruling R1: template_instances itself refuses the decoded
        # g6p- id now, so the decoding is shown on G6's own path (_proposer=True), and the caller's path is refused.
        with pytest.raises(ValueError, match="g6p-"):
            templates.template_instances([template(ident)], {"R1"})
        [one] = templates.template_instances([template(ident)], {"R1"}, _proposer=True)
    assert type(one.id) is str
    assert one.id == prefix


def test_control_internal_keyword_is_confined_to_python_helper():
    [one] = search.proposed_checks([proposal("g6p-check-1")], {"R1"}, _proposer=True)
    assert one.id == "g6p-check-1"
    assert "_proposer" not in inspect.signature(patch_review.review_patch).parameters
    with pytest.raises(ValueError, match="Extra inputs are not permitted"):
        search.proposed_checks([{**proposal("caller-safe"), "_proposer": True}], {"R1"})


def test_control_prevalidated_template_reserved_id_refuses():
    instance = templates.TemplateInstance(**template("g6p-example-1"))
    with pytest.raises(patch_review._Refused, match="proposed check ids must be unique"):
        patch_review._inputs("Calculation", "", [], None, 30,
            [{"id": "R1", "text": "calculation", "checks": []}], template_instances=[instance])
