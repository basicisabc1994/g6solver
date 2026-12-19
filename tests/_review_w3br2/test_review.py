"""Adversarial W3b repair-2 probes. Production comes only from run.py's named git archive."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
import uuid

import pytest

import g6
from g6.core.ledger import ChainLedger, digest
from g6.harness import outcome_history as h
from g6.harness import review_memory as rm
from g6.harness import verification_search as vs
from g6.workforce import receipt_store, repo_tests


SOURCE = "from calc import added\n\ndef test_added():\n    assert added() == 1\n"
REPOSITORY = "a" * 64


@pytest.fixture
def tmp_path():
    # pytest's TempPathFactory uses mode 0700, denied by this Windows sandbox.
    # An ordinary mkdir keeps the inherited workspace ACL; no permissions are changed.
    path = Path(__file__).parent / "scratch" / ("case-" + uuid.uuid4().hex)
    path.mkdir(parents=True)
    return path


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    assert Path(g6.__file__).resolve().is_relative_to(Path(os.environ["REVIEW_SNAPSHOT"]).resolve())
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("G6_LEARNING", raising=False)
    monkeypatch.setattr(h, "learning_reason", lambda **kw: "")
    monkeypatch.setattr(h, "repository_id", lambda root: REPOSITORY)
    from g6.core import host_models
    monkeypatch.setattr(host_models, "find_program", lambda name: None)


def row():
    return {"schema": h.SCHEMA, "repository_id": REPOSITORY, "classification": "defect_detected",
            "finding": "R", "method": "review", "modules": ["calc.py"],
            "node": "test_added.py::test_added", "check": {"file": "test_added.py", "source": SOURCE,
                "test": "test_added", "sha256": hashlib.sha256(SOURCE.encode()).hexdigest()}}


def history(monkeypatch, tmp_path, rows):
    loaded = h.History(rows=tuple(rows), root=tmp_path)
    monkeypatch.setattr(h, "read", lambda root: loaded)
    return SimpleNamespace(repo=tmp_path, files=["calc.py"], base_commit="b" * 40), loaded


def report(node, kind):
    common = {"verdict": kind, "said": "", "output": "", "rootdir": "", "test_outcomes": {},
              "collected_ids": [], "failed_ids": [], "setup_errors": {}, "omitted_ids": [],
              "completed": False, "seconds": 0.1, "isolation": {"backend": "synthetic-review-fixture"}}
    if kind in {"passed", "failed"}:
        return {**common, "completed": kind == "passed", "collected_ids": [node],
                "test_outcomes": {node: {"setup": "passed", "call": kind, "teardown": "passed"}},
                "failed_ids": [node] if kind == "failed" else [],
                "failure_messages": {node: "AssertionError: returned 0"} if kind == "failed" else {}}
    if kind == "timed_out":
        return {**common, "said": "time limit"}
    if kind == "repository_collection":
        return {**common, "verdict": "failed", "failure_messages": {
            node.partition("::")[0]: "ImportError: cannot import name 'added' from 'calc'"}}
    if kind == "access_error":
        return {**common, "verdict": "collection_error", "failure_messages": {
            node.partition("::")[0]: "PermissionError: access refused"},
                "os_errors": [node.partition("::")[0]]}
    return {**common, "verdict": "collection_error", "failure_messages": {
        node.partition("::")[0]: "ModuleNotFoundError: No module named 'external_dependency'"},
        "missing_modules": ["external_dependency"]}


def run_search(monkeypatch, tmp_path, base, patch, *, elsewhere=""):
    change, _ = history(monkeypatch, tmp_path, [row()])
    checks, origins, skipped, candidates = h._retrieve(change, "R")
    assert len(checks) == 1, (skipped, candidates)
    placed = vs.placements(tmp_path, checks)
    node = vs._node(checks[0], placed[checks[0].id])
    calls = []
    def run(*args, at_base, **kwargs):
        calls.append(at_base)
        return report(node, base if at_base else patch)
    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "_loaded_elsewhere", lambda change, ran: elsewhere)
    done = vs.search(change, checks, placed, deadline=vs._clock() + 60, artifact="d" * 64, origins=origins)
    assert calls == [True, False]
    return done


def test_environment_dependency_failure_is_not_stale(monkeypatch, tmp_path):
    """The same unavailable external dependency on both sides proves no loss of replay applicability."""
    (tmp_path / "calc.py").write_text("import external_dependency\n\ndef added():\n    return 1\n", encoding="utf-8")
    done = run_search(monkeypatch, tmp_path, "collection_error", "collection_error")
    assert done.activities[0]["result"] != "stale", done.activities


def test_untrusted_loading_cannot_turn_two_errors_into_stale(monkeypatch, tmp_path):
    done = run_search(monkeypatch, tmp_path, "collection_error", "collection_error",
                      elsewhere="calc loaded from an installed copy outside the tested tree")
    assert all(run["result"] == "error" for run in done.activities[0]["runs"])
    assert done.activities[0]["result"] == "check_error", done.activities


# LEAD NOTE 2026-12-09 (w3b fu r3, ruling 6): a dependency missing in one tree
# gives check_error for that tree; was fails_on_base_too and counterexample.
@pytest.mark.parametrize("base,patch,expected", [
    ("collection_error", "failed", "check_error"),
    ("passed", "collection_error", "check_error"),
    ("timed_out", "collection_error", "check_error"),
    ("collection_error", "timed_out", "check_error"),
    ("access_error", "access_error", "check_error"),
])
def test_one_side_or_timeout_never_claims_stale(monkeypatch, tmp_path, base, patch, expected):
    done = run_search(monkeypatch, tmp_path, base, patch)
    assert done.activities[0]["result"] == expected, done.activities
    assert len(done.outcomes) == 1


@pytest.mark.parametrize("shape", ["source_missing", "source_null", "source_number", "source_empty",
    "check_missing", "check_null", "check_list", "file_missing", "sha_missing", "parent_source_missing"])
def test_synthetic_history_shape_never_crashes(monkeypatch, tmp_path, shape):
    """The repair-2 synthetic History provider seam, including less complete source-less legacy rows."""
    value = row()
    rows = [value]
    if shape == "source_missing":
        del value["check"]["source"]
    elif shape == "source_null":
        value["check"]["source"] = None
    elif shape == "source_number":
        value["check"]["source"] = 42
    elif shape == "source_empty":
        value["check"]["source"] = ""
    elif shape == "check_missing":
        del value["check"]
    elif shape == "check_null":
        value["check"] = None
    elif shape == "check_list":
        value["check"] = ["not a check"]
    elif shape == "file_missing":
        del value["check"]["source"]
        del value["check"]["file"]
    elif shape == "sha_missing":
        del value["check"]["source"]
        del value["check"]["sha256"]
    elif shape == "parent_source_missing":
        parent = deepcopy(value)
        del parent["check"]["source"]
        value["custody"] = {"parent_row": digest(parent)}
        rows = [parent, value]
    change, loaded = history(monkeypatch, tmp_path, rows)
    loaded.retained
    rm.rank(loaded, change)
    checks, origins, skipped, candidates = h._retrieve(change, "R")
    if shape != "parent_source_missing":
        assert checks == [] and origins == {}
        # An invalid row without even an identity can be rejected before candidate formation.
        assert not candidates or all(c["admitted"] is False for c in candidates)


@pytest.mark.parametrize("custody", ["legacy", ["legacy"], 1])
def test_receipt_admitted_nonobject_custody_never_crashes(monkeypatch, tmp_path, custody):
    """Use real receipt and outcome ledgers; unlike the synthetic seam this passes the production reader."""
    value = row()
    value["custody"] = custody
    bind_receipt(value)
    h._record(tmp_path, value)
    loaded = h.read(tmp_path)
    assert loaded.rows == (value,)
    change = SimpleNamespace(repo=tmp_path, files=["calc.py"], base_commit="b" * 40)
    assert len(rm.rank(loaded, change)) == 1
    checks, origins, skipped = h.retained_checks(change, "R")
    # LEAD NOTE 2026-12-09 (w3b fu, ruling 2): custody that is not an object is read as no custody,
    # so the row is skipped with a reason that names custody, not retained.
    assert checks == [] and skipped and skipped[0]["result"] == "skipped", skipped
    assert "custody" in skipped[0]["reason"], skipped


def bind_receipt(value):
    artifact = "d" * 64
    body = {"schema": receipt_store.SCHEMA, "repository_id": REPOSITORY,
            "source_before": artifact, "source_after": artifact,
            "check_digests": {"test_added.py": value["check"]["sha256"]},
            "tests": {"requested": [value["node"]], "collected": [value["node"]]},
            "readings": {value["node"]: {"result": "failed", "collection": False}},
            "test_outcomes": {value["node"]: {"setup": "passed", "call": "failed", "teardown": "passed"}},
            "result": {"verdict": "failed", "completed": False, "degraded": False,
                       "failed_ids": [value["node"]]}}
    value.update(receipt=receipt_store._record(body), artifact_digest=artifact, source_after=artifact)
    assert h._admitted(value, REPOSITORY)


def append_row(value):
    path = h.store_path(REPOSITORY)
    path.parent.mkdir(parents=True, exist_ok=True)
    ChainLedger(path).append(h.KIND, digest(value), value)


def put_row(value):
    bind_receipt(value)
    append_row(value)


@pytest.mark.parametrize("shape", ["source_missing", "source_null", "source_number", "check_missing",
                                 "check_null", "check_list", "file_missing", "sha_missing"])
def test_stored_invalid_check_shapes_are_rejected_before_retrieval(monkeypatch, tmp_path, shape):
    value = row()
    bind_receipt(value)
    if shape == "source_missing":
        del value["check"]["source"]
    elif shape == "source_null":
        value["check"]["source"] = None
    elif shape == "source_number":
        value["check"]["source"] = 42
    elif shape == "check_missing":
        del value["check"]
    elif shape == "check_null":
        value["check"] = None
    elif shape == "check_list":
        value["check"] = ["not a check"]
    elif shape == "file_missing":
        del value["check"]["file"]
    else:
        del value["check"]["sha256"]
    append_row(value)
    loaded = h.read(tmp_path)
    assert loaded.rows == () and loaded.rejected == 1
    change = SimpleNamespace(repo=tmp_path, files=["calc.py"], base_commit="b" * 40)
    assert rm.rank(loaded, change) == []
    assert h._retrieve(change, "R") == ([], {}, [], [])


def test_empty_source_row_is_safe_and_named(monkeypatch, tmp_path):
    value = row()
    value["check"]["source"] = ""
    put_row(value)
    change = SimpleNamespace(repo=tmp_path, files=["calc.py"], base_commit="b" * 40)
    checks, origins, skipped = h.retained_checks(change, "R")
    assert checks == [] and origins == {}
    assert skipped[0]["result"] == "skipped" and "source" in skipped[0]["reason"]


@pytest.mark.parametrize("removed", ["symbol", "module"])
@pytest.mark.parametrize("replay", [False, True])
def test_guard_removal_is_ranked_rerun_and_named_even_after_replay(monkeypatch, tmp_path, removed, replay):
    module = tmp_path / "calc.py"
    module.write_text("def added():\n    return 1\n", encoding="utf-8")
    first = row()
    symbols, features = rm.referenced(tmp_path, REPOSITORY, first["modules"], SOURCE)
    assert [one["qualname"] for one in symbols] == ["added"]
    first["custody"] = {"symbols": symbols, "structure": features}
    put_row(first)
    if replay:
        second = deepcopy(first)
        second.update(origin="retained", custody={"symbols": [], "parent_row": digest(first)})
        append_row(second)
    if removed == "module":
        module.unlink()
    else:
        module.write_text("def replacement():\n    return 1\n", encoding="utf-8")
    change = SimpleNamespace(repo=tmp_path, files=["unrelated.py"], base_commit="b" * 40)
    ranked = rm.rank(h.read(tmp_path), change)
    assert len(ranked) == 1 and ranked[0]["match"] == "none"
    checks, origins, skipped = h.retained_checks(change, "R")
    assert len(checks) == 1 and not skipped
    assert origins[checks[0].id].about["missing_symbols"] == ["calc.py::added"]
    node = vs._node(checks[0], vs.placement(checks[0]))
    calls = []
    def run(*args, at_base, **kwargs):
        calls.append(at_base)
        return report(node, "passed" if at_base else "failed")
    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "_loaded_elsewhere", lambda change, ran: "")
    done = vs.search(change, checks, vs.placements(tmp_path, checks), deadline=vs._clock() + 60,
                     artifact="d" * 64, origins=origins)
    assert calls == [True, False] and done.activities[0]["result"] == "counterexample"
    assert done.activities[0]["missing_symbols"] == ["calc.py::added"]


def test_missing_legacy_exercised_module_is_named(monkeypatch, tmp_path):
    """A pre-custody row can name an exercised module without any guarded-symbol metadata."""
    value = row()
    value["check"]["source"] = (
        "def test_added():\n"
        "    try:\n        from calc import added\n"
        "    except ImportError:\n        raise AssertionError('guarded implementation is absent') from None\n"
        "    assert added() == 1\n")
    value["check"]["sha256"] = hashlib.sha256(value["check"]["source"].encode()).hexdigest()
    put_row(value)
    change = SimpleNamespace(repo=tmp_path, files=["unrelated.py"], base_commit="b" * 40)
    checks, origins, skipped = h.retained_checks(change, "R")
    assert len(checks) == 1 and not skipped
    node = vs._node(checks[0], vs.placement(checks[0]))
    def run(*args, at_base, **kwargs):
        ran = report(node, "passed" if at_base else "failed")
        if not at_base:
            ran["failure_messages"] = {node: "AssertionError: guarded implementation is absent"}
        return ran
    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "_loaded_elsewhere", lambda change, ran: "")
    done = vs.search(change, checks, vs.placements(tmp_path, checks), deadline=vs._clock() + 60,
                     artifact="d" * 64, origins=origins)
    assert done.activities[0]["result"] == "counterexample"
    # Source, row and module list are private; the user-visible activity must name the absent module.
    assert "calc.py" in json.dumps(done.activities[0]), done.activities


def test_stale_from_two_repository_collection_errors_appends_no_outcome(monkeypatch, tmp_path):
    done = run_search(monkeypatch, tmp_path, "repository_collection", "repository_collection")
    assert done.activities[0]["result"] == "stale"
    assert done.outcomes == [] and done.defects == []


@pytest.mark.parametrize("bad", ["bytes", "placement", "original_file_after_replay"])
def test_preflight_staleness_keeps_its_specific_reasons(monkeypatch, tmp_path, bad):
    first = row()
    if bad == "bytes":
        first["check"]["source"] = SOURCE + "#" * (64 * 1024)
        first["check"]["sha256"] = hashlib.sha256(first["check"]["source"].encode()).hexdigest()
    elif bad == "placement":
        first["check"]["file"] = "blocked/test_added.py"
        (tmp_path / "blocked").write_text("not a directory", encoding="utf-8")
    else:
        first["origin"] = "stated"
    rows = [first]
    if bad == "original_file_after_replay":
        second = deepcopy(first)
        second.update(origin="retained", custody={"parent_row": digest(first)})
        rows.append(second)
    change, _ = history(monkeypatch, tmp_path, rows)
    checks, origins, skipped, candidates = h._retrieve(change, "R")
    assert checks == [] and origins == {}
    assert skipped[0]["result"] == "stale", skipped
    assert candidates[0]["reason"] == "stale" and candidates[0]["admitted"] is False
    assert skipped[0]["reason"] == ("test file gone: test_added.py" if bad == "original_file_after_replay"
                                    else "retained bytes or placement no longer apply")


def test_replay_with_rejected_source_less_parent_is_safe(monkeypatch, tmp_path):
    parent = row()
    bind_receipt(parent)
    del parent["check"]["source"]
    append_row(parent)
    replay = row()
    replay.update(origin="retained", custody={"parent_row": digest(parent)})
    put_row(replay)
    loaded = h.read(tmp_path)
    assert loaded.rows == (replay,) and loaded.rejected == 1
    change = SimpleNamespace(repo=tmp_path, files=[], base_commit="b" * 40)
    assert len(loaded.retained) == 1
    assert len(rm.rank(loaded, change)) == 1
    assert len(h.retained_checks(change, "R")[0]) == 1
