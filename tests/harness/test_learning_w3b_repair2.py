# SPDX-License-Identifier: Apache-2.0
"""Repair 2 lead rulings: stale retained checks and source-less history rows."""
from __future__ import annotations

import hashlib
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h
from g6.harness import verification_search as vs
from tests.harness.efu2_cases import FAILED, report


SOURCE = "from calc import added\n\ndef test_added():\n    assert added() == 1\n"


@pytest.mark.parametrize("case", ["bytes", "placement", "original_file", "neither_collects", "base_only"])
def test_retained_staleness_keeps_the_lane_base_exceptions(monkeypatch, tmp_path, case):
    """Ruling 1: invalid replay or two collection failures claim no outcome; base-only failure still runs."""
    source = SOURCE + "#" * (64 * 1024) if case == "bytes" else SOURCE
    file = "blocked/test_added.py" if case == "placement" else "test_added.py"
    row = {"classification": "counterexample", "finding": "R", "modules": [],
           "check": {"file": file, "source": source, "test": "test_added",
                     "sha256": hashlib.sha256(source.encode()).hexdigest()}}
    if case == "original_file":
        row["origin"] = "stated"
    if case == "placement":
        (tmp_path / "blocked").write_text("not a folder\n", encoding="utf-8")
    monkeypatch.setattr(h, "learning_reason", lambda: "")
    monkeypatch.setattr(h, "read", lambda root: h.History(rows=(row,)))
    change = SimpleNamespace(repo=tmp_path, files=[], base_commit="b" * 40)
    checks, origins, skipped, candidates = h._retrieve(change, "R")
    if case in {"bytes", "placement", "original_file"}:
        assert checks == [] and origins == {}
        assert skipped[0]["result"] == "stale", skipped
        assert candidates[0]["admitted"] is False and candidates[0]["reason"] == "stale"
        assert skipped[0]["reason"] == ("test file gone: test_added.py" if case == "original_file" else
                                        "retained bytes or placement no longer apply")
        return

    assert len(checks) == 1 and skipped == []
    [one] = checks
    placed = vs.placements(tmp_path, checks)
    node = vs._node(one, placed[one.id])
    calls = []

    def run(*args, at_base, **kwargs):
        calls.append(at_base)
        if at_base or case == "neither_collects":
            return {**report(FAILED), "verdict": "collection_error", "test_outcomes": {}, "collected_ids": [],
                    "failed_ids": [], "completed": False,
                    "failure_messages": {node.partition("::")[0]: "ImportError: cannot import name added"}}
        return report(FAILED, completed=False, test_outcomes={node: FAILED}, collected_ids=[node], failed_ids=[node],
                      failure_messages={node: "AssertionError: added returned 0"})

    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "_loaded_elsewhere", lambda change, ran: "")
    done = vs.search(change, checks, placed, deadline=vs._clock() + 60, artifact="a" * 64, origins=origins)
    [activity] = done.activities
    assert calls == [True, False]
    assert [run["on"] for run in activity["runs"]] == ["base commit", "patch"]
    if case == "neither_collects":
        # LEAD NOTE 2026-12-09 (w3b fu r1, ruling 1: stale needs import-system evidence): a bare 'cannot import
        # name' on both trees carries no import-system evidence: check_error with its one outcome (was stale).
        assert activity["result"] == "check_error", activity
        assert len(done.outcomes) == 1 and done.outcomes[0][4] == "check_error" and done.defects == []
    else:
        assert activity["result"] == "fails_on_base_too", activity
        assert len(done.outcomes) == 1


@pytest.mark.parametrize("source_field", [{}, {"source": None}, {"source": 42}], ids=["missing", "null", "number"])
@pytest.mark.parametrize("origin", [None, "stated"], ids=["no-origin", "stated"])
def test_source_less_history_is_not_admitted_and_is_skipped_with_a_reason(monkeypatch, tmp_path, source_field, origin):
    """Ruling 2: missing/nontext source is invalid before any stale decision, including a gone original test."""
    row = {"schema": h.SCHEMA, "repository_id": "a" * 64, "classification": "counterexample",
           "finding": "R", "method": "review", "modules": ["gone.py"], "node": "test_added.py::test_added",
           "check": {"file": "test_added.py", "test": "test_added", "sha256": "b" * 64, **source_field}}
    if origin is not None:
        row["origin"] = origin
    assert h._admitted(row, row["repository_id"]) is False
    assert h._rows([{"kind": h.KIND, "id": digest(row), "body": row}], row["repository_id"]) == ([], 1)
    # The public retrieval seam must also tolerate legacy/synthetic rows returned by a history provider.
    monkeypatch.setattr(h, "learning_reason", lambda: "")
    monkeypatch.setattr(h, "read", lambda root: h.History(rows=(row,)))
    checks, origins, skipped, candidates = h._retrieve(SimpleNamespace(repo=tmp_path, files=[]), "R")
    assert checks == [] and origins == {}
    assert skipped[0]["result"] == "skipped", skipped
    assert "source" in skipped[0]["reason"] and "not admitted" in skipped[0]["reason"]
    assert candidates[0]["admitted"] is False and candidates[0]["reason"] == "invalid"
