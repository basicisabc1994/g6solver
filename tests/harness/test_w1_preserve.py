"""W1 risk-5 controls: scoped preservation through the one public review path.

Runner/copy/Git reads are recorded offline stand-ins. These tests do not establish
OS confinement; the lead must also run a real confined synthetic repository.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from g6.harness import change_map, completion_loop, library_review_gate, patch_review
from g6.harness.workflow import evidence
from g6.workforce import repo_tests
from tests.harness.test_patch_review import result

FILE = "tests/harness/test_w1_preserve.py"
NODE = FILE + "::test_baseline"
DEFAULT = "g6-default-preserve"


@pytest.fixture
def recorded(monkeypatch):
    root = Path.cwd()
    sha = hashlib.sha256((root / FILE).read_bytes()).hexdigest()
    before = {"calc.py": "a" * 64}  # snapshot lists changed inputs, not unchanged tracked tests.
    change = repo_tests.Change(root, "HEAD", "b" * 40, "b" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    state = dict(patch=result([NODE]), base=result([NODE]), selected=[FILE], authored=False,
                 baseline=(root / FILE).read_bytes(),
                 comparison={"verdict": "not_run", "said": "not recorded"},
                 captured=sha, shadow={}, loaded=["calc.py"], stale=False, calls=[], snapshots=0)

    def snapshot(*args):
        state["snapshots"] += 1
        return {**before, **({"calc.py": "c" * 64} if state["stale"] and state["snapshots"] > 1 else {})}

    def execute(root, ids, **kwargs):
        if kwargs.get("change") is not None:
            state["calls"].append(("comparison", list(ids)))
            return {FILE: state["comparison"]}
        state["calls"].append(("patch", list(ids)))
        return state["patch"]

    def at_base(change, ids, **kwargs):
        state["calls"].append(("base", list(ids)))
        return state["base"]

    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.delenv("G6_W1_REVIEW", raising=False)
    monkeypatch.delenv("G6_DEFAULT_REQUIREMENT", raising=False)
    monkeypatch.setattr(repo_tests, "checked_repo", lambda repo: root)
    monkeypatch.setattr(repo_tests, "change", lambda *args: change)
    monkeypatch.setattr(repo_tests, "snapshot", snapshot)
    monkeypatch.setattr(repo_tests, "related_texts", lambda *args: ({}, {}))
    monkeypatch.setattr(repo_tests, "test_related", lambda *args: [])
    monkeypatch.setattr(repo_tests, "loadable_changes", lambda *args: {})
    monkeypatch.setattr(repo_tests, "ignored_inputs", lambda *args: repo_tests.Ignored((), {}, True))
    monkeypatch.setattr(repo_tests, "diff_text", lambda *args: "")
    monkeypatch.setattr(repo_tests, "derive_tests", lambda *args, **kwargs: (state["selected"], 0))
    monkeypatch.setattr(repo_tests, "_listed_at", lambda *args, **kwargs: {FILE: ("100644", "blob", "b" * 40,
                                                                               str(len(state["baseline"])))})
    monkeypatch.setattr(repo_tests, "blob_bytes", lambda *args, **kwargs: state["baseline"])
    monkeypatch.setattr(repo_tests, "changed_loaded", lambda *args: state["loaded"])
    monkeypatch.setattr(repo_tests, "shadowed", lambda *args: state["shadow"])
    monkeypatch.setattr(repo_tests, "selection_audit", lambda *args: [])
    monkeypatch.setattr(library_review_gate, "apply_review", lambda *args: None)
    monkeypatch.setattr(evidence, "capture_sources", lambda root, ids: {n: state["captured"] for n in ids})
    monkeypatch.setattr(patch_review, "_execute", execute)
    monkeypatch.setattr(patch_review, "_execute_at_base", at_base)
    monkeypatch.setattr(patch_review, "_written", lambda *args: state["authored"])
    monkeypatch.setattr(patch_review, "_gate", lambda *args: {"receipts": [], "findings": []})
    monkeypatch.setattr(patch_review, "_change_neighbourhood", lambda *args, **kwargs: change_map.empty())
    return root, state


def review(recorded, requirements=()):
    root, _ = recorded
    return patch_review.review_patch(root, task="Keep existing behavior", requirements=list(requirements),
                                     search={"propose": False})["assessment"]


def preservation(assessment):
    return next(req for req in assessment["requirements"] if req["id"] == DEFAULT)


def test_unchanged_selected_nodes_support_only_narrow_preservation(recorded):
    assessment = review(recorded)
    req = preservation(assessment)
    assert assessment["outcome"] == patch_review.SUPPORTED, assessment["reasons"]
    assert req["kind"] == "preserve" and req["provenance"] == "stated"
    assert req["origin"] == "default_preserve"
    assert req["text"] == "The unchanged baseline checks selected for the changed Python modules still pass."
    assert [check["id"] for check in req["checks"]] == [NODE]
    assert recorded[1]["calls"] == [("patch", [FILE]), ("base", [NODE])]
    assert "does everything the task needs" in assessment["summary"]


def test_old_passing_nodes_do_not_support_arbitrary_change_requirement(recorded):
    assessment = review(recorded, [{"id": "R1", "text": "Implement the new behavior", "checks": [NODE]}])
    assert assessment["outcome"] == patch_review.INSUFFICIENT
    assert [req["id"] for req in assessment["requirements"]] == ["R1"]
    assert patch_review.SELF_CHECKED in {r["code"] for r in assessment["reasons"]}


@pytest.mark.parametrize("empty", ["no_selection", "empty", "uncollected", "skipped", "mixed_skip", "setup_error"])
def test_no_empty_or_unreadable_run_supports_the_default(recorded, empty):
    state = recorded[1]
    if empty == "no_selection":
        state["selected"] = []
    elif empty == "skipped":
        state["patch"] = result(skipped=[NODE])
    elif empty == "mixed_skip":
        state["patch"] = result([NODE], skipped=[FILE + "::test_skipped"])
    elif empty == "setup_error":
        state["patch"] = result([NODE])
        state["patch"]["test_outcomes"][NODE]["setup"] = "failed"
    else:
        state["patch"] = result(verdict="no_tests_collected" if empty == "uncollected" else "passed")
    assessment = review(recorded)
    assert preservation(assessment)["status"] == patch_review.NOT_ESTABLISHED
    assert assessment["outcome"] != patch_review.SUPPORTED


@pytest.mark.parametrize("control", ["missing", "empty", "skipped", "failed"])
def test_default_requires_passing_base_control(recorded, control):
    state = recorded[1]
    state["base"] = {"verdict": "not_run", "said": "time budget"} if control == "missing" else (
        result(skipped=[NODE]) if control == "skipped" else
        result(failed=[NODE]) if control == "failed" else result())
    assessment = review(recorded)
    assert preservation(assessment)["status"] == patch_review.NOT_ESTABLISHED
    assert assessment["outcome"] != patch_review.SUPPORTED


@pytest.mark.parametrize("gap", ["authored", "no_capture", "changed_since_base", "not_loaded", "loading_unknown"])
def test_source_and_independence_gaps_never_bind_preservation(recorded, gap):
    state = recorded[1]
    if gap == "authored":
        state["authored"] = True
    elif gap == "no_capture":
        state["captured"] = ""
    elif gap == "changed_since_base":
        state["baseline"] = b"changed test source\n"
    elif gap == "not_loaded":
        state["loaded"] = []
    else:
        state["shadow"] = None
    assessment = review(recorded)
    assert preservation(assessment)["status"] == patch_review.NOT_ESTABLISHED
    assert assessment["outcome"] != patch_review.SUPPORTED


def test_an_edit_after_the_last_run_invalidates_support(recorded):
    recorded[1]["stale"] = True
    assessment = review(recorded)
    assert preservation(assessment)["checks"]
    assert assessment["outcome"] == patch_review.INTEGRITY
    assert "repository_changed_during_review" in {r["code"] for r in assessment["reasons"]}


@pytest.mark.parametrize("base, outcome", [("passed", patch_review.DEFECT), ("failed", patch_review.INSUFFICIENT),
                                          (None, patch_review.INSUFFICIENT)])
def test_a_failed_selected_node_never_leaves_preservation_supported(recorded, base, outcome):
    state = recorded[1]
    state["patch"] = result(failed=[NODE])
    state["comparison"] = {"verdict": "not_run", "said": "recorded comparison", "patched": "failed"}
    if base is not None:
        state["comparison"]["baseline"] = base
    assessment = review(recorded)
    assert preservation(assessment)["status"] == patch_review.FAILED
    assert assessment["outcome"] == outcome, assessment["reasons"]


def test_check_ceiling_does_not_silently_choose_a_passing_subset(recorded):
    recorded[1]["patch"] = result([FILE + f"::test_baseline_{n}" for n in range(201)])
    assessment = review(recorded)
    assert preservation(assessment)["status"] == patch_review.NOT_ESTABLISHED
    assert assessment["outcome"] != patch_review.SUPPORTED
    assert any("more than 200 eligible nodes" in note for note in assessment["unknowns"])


@pytest.mark.parametrize("setting", ["G6_W1_REVIEW", "G6_DEFAULT_REQUIREMENT"])
def test_one_off_control_keeps_the_legacy_empty_requirement_path(recorded, monkeypatch, setting):
    monkeypatch.setenv(setting, "off")
    assessment = review(recorded)
    assert assessment["requirements"] == []
    assert assessment["outcome"] == patch_review.INSUFFICIENT
    assert recorded[1]["calls"] == [("patch", [FILE])]


def test_stop_final_review_requests_the_same_default_path(monkeypatch):
    calls = []
    monkeypatch.delenv("G6_W1_REVIEW", raising=False)
    monkeypatch.delenv("G6_DEFAULT_REQUIREMENT", raising=False)
    monkeypatch.setattr(completion_loop, "review_patch", lambda *args, **kwargs: calls.append(kwargs) or {})
    completion_loop._final_review(Path.cwd(), "Keep existing behavior", "HEAD")
    assert len(calls) == 1
    assert calls[0]["requirements"] == []


@pytest.mark.parametrize("setting", ["G6_W1_REVIEW", "G6_DEFAULT_REQUIREMENT"])
def test_disabled_default_keeps_stop_final_review_request(monkeypatch, setting):
    calls = []
    monkeypatch.setenv(setting, "off")
    monkeypatch.setattr(completion_loop, "review_patch", lambda *args, **kwargs: calls.append(kwargs) or {})
    completion_loop._final_review(Path.cwd(), "Keep existing behavior", "HEAD")
    assert calls[0]["requirements"] == [{"id": completion_loop.REQUIREMENT,
                                          "text": "Keep existing behavior", "checks": []}]
