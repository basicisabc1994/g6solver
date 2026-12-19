"""Review 2 candidates and controls. Not executed: prescribed pytest is sandbox-limited.

All fake filesystem and executor state is in memory. No host or model is used.
The capture, binding, check runner, search and final assessment code remain real
except where a test explicitly replaces an I/O boundary.
"""
from __future__ import annotations

import copy
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import patch_review, verification_search as vs
from g6.workforce import repo_tests
from tests.harness.test_discriminate import _restored_race
from tests.harness.test_proposed_checks import result

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")

GOOD = "def add(a, b):\n    return a + b\n"
BAD = "def add(a, b):\n    return a - b\n"


def _reading(reply):
    assert "assessment" in reply, reply
    [reading] = reply["assessment"]["explanations"]
    return reading


def _undecided(reading):
    assert reading["consistent_with"] == [], reading
    assert {row["reading"] for row in reading["explanations"]} == {"not_decided"}, reading


def _real_capture(monkeypatch, *, mode):
    """The real recursive baseline and manifest both read the transient dependency.

    Sparse snapshots always hold the reviewed marker and git metadata; calc.py
    was unchanged when the review began and is restored for every snapshot.
    No replacement capture supplies an idealized baseline here.
    """
    real_bind = vs.bind_execution
    args, race, executions, live, reviewed, sha = _restored_race(monkeypatch)
    args["search"] = {"propose": False}
    reviewed["marker.py"] = sha("new\n")
    live.update(reviewed)
    root = Path(args["repo"])
    stage = b"100644 " + b"a" * 40 + b" 0\tcalc.py\0"

    def git(root, *argv, **kwargs):
        if "--stage" in argv:
            return stage
        return b"calc.py\0marker.py\0" if "-co" in argv else b""

    sparse = {"marker.py": reviewed["marker.py"], repo_tests._HEAD: sha(""),
              repo_tests._INDEX: sha(stage.decode()), repo_tests._MARKS: sha("")}
    change = repo_tests.Change(root, "HEAD", "a" * 40, "a" * 40,
                              ("marker.py",), {"marker.py": "old\n"},
                              {"marker.py": "new\n"}, ("marker.py",), ())
    monkeypatch.setattr(repo_tests, "change", lambda *a, **kw: change)
    monkeypatch.setattr(repo_tests, "_git", git)
    monkeypatch.setattr(repo_tests, "snapshot", lambda *a, **kw: dict(sparse))
    monkeypatch.setattr(repo_tests, "_generated_files", lambda *a, **kw: ({}, {}))
    monkeypatch.setattr(repo_tests, "collect", lambda *a, **kw: {"status": "uncertain", "reason": "synthetic"})
    monkeypatch.setattr(patch_review, "_closing", lambda *a, **kw: ({}, [], dict(sparse)))
    monkeypatch.setattr(vs, "bind_execution", real_bind)

    class CapturedFile:
        def __init__(self, rel):
            self.rel = rel

        def is_file(self):
            return True

        def stat(self):
            return SimpleNamespace(st_size=40)

        def resolve(self):
            return root / self.rel

    reads = []

    def capture_digest(path):
        if path.rel == "calc.py":
            reads.append(path.rel)
            # In the candidate the change spans BOTH independent raw reads;
            # the existing repair lane races only the second read.
            bad = mode == "both-reads" or mode == "second-read" and len(reads) == 2
            return sha(BAD if bad else GOOD)
        return reviewed[path.rel]

    monkeypatch.setattr(repo_tests, "_disk", lambda root, rel: CapturedFile(rel))
    monkeypatch.setattr(repo_tests, "_digest", capture_digest)
    race[0] = mode != "clean"
    reply = patch_review.review_patch(**args)
    assert len(reads) == 2, "control: real baseline and real manifest each read the dependency"
    assert live == reviewed, "control: the original tree is restored"
    assert len(executions) == 1, "control: exactly one patch check executed"
    assert not any(row["stage"] == "integrity" for row in reply["assessment"]["reasons"])
    return _reading(reply)


def test_candidate_transient_dependency_spanning_both_real_capture_reads_is_undecided(monkeypatch):
    reading = _real_capture(monkeypatch, mode="both-reads")
    assert reading["observed"] == "unconfirmed_failure"
    _undecided(reading)


def test_control_clean_dependency_through_real_capture_decides(monkeypatch):
    reading = _real_capture(monkeypatch, mode="clean")
    assert reading["observed"] == "not_refuted"
    assert reading["consistent_with"] == ["check_stale_or_wrong"]


def test_control_dependency_changed_between_real_capture_reads_is_undecided(monkeypatch):
    _undecided(_real_capture(monkeypatch, mode="second-read"))


def _closing_review(monkeypatch, *, completed):
    args, _, executions, live, reviewed, _ = _restored_race(monkeypatch)
    args["search"] = {"propose": False}
    monkeypatch.setattr(repo_tests, "collect", lambda *a, **kw: {"status": "uncertain", "reason": "synthetic"})
    if not completed:
        # The actual _closing returns this when there is not time for a final snapshot.
        monkeypatch.setattr(patch_review, "_closing", lambda *a, **kw: ({}, [], None))
    reply = patch_review.review_patch(**args)
    assert executions and live == reviewed
    assert not any(row["stage"] == "integrity" for row in reply["assessment"]["reasons"])
    return reply


def test_candidate_missing_closing_snapshot_cannot_decide_reading(monkeypatch):
    reply = _closing_review(monkeypatch, completed=False)
    assert any(row["code"] == patch_review.CLOSING_NOT_FINISHED for row in reply["assessment"]["reasons"])
    _undecided(_reading(reply))


