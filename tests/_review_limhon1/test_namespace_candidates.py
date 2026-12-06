"""B6 candidates and controls; execution blocked by pytest's basetemp permissions."""
import copy
import inspect

import pytest

from g6.harness import patch_review, verification_templates as templates
from g6.harness import verification_search as search, verification_proposer as proposer


def proposal(ident):
    return {"id": ident, "requirement_id": "R1", "intent": "change", "file": "test_case.py",
            "source": "def test_case():\n    assert True\n"}


def instance(ident):
    item = copy.deepcopy(templates.EXAMPLES["example.v1"])
    item["id"] = ident
    return item


@pytest.mark.parametrize("ident", ["g6p-check-1", "g6p-example-1", "g6p-scenario-1"])
def test_template_namespace_refuses_before_repository(tmp_path, monkeypatch, ident):
    def unexpected(*args, **kwargs):
        pytest.fail("caller g6p- template id reached repository access instead of input refusal")

    monkeypatch.setattr(patch_review.repo_tests, "checked_repo", unexpected)
    got = patch_review.review_patch(
        tmp_path / "absent", task="Calculation", requirements=[{"id": "R1", "text": "calculation", "checks": []}],
        template_instances=[instance(ident)])
    assert got["ok"] is False
    assert got["warning_card"]["code"] == "G6_E_INPUT_VALIDATION"
    assert "proposed check ids must be unique" in got["warning_card"]["message"]


def test_control_duplicate_template_and_proposer_ids_stop_before_origin_assignment(tmp_path, monkeypatch):
    # Search has a second, later duplicate-id guard. Do not confuse admission bypass with proven misattribution.
    # PROPOSED LEAD NOTE 2026-12-06: diagnose merge, lead ruling R1: template_instances refuses a caller's g6p- id
    # itself now, so this control builds its colliding instance as G6's own parser admits one (_proposer=True); the
    # guard it controls, search's duplicate-id refusal, is unchanged and so is every assertion.
    [caller] = templates.template_instances([instance("g6p-check-1")], {"R1"}, _proposer=True)
    bindings = {"function": ["module", "calc", "add", "calc.py"],
                "cases": [{"args": [2, 3], "expect": "returns", "value": 5}]}
    check, placed, compiled_origin = templates.compiled_check(tmp_path, caller, bindings, [])
    owner = object.__new__(proposer.Proposer)
    owner.root, owner.room, owner.ids = tmp_path, 1, {"R1"}
    owner.found, owner.model = proposer.Proposals(), "offline fixture"
    owner._check(proposal("ignored"))
    assert len(owner.found.checks) == 1
    origins = {**{check.id: compiled_origin}, **owner.found.origins}

    def unexpected(*args, **kwargs):
        pytest.fail("duplicate ids reached origin assignment or execution")

    monkeypatch.setattr(search, "_origin", unexpected)
    monkeypatch.setattr(search, "_run_check", unexpected)
    with pytest.raises(ValueError, match="proposed and retained check ids must be unique"):
        search.search(None, [check, *owner.found.checks], {**{check.id: placed}, **owner.found.placed},
                      deadline=0, artifact="", origins=origins)


def test_python_string_subclass_cannot_hide_reserved_prefix(tmp_path, monkeypatch):
    class CallerId(str):
        def startswith(self, *args, **kwargs):
            return False

    def unexpected(*args, **kwargs):
        pytest.fail("raw id's startswith hook bypassed reserved-prefix admission")

    monkeypatch.setattr(patch_review.repo_tests, "checked_repo", unexpected)
    got = patch_review.review_patch(
        tmp_path / "absent", task="Calculation", requirements=[{"id": "R1", "text": "calculation", "checks": []}],
        proposed_checks=[proposal(CallerId("g6p-check-1"))])
    assert got["ok"] is False
    assert got["warning_card"]["code"] == "G6_E_INPUT_VALIDATION"


@pytest.mark.parametrize("ident", ["g6p-check-1", "g6p-example-1", "g6p-scenario-1", "g6p-"])
def test_control_freeform_namespace_is_refused(ident):
    with pytest.raises(ValueError, match="proposed check ids must be unique"):
        search.proposed_checks([proposal(ident)], {"R1"})


def test_control_caller_template_keeps_its_origin(tmp_path):
    [one] = templates.template_instances([instance("caller-example-1")], {"R1"})
    bindings = {"function": ["module", "calc", "add", "calc.py"],
                "cases": [{"args": [2, 3], "expect": "returns", "value": 5}]}
    check, _, origin = templates.compiled_check(tmp_path, one, bindings, [])
    assert search._origin(check, {check.id: origin}) is origin
    assert "proposer" not in origin.proposed_by


@pytest.mark.parametrize("ident", ["G6P-check-1", "g6P-check-1"])
def test_control_case_variants_are_distinct_from_generated_ids(ident):
    # PROPOSED LEAD NOTE 2026-12-06: diagnose merge, lead ruling R1: the case variants are refused spellings now (g6p-
    # is reserved after case folding); every use of origins stays exact-keyed, so G6's own check is never attributed
    # through a case variant's key.
    with pytest.raises(ValueError, match="g6p-"):
        search.proposed_checks([proposal(ident)], {"R1"})
    [one] = search.proposed_checks([proposal("g6p-check-1")], {"R1"}, _proposer=True)
    own_origin = search.Origin(label="proposed by G6's proposer")
    assert search._origin(one, {ident: own_origin}) is search.FREE_FORM


@pytest.mark.parametrize("ident", [" g6p-check-1", "g6p-check-1 ", "g6p-check-1\n", "g6p-\u200bcheck-1",
                                  "\uff47\uff16\uff50-check-1", "g6p\u2010check-1"])
def test_control_whitespace_and_unicode_cannot_normalize_into_own_id(ident):
    try:
        [one] = search.proposed_checks([proposal(ident)], {"R1"})
    except ValueError:
        return
    assert one.id != "g6p-check-1"
    assert search._origin(one, {"g6p-check-1": search.Origin(label="G6")}) is search.FREE_FORM


@pytest.mark.parametrize("where", ["item", "review"])
def test_control_internal_keyword_is_not_a_request_field(where):
    if where == "item":
        item = {**proposal("caller-1"), "_proposer": True}
        with pytest.raises(ValueError, match="Extra inputs are not permitted"):
            search.proposed_checks([item], {"R1"})
    else:
        assert "_proposer" not in inspect.signature(patch_review.review_patch).parameters


def test_control_python_parser_explicit_internal_keyword():
    # This Python helper's keyword is callable in-process, as documented. It is not an MCP input.
    [check] = search.proposed_checks([proposal("g6p-check-1")], {"R1"}, _proposer=True)
    assert check.id == "g6p-check-1"
