# SPDX-License-Identifier: Apache-2.0
"""Follow-up rulings: repository noncollection, optional custody, and skipped replay reasons."""
from __future__ import annotations

from contextlib import nullcontext
import hashlib
from types import SimpleNamespace

import pytest

from g6.core.ledger import ChainLedger, digest
from g6.harness import outcome_history as h
from g6.harness import review_memory as rm
from g6.harness import verification_search as vs
from g6.workforce import receipt_store
from tests.harness.efu2_cases import FAILED, report


SOURCE = "from calc import added\n\ndef test_added():\n    assert added() == 1\n"
REPOSITORY = "a" * 64


def _row(**fields):
    return {"schema": h.SCHEMA, "repository_id": REPOSITORY, "classification": "defect_detected",
            "finding": "R", "method": "review", "modules": ["calc.py"], "node": "test_added.py::test_added",
            "check": {"file": "test_added.py", "source": SOURCE, "test": "test_added",
                      "sha256": hashlib.sha256(SOURCE.encode()).hexdigest()}, **fields}


def _store(root, value):
    """Real admission, without _record replacing the malformed parent under test."""
    artifact = "d" * 64
    body = {"schema": receipt_store.SCHEMA, "repository_id": REPOSITORY,
            "source_before": artifact, "source_after": artifact,
            "check_digests": {value["check"]["file"]: value["check"]["sha256"]},
            "tests": {"requested": [value["node"]], "collected": [value["node"]]},
            "readings": {value["node"]: {"result": "failed", "collection": False}},
            "test_outcomes": {value["node"]: FAILED},
            "result": {"verdict": "failed", "completed": False, "degraded": False,
                       "failed_ids": [value["node"]]}}
    value.update(receipt=receipt_store._record(body), artifact_digest=artifact, source_after=artifact)
    path = h.store_path(REPOSITORY)
    path.parent.mkdir(parents=True, exist_ok=True)
    ChainLedger(path).append(h.KIND, digest(value), value)
    assert value in h.read(root).rows
    return value


@pytest.fixture
def retained_repo(monkeypatch, tmp_path):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setattr(h, "learning_reason", lambda **kw: "")
    monkeypatch.setattr(h, "repository_id", lambda root: REPOSITORY)
    return SimpleNamespace(repo=tmp_path, files=["calc.py"], base_commit="b" * 40)


@pytest.mark.parametrize("failure,expected", [
    ("repository", "stale"), ("legacy_short", "stale"),
    ("missing_package", "check_error"), ("package_import", "check_error"),
    ("guarded", "check_error"), ("access", "check_error"), ("timed_out", "check_error"),
])
def test_two_tree_noncollection_keeps_repository_and_environment_distinct(monkeypatch, retained_repo,
                                                                         failure, expected):
    """Ruling (a): a collection_error label alone cannot make a repository ImportError unknown."""
    change = retained_repo
    (change.repo / "calc.py").write_text("def existing():\n    return 1\n", encoding="utf-8")
    _store(change.repo, _row())
    checks, origins, skipped = h.retained_checks(change, "R")
    assert len(checks) == 1 and not skipped
    placed = vs.placements(change.repo, checks)
    node = vs._node(checks[0], placed[checks[0].id])
    why = {"repository": "ImportError: cannot import name 'added' from 'calc'",
           "legacy_short": "ImportError: cannot import name added",
           "missing_package": "ModuleNotFoundError: No module named 'external_dependency'",
           "package_import": "ImportError: cannot import name 'added' from 'external_dependency'",
           "guarded": "ImportError: cannot import name 'added' from 'calc'",
           "access": "PermissionError: refused", "timed_out": "time limit"}[failure]
    calls = []

    def run(*args, at_base, **kwargs):
        calls.append(at_base)
        return {**report(FAILED), "verdict": "timed_out" if failure == "timed_out" else "collection_error",
                "test_outcomes": {}, "collected_ids": [], "failed_ids": [], "completed": False,
                "failure_messages": {node.partition("::")[0]: why},
                **({"missing_modules": ["external_dependency"]} if failure == "missing_package" else {}),
                **({"os_errors": [node.partition("::")[0]]} if failure == "access" else {})}

    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "_loaded_elsewhere", lambda *args:
                        "calc loaded outside the tested tree" if failure == "guarded" else "")
    done = vs.search(change, checks, placed, deadline=vs._clock() + 60, artifact="d" * 64, origins=origins)
    [activity] = done.activities
    assert calls == [True, False]
    assert activity["result"] == expected, activity
    assert not done.defects
    if expected == "stale":
        assert done.outcomes == []
    else:
        assert len(done.outcomes) == 1 and done.outcomes[0][4] == "check_error"
        assert ("outside the tree" if failure == "guarded" else why) in activity["detail"]