def test_control_completed_closing_snapshot_allows_reading(monkeypatch):
    reply = _closing_review(monkeypatch, completed=True)
    assert not any(row["code"] == patch_review.CLOSING_NOT_FINISHED for row in reply["assessment"]["reasons"])
    assert _reading(reply)["consistent_with"] == ["check_stale_or_wrong"]


def _overlay_review(monkeypatch, *, replaced):
    args, _, _, _, reviewed, sha = _restored_race(monkeypatch)
    args["search"] = {"propose": False}
    copied, executions = {}, []
    root = Path(args["repo"])
    own_source = args["proposed_checks"][0]["source"]
    other_source = "def test_sum():\n    assert False\n"
    monkeypatch.setattr(repo_tests, "collect", lambda *a, **kw: {"status": "uncertain", "reason": "synthetic"})

    @contextmanager
    def copy_tree(*a, **kw):
        copied.clear()
        copied.update(reviewed)
        for rel, text in kw["before"].items():
            assert text == own_source
            copied[rel] = sha(other_source if replaced else text)
        yield root / "synthetic-copy"

    def execute(copy_root, nodes, **kw):
        assert not kw.get("collect_only")
        [node] = nodes
        placed = node.partition("::")[0]
        executions.append(copied[placed])
        # Simulate the collected test's actual bytes, not the caller's source.
        return (result(failed=[node], digest=digest(copied)) if copied[placed] == sha(other_source)
                else result([node], digest=digest(copied)))

    monkeypatch.setattr(repo_tests, "repository_copy", copy_tree)
    monkeypatch.setattr(repo_tests, "_copy_snapshot", lambda *a, **kw: dict(copied))
    monkeypatch.setattr(repo_tests, "_run", execute)
    reply = patch_review.review_patch(**args)
    assert executions == [sha(other_source if replaced else own_source)]
    assert copied["calc.py"] == reviewed["calc.py"], "control: repository dependency bytes match"
    assert not any(row["stage"] == "integrity" for row in reply["assessment"]["reasons"])
    return _reading(reply)


def test_candidate_replaced_proposed_test_bytes_cannot_decide_own_reading(monkeypatch):
    reading = _overlay_review(monkeypatch, replaced=True)
    assert reading["observed"] == "unconfirmed_failure"
    _undecided(reading)


def test_control_original_proposed_test_bytes_decide_own_reading(monkeypatch):
    reading = _overlay_review(monkeypatch, replaced=False)
    assert reading["observed"] == "not_refuted"
    assert reading["consistent_with"] == ["check_stale_or_wrong"]


def test_control_run_starting_on_other_bytes_cannot_decide(monkeypatch):
    args, _, _, _, _, _ = _restored_race(monkeypatch)
    args["search"] = {"propose": False}
    monkeypatch.setattr(repo_tests, "collect", lambda *a, **kw: {"status": "uncertain", "reason": "synthetic"})
    execute = repo_tests._run

    def different_start(*a, **kw):
        return {**execute(*a, **kw), "source_before": "f" * 64}

    monkeypatch.setattr(repo_tests, "_run", different_start)
    reading = _reading(patch_review.review_patch(**args))
    assert reading["observed"] == "not_refuted"
    _undecided(reading)


def test_control_two_checks_are_associated_by_final_adapter(monkeypatch):
    from tests.harness.test_discriminate import _attributed_stage

    args, _, _, _, _, _ = _restored_race(monkeypatch)
    args["search"] = {"propose": False}
    monkeypatch.setattr(repo_tests, "collect", lambda *a, **kw: {"status": "uncertain", "reason": "synthetic"})
    first = args["proposed_checks"][0]
    other_source = "def test_other():\n    assert True\n"
    args["proposed_checks"].append({**copy.deepcopy(first), "id": "other", "file": "tests/test_other.py",
                                    "source": other_source})
    stage = _attributed_stage(monkeypatch, {
        first["source"]: {"patch": "failed", "base": "passed"},
        other_source: {"patch": "passed", "base": "passed"}})
    reply = patch_review.review_patch(**args)
    assert len(stage.calls) == 4
    assert [row["observed"] for row in reply["assessment"]["explanations"]] == [
        "unconfirmed_failure", "not_refuted"]
    assert [row["consistent_with"] for row in reply["assessment"]["explanations"]] == [
        ["patch_wrong_for_case"], ["check_stale_or_wrong"]]

# LEAD NOTE 2026-12-03: ruling DD2-1R (known limit, replacing DD2-1): a tracked file outside the change that is edited before both of G6's capture reads and restored before the closing snapshot gives the same digests as a clean one, and neither snapshot holds it, so G6 cannot tell them apart; a diagnosis reading may then be decided on those bytes. Readings are advisory (consistent with, never a cause); the assessment outcome is unaffected. Binding to git's own objects is after 1.0.
# Each node below fails on purpose at this commit and is held strict, so it fails the run the moment it
# starts passing; the lead removes it then. Nothing else in this file is changed.
import pytest as _lead_pytest

_LEAD_KNOWN = {
    'test_candidate_transient_dependency_spanning_both_real_capture_reads_is_undecided': "ruling DD2-1R (known limit, replacing DD2-1): a tracked file outside the change that is edited before both of G6's capture reads and restored before the closing snapshot gives the same digests as a clean one, and neither snapshot holds it, so G6 cannot tell them apart; a diagnosis reading may then be decided on those bytes. Readings are advisory (consistent with, never a cause); the assessment outcome is unaffected. Binding to git's own objects is after 1.0.",
}


@_lead_pytest.fixture(autouse=True)
def _lead_known_until_repaired(request):
    reason = _LEAD_KNOWN.get(request.node.name)
    if reason:
        request.applymarker(_lead_pytest.mark.xfail(strict=True, reason=reason))
