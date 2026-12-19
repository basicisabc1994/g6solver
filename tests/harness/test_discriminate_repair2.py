# SPDX-License-Identifier: Apache-2.0
"""Repair 2: capture agreement, closing snapshots and exact proposed-source bytes."""
from pathlib import Path
from contextlib import contextmanager
import ast
import hashlib
import sys

import pytest

from g6.harness import verification_search as vs
from g6.core.ledger import digest
from g6.workforce import repo_tests


# The general source-test scanner does not follow **args aliases at these call sites.
# These explicit rows review the unchanged acceptance folder rather than exempting it.
# All use declared_mcp_grants and replace repository/executor I/O with in-memory fakes;
# proposing search is disabled. No host, model, network or external repository is used.
REVIEW2_LOCAL_IO = {
    "test_candidate_transient_dependency_spanning_both_real_capture_reads_is_undecided": "local-or-no-send",
    "test_control_clean_dependency_through_real_capture_decides": "local-or-no-send",
    "test_control_dependency_changed_between_real_capture_reads_is_undecided": "local-or-no-send",
    "test_candidate_missing_closing_snapshot_cannot_decide_reading": "local-or-no-send",
    "test_control_completed_closing_snapshot_allows_reading": "local-or-no-send",
    "test_candidate_replaced_proposed_test_bytes_cannot_decide_own_reading": "local-or-no-send",
    "test_control_original_proposed_test_bytes_decide_own_reading": "local-or-no-send",
    "test_control_run_starting_on_other_bytes_cannot_decide": "local-or-no-send",
    "test_control_two_checks_are_associated_by_final_adapter": "local-or-no-send",
}


def test_review2_acceptance_nodes_have_explicit_local_io_inventory():
    path = Path(__file__).resolve().parents[1] / "_review_defdiag2/test_candidates.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    nodes = {node.name for node in tree.body if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")}
    assert nodes == REVIEW2_LOCAL_IO.keys()
    assert set(REVIEW2_LOCAL_IO.values()) == {"local-or-no-send"}


@pytest.mark.parametrize("changed", [False, True], ids=["clean", "changed-between-reads"])
def test_dependency_attribution_requires_agreeing_capture_reads(monkeypatch, changed):
    files = {"marker.py": "a" * 64, "calc.py": "b" * 64}
    sparse = {"marker.py": files["marker.py"]}
    change = repo_tests.Change(Path("."), "HEAD", "a" * 40, "a" * 40, (), {}, {}, (), ())
    real_capture = vs._copy_manifest

    def capture(change, *, deadline, state=None, artefact=None):
        if artefact is not None:
            return real_capture(change, deadline=deadline, artefact=artefact)
        if state is not None:
            state.update({**files, "calc.py": "c" * 64} if changed else files)
        return dict(files)

    monkeypatch.setattr(vs, "_copy_manifest", capture)
    monkeypatch.setattr(repo_tests, "snapshot", lambda *a, **kw: dict(sparse))
    if changed:
        with pytest.raises(OSError, match="G6_E_EXECUTION_ARTIFACT_UNAVAILABLE"):
            vs.bind_execution(change, sparse, deadline=1e18)
    else:
        bound = vs.bind_execution(change, sparse, deadline=1e18)
        assert vs._copy_manifest(change, deadline=1e18, artefact=bound) == files


@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("completed", [False, True], ids=["missing-closing", "completed-closing"])
def test_closing_snapshot_is_required_without_changing_the_assessment(monkeypatch, completed):
    import copy

    from g6.harness import patch_review
    from tests.harness.test_discriminate import _restored_race

    repo_args, race, _, _, _, _ = _restored_race(monkeypatch)
    if completed:
        race[0] = False
    repo_args["search"] = {"propose": False}
    monkeypatch.setattr(repo_tests, "collect", lambda *a, **kw: {"status": "uncertain", "reason": "synthetic"})
    monkeypatch.setattr(patch_review.time, "monotonic", lambda: 1.0)
    monkeypatch.setattr(vs, "_clock", lambda: 1.0)
    if not completed:
        monkeypatch.setattr(patch_review, "_closing", lambda *a, **kw: ({}, [], None))
    plain_args = copy.deepcopy(repo_args)
    del plain_args["proposed_checks"][0]["explanations"]
    plain = patch_review.review_patch(**plain_args)
    predicted = patch_review.review_patch(**repo_args)
    assessment = copy.deepcopy(predicted["assessment"])
    [reading] = assessment.pop("explanations")
    assert reading["observed"] != "skipped", reading
    assert assessment == plain["assessment"]
    assert reading["consistent_with"] == (["check_stale_or_wrong"] if completed else [])
    assert any(r["code"] == patch_review.CLOSING_NOT_FINISHED for r in assessment["reasons"]) == (not completed)


@pytest.mark.parametrize("replaced", [False, True], ids=["exact-utf8-source", "replaced-source"])
def test_own_test_bytes_are_required_for_attribution_without_changing_the_run(monkeypatch, replaced):
    source = "def test_case():\n    assert 'café'\n"
    other = "def test_case():\n    assert False\n"
    placed = "tests/g6_check_case/test_case.py"
    files = {"calc.py": "a" * 64}
    copied = {**files, placed: hashlib.sha256((other if replaced else source).encode("utf-8")).hexdigest()}
    artefact = vs.ExecutionSnapshot(files, files)
    change = repo_tests.Change(Path("."), "HEAD", "a" * 40, "a" * 40, (), {}, {}, (), ())
    calls = []

    @contextmanager
    def copy_tree(*args, **kwargs):
        assert kwargs["before"] == {placed: source}
        yield Path("synthetic-copy")

    def run(*args, **kwargs):
        calls.append(args[1])
        return {"verdict": "failed", "source_before": digest(copied)}

    monkeypatch.setattr(repo_tests, "repository_copy", copy_tree)
    monkeypatch.setattr(repo_tests, "_copy_snapshot", lambda *a, **kw: dict(copied))
    monkeypatch.setattr(repo_tests, "snapshot", lambda *a, **kw: dict(files))
    monkeypatch.setattr(repo_tests, "interpreter", lambda *a: sys.executable)
    monkeypatch.setattr(repo_tests, "_run", run)
    ran = vs._run_check(change, placed, source, placed + "::test_case", at_base=False,
                        timeout_s=60, artefact=artefact, attribution_only=True)
    assert calls == [[placed + "::test_case"]]
    assert {k: v for k, v in ran.items() if k != "execution_artifact"} == {
        "verdict": "failed", "source_before": digest(copied)}
    assert ("execution_artifact" in ran) == (not replaced)