@pytest.mark.parametrize("symbols", [None, 1, False, "legacy", {}, {"module": "calc.py"}, [None, 1, False]],
                         ids=["null", "number", "boolean", "string", "object", "symbol-object", "bad-items"])
def test_bad_symbols_never_erase_another_rows_module_reason(retained_repo, symbols):
    """Ruling (c): malformed optional symbols cannot abort ranking for the whole history."""
    change = retained_repo
    bad = _store(change.repo, _row(custody={"symbols": symbols}))
    good = _row(modules=["other_gone.py"])
    good["check"] = {**good["check"], "file": "test_other.py"}
    good["node"] = "test_other.py::test_added"
    _store(change.repo, good)
    ranked = rm.rank(h.read(change.repo), change)
    bad_ranked = next(item for item in ranked if item["row"] == bad)
    assert bad_ranked["missing_symbols"] == []
    assert bad_ranked["missing_modules"] == ["calc.py"]
    checks, origins, skipped = h.retained_checks(change, "R")
    assert len(checks) == 2 and not skipped
    good_check = next(one for one in checks if one.file == "test_other.py")
    assert origins[good_check.id].about["missing_modules"] == ["other_gone.py"]


@pytest.mark.parametrize("parent", [None, [], {}, ["not-a-digest"], 1, False],
                         ids=["absent-control", "list", "object", "nonempty-list", "number", "boolean"])
def test_malformed_parent_keeps_authenticated_intake(monkeypatch, retained_repo, parent):
    """Ruling (c): unknown parent authority cannot silently drop a current authenticated reproduction."""
    change = retained_repo
    value = _store(change.repo, _row(custody={"parent_row": parent}))
    assert list(h._lineage(value, {digest(value): value})) == [value]
    state = {"invocations": 0, "pending": []}
    captured = []
    monkeypatch.setattr(rm, "scope_id", lambda **kw: "s" * 64)
    monkeypatch.setattr(rm, "_updating", lambda: nullcontext(state))
    monkeypatch.setattr(rm, "_allowed", lambda frame: True)
    monkeypatch.setattr(rm, "_check_events", lambda frame: {})
    monkeypatch.setattr(rm, "intake", lambda row, **kw: (captured.append(row) or ("saved", "e" * 64)))
    monkeypatch.setattr(rm, "_write", lambda *args, **kw: None)
    rm.after_execution(SimpleNamespace(), {"change": change, "runs": [{"receipt": value["receipt"]}],
                                          "task": "keep added", "search": None})
    assert captured == [value], "authenticated reproduction lost before intake"
    assert value["custody"]["parent_row"] == parent


@pytest.mark.parametrize("entry", ["budget", "not_run"])
def test_missing_module_named_even_when_replay_never_starts(retained_repo, entry):
    """Ruling (d): every replay skip reason still names the absent legacy exercised module."""
    change = retained_repo
    _store(change.repo, _row())
    checks, origins, skipped = h.retained_checks(change, "R")
    assert len(checks) == 1 and not skipped
    placed = vs.placements(change.repo, checks)
    if entry == "budget":
        done = vs.search(change, checks, placed, deadline=vs._clock(), artifact="d" * 64, origins=origins)
    else:
        done = vs.not_run(checks, placed, "review budget exhausted", origins=origins)
    [activity] = done.activities
    assert activity["result"] == "skipped" and activity["runs"] == [] and done.outcomes == []
    assert "exercised module gone: calc.py" in activity["reason"]
