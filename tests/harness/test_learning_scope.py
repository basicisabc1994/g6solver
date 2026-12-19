# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Learning scope (1.0 wave 3, part W3b): what one home's history may reach, and what may enter it.

A scope is an opaque identity of the home, or the custodian's own binding. An earlier repository's rows are read only
through a ``ScopeManifest`` the trusted bootstrap builds in Python; no tool, hook or model field supplies one. Same
stand-ins as ``test_learning_intake``; no model is called."""
from __future__ import annotations

import inspect

import pytest

from g6.core.ledger import ChainLedger, digest
from g6.distill.intake import EventContext, FailureIntake
from g6.distill.ledger import failure_writer
from g6.distill.records import Evidence, FailureRecord
from g6.harness import outcome_history as h
from g6.harness import patch_review
from g6.harness import review_memory as rm
from g6.harness import session_frame as sf
from tests.harness.test_learning_intake import BUG, OTHER, SCALE, check, rig  # noqa: F401


def head(repository):
    return ChainLedger(h.store_path(repository)).entries()[-1]["entry_sha256"]


@pytest.fixture
def carried(rig):
    """A reproduction retained in the first repository, and a second repository of the same layout."""
    rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale")])
    [row] = rig.rows()
    later = rig.repository("later", {"calc.py": BUG, "other.py": OTHER})
    return SimpleRig(rig, row, later)


class SimpleRig:
    def __init__(self, rig, row, later):
        self.rig, self.row, self.later = rig, row, later
        self.source, self.target = row["repository_id"], h.repository_id(later)

    def manifest(self, scope=None, at=None):
        return h.ScopeManifest(scope or rm.scope_id(), ((self.source, at or head(self.source)),))


def test_history_does_not_widen_to_another_repository_by_itself(carried):
    """W3 test 9. With no custodian manifest a new repository starts cold, whatever the home already holds."""
    rig = carried.rig
    assert carried.source != carried.target
    done = rig.review(repo=carried.later)
    assert list(done.retained) == [] and done.retained.candidates == [] and done.search is None
    assert h.read(carried.later).rows == ()
    assert h._admitted(carried.row, carried.target) is False   # the current repository id is never substituted


def test_a_custodian_manifest_carries_rows_of_its_own_scope_only(carried):
    """W3 test 9. The row is admitted against ITS repository and receipts, inside the manifest's scope and head."""
    rig = carried.rig
    assert [digest(r) for r in h.read(carried.later, scope_manifest=carried.manifest()).rows] == [digest(carried.row)]

    assert h.read(carried.later, scope_manifest=carried.manifest(scope="e" * 64)).rows == ()   # another scope
    stale = h.read(carried.later, scope_manifest=carried.manifest(at="d" * 64))                # not the recorded head
    assert stale.rows == () and stale.rejected == 1
    assert h.read(carried.later, scope_manifest={"scope_id": rm.scope_id()}).rows == ()        # not the trusted type

    legacy = {key: value for key, value in carried.row.items() if key != "custody"}   # authentic, with no scope
    ChainLedger(h.store_path(carried.source)).append(h.KIND, digest(legacy), legacy)
    assert digest(legacy) in {digest(r) for r in h.read(rig.repo).rows}
    assert [digest(r) for r in h.read(carried.later, scope_manifest=carried.manifest()).rows] == [digest(carried.row)]


def test_a_carried_check_is_rerun_here_and_recorded_as_this_repository_s_own(carried):
    rig = carried.rig
    frame = rig.session("d" * 64)
    done = rig.review(repo=carried.later, frame=frame, scope_manifest=carried.manifest())
    [one] = done.retained
    assert one.source == SCALE and done.search.outcomes[0][4] == "counterexample"
    [own] = h.read(carried.later).rows
    assert own["repository_id"] == carried.target and own["custody"]["origin_task_id"] == "d" * 64
    assert own["origin"] == "retained" and "parent_row" not in own["custody"]   # another chain: no parent claimed
    [reused] = rig.of("memory_reused")
    assert reused["origin_task_id"] == "a" * 64 and reused["complete"] is True   # where the check came from
    assert h.read(rig.repo).rows == (carried.row,)   # the source repository's history is unchanged


def test_a_carried_row_is_never_a_symbol_match_and_ranks_after_own_rows_of_its_class(carried):
    rig = carried.rig
    text = "from calc import add\n\n\ndef test_sum():\n    assert add(1, 1) == 3\n"
    rig.outcomes[(text, False)] = "failed"
    rig.review([check("c-sum", "test_sum_kept.py", text, test="test_sum")], repo=carried.later)
    change = rig.change(repo=carried.later)
    with sf.use(rig.frame):
        ranked = rm.rank(h.read(carried.later, scope_manifest=carried.manifest()), change)
        # one class (module overlap), the carried row the more recent: this repository's row is still first
        own = {**{k: v for k, v in carried.row.items() if k != "custody"}, "repository_id": carried.target,
               "check": {**carried.row["check"], "sha256": "e" * 64}}   # another check, of this repository
        level = rm.rank(h.History(carried.target, (own, carried.row)), change)
    assert [(item["row"]["repository_id"], item["match"]) for item in ranked] == [
        (carried.target, "symbol"), (carried.source, "module")]
    assert [(item["row"]["repository_id"], item["match"]) for item in level] == [
        (carried.target, "module"), (carried.source, "module")]


def test_the_scope_is_the_home_s_and_never_the_task_s(rig, tmp_path, monkeypatch):
    """W3 test 8 (store rows). A new home starts with no scope and no history; nothing in it is read from a task."""
    assert rm.scope_id() == "" and rig.home_files() == []
    rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale")])
    first = rm.scope_id()
    with sf.use(rig.session("d" * 64)):
        assert rm.scope_id(create=True) == first   # another task of this home: the same scope
    with rm.use_scope("9" * 64):
        assert rm.scope_id() == "9" * 64           # the custodian's binding, in Python only
    assert rm.scope_id() == first

    monkeypatch.setenv("G6_HOME", str(tmp_path / "fresh"))
    assert rm.scope_id() == "" and h.read(rig.repo).rows == () and rm.round_summary("a" * 64) == ()
    with sf.use(rig.frame):
        assert rm.scope_id(create=True) not in ("", first)


def test_no_tool_or_request_field_reaches_the_scope_manifest():
    """The manifest is a Python-only argument: the review's public signature has no place for one."""
    assert "scope_manifest" not in inspect.signature(patch_review.review_patch).parameters
    assert "scope" not in " ".join(inspect.signature(patch_review.review_patch).parameters)
    assert inspect.signature(rm.retained).parameters["scope_manifest"].kind is inspect.Parameter.KEYWORD_ONLY
    with pytest.raises(ValueError):
        h.ScopeManifest("not-a-digest")
    with pytest.raises(ValueError):
        h.ScopeManifest("a" * 64, (("a" * 64, "b" * 64),) * 51)


@pytest.mark.parametrize("source", ["runner", "person", "k_loop"])
def test_only_an_execution_outcome_with_its_custody_enters_through_execution_intake(rig, source):
    """W3 test 8 (inputs). A reference answer, a report or a label has no outcome row and no custody: no entry."""
    row = FailureRecord(kind="missed_defect", family="check:proposed", source=source, observed_by="independent",
                        case_ref="c" * 64, split="training",
                        evidence=[Evidence(kind="reference", digest="c" * 64, receipt="given")],
                        finding_class="other", met_before=[], g6_commit="g6", observed_at="now",
                        provenance={"custody": {"row": "c" * 64}} if source == "runner" else {})
    context = EventContext(event_id="c" * 64, family="check:proposed", loop="x", round=1, finding_class="other",
                           other="given", g6_commit="g6", observed_at="now")
    with pytest.raises(ValueError, match="outcome-history row and its custody"), failure_writer():
        FailureIntake().execution(row, context)
    assert rig.failures() == []
