"""Review 3 adversarial checks. Load production only through run.py's named git archive.

All runner reports are local fakes; receipt admission, outcome chains, ranking,
retrieval, search classification and learning-row writes are production code.
No external agent, model, network or confined subprocess is invoked.
"""
from __future__ import annotations

from contextlib import nullcontext
import hashlib
import os
from pathlib import Path
from types import SimpleNamespace
import uuid

import pytest

import g6
from g6.core.git_name import shown_name
from g6.core.ledger import ChainLedger, digest
from g6.harness import outcome_history as h
from g6.harness import review_memory as rm
from g6.harness import verification_search as vs
from g6.workforce import receipt_store, repo_tests


SOURCE = "from calc import added\n\ndef test_added():\n    assert added() == 1\n"
REPOSITORY = "a" * 64


@pytest.fixture
def tmp_path():
    # Plain mkdir inherits workspace ACLs; avoid pytest's restricted-mode tempdir.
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


def row(**fields):
    return {"schema": h.SCHEMA, "repository_id": REPOSITORY, "classification": "defect_detected",
            "finding": "R", "method": "review", "modules": ["calc.py"],
            "node": "test_added.py::test_added", "check": {"file": "test_added.py", "source": SOURCE,
                "test": "test_added", "sha256": hashlib.sha256(SOURCE.encode()).hexdigest()}, **fields}


def store(root, value):
    """Store real receipts and rows; prove the production reader accepts the shape."""
    artifact = "d" * 64
    body = {"schema": receipt_store.SCHEMA, "repository_id": REPOSITORY,
            "source_before": artifact, "source_after": artifact,
            "check_digests": {value["check"]["file"]: value["check"]["sha256"]},
            "tests": {"requested": [value["node"]], "collected": [value["node"]]},
            "readings": {value["node"]: {"result": "failed", "collection": False}},
            "test_outcomes": {value["node"]: {"setup": "passed", "call": "failed", "teardown": "passed"}},
            "result": {"verdict": "failed", "completed": False, "degraded": False,
                       "failed_ids": [value["node"]]}}
    value.update(receipt=receipt_store._record(body), artifact_digest=artifact, source_after=artifact)
    assert h._admitted(value, REPOSITORY)
    # Append unchanged: _record auto-parents same-check rows, inappropriate for malformed-parent fixtures.
    path = h.store_path(REPOSITORY)
    path.parent.mkdir(parents=True, exist_ok=True)
    ChainLedger(path).append(h.KIND, digest(value), value)
    assert value in h.read(root).rows
    return value


def change(root, files=("calc.py",)):
    return SimpleNamespace(repo=root, files=list(files), base_commit="b" * 40)


def report(node, kind):
    common = {"verdict": kind, "said": "", "output": "", "rootdir": "", "test_outcomes": {},
              "collected_ids": [], "failed_ids": [], "setup_errors": {}, "omitted_ids": [],
              "completed": False, "seconds": 0.1, "isolation": {"backend": "review-3-fixture"}}
    if kind in {"passed", "failed"}:
        return {**common, "completed": kind == "passed", "collected_ids": [node],
                "test_outcomes": {node: {"setup": "passed", "call": kind, "teardown": "passed"}},
                "failed_ids": [node] if kind == "failed" else [],
                "failure_messages": {node: "AssertionError: returned 0"} if kind == "failed" else {}}
    if kind in {"repository", "environment", "access", "guarded"}:
        message = ("ModuleNotFoundError: No module named external_dependency" if kind == "environment" else
                   "PermissionError: refused" if kind == "access" else
                   "ImportError: cannot import name added from calc")
        return {**common, "verdict": "collection_error" if kind == "environment" else "failed",
                "failure_messages": {node.partition("::")[0]: message},
                **({"os_errors": [node.partition("::")[0]]} if kind == "access" else {}),
                **({"missing_modules": ["external_dependency"]} if kind == "environment" else {})}
    if kind == "missing_selector":
        return {**common, "verdict": "collection_error", "not_found_ids": [node],
                "said": "not found: " + node}
    return {**common, "said": "time limit" if kind == "timed_out" else "not run"}


def search(monkeypatch, root, value, base, patch):
    store(root, value)
    changed = change(root)
    checks, origins, skipped = h.retained_checks(changed, "R")
    assert len(checks) == 1 and not skipped, skipped
    placed = vs.placements(root, checks)
    node = vs._node(checks[0], placed[checks[0].id])
    calls = []

    def run(*args, at_base, **kwargs):
        kind = base if at_base else patch
        ran = report(node, kind)
        assert repo_tests.read_report(ran).valid, ran
        artifact = digest(["review-3-run", at_base, kind])
        ran["source_before"] = artifact
        binding = repo_tests._learning_binding(ran, [node], repository=REPOSITORY,
                    check_digests={node.partition("::")[0]: checks[0].source and
                                   hashlib.sha256(checks[0].source.encode()).hexdigest()})
        ran["receipt"] = receipt_store._record({"schema": receipt_store.SCHEMA,
            "source_before": artifact, "source_after": artifact,
            "tests": {"requested": [node], "collected": ran["collected_ids"]},
            "result": dict(ran), **binding})
        calls.append(at_base)
        return ran

    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "_loaded_elsewhere", lambda c, ran:
                        "calc loaded outside the tested tree" if
                        (base if len(calls) == 1 else patch) == "guarded" else "")
    done = vs.search(changed, checks, placed, deadline=vs._clock() + 60, artifact="d" * 64, origins=origins)
    assert calls == [True, False]
    return done


KINDS = ["repository", "environment", "access", "guarded", "timed_out", "not_run"]


@pytest.mark.parametrize("base", KINDS)
@pytest.mark.parametrize("patch", KINDS)
def test_failure_pair_staleness_and_outcome_authority(monkeypatch, tmp_path, base, patch):
    done = search(monkeypatch, tmp_path, row(), base, patch)
    [activity] = done.activities
    stale = base == patch == "repository"
    assert activity["result"] == ("stale" if stale else "check_error"), activity
    assert done.defects == []
    if stale:
        assert done.outcomes == []
    else:
        assert len(done.outcomes) == 1 and done.outcomes[0][4] == "check_error"
        assert any(run["detail"] for run in activity["runs"])
    # Exercise the real downstream row writer as the review does. Unknown runs
    # must not append pass/failure claims, nor create another retained defect.
    before = h.read(tmp_path).rows
    for check, node, patch_run, base_run, classification, origin, differs in done.outcomes:
        h.record_check(change(tmp_path), check, node, patch_run, base_run, classification,
                       origin=origin, refuted_by_difference=differs)
    after = h.read(tmp_path)
    appended = [value for value in after.rows if value not in before]
    assert all(value["classification"] == "check_error" for value in appended), appended
    assert after.retained == tuple(value for value in before if value["classification"] in h.REPRODUCED)
    if base == patch == "environment":
        assert len(appended) == 1, "a receipt-backed check_error can be stored, without claiming pass or defect"


@pytest.mark.parametrize("symbols", [None, 1, False], ids=["null", "number", "boolean"])
def test_admitted_noniterable_symbols_does_not_crash_ranking(tmp_path, symbols):
    store(tmp_path, row(custody={"symbols": symbols}))
    ranked = rm.rank(h.read(tmp_path), change(tmp_path))
    assert len(ranked) == 1


def test_bad_symbols_fallback_still_names_missing_legacy_module(monkeypatch, tmp_path):
    done = search(monkeypatch, tmp_path, row(custody={"symbols": None}), "passed", "failed")
    [activity] = done.activities
    assert activity["result"] == "counterexample"
    assert "calc.py" in activity.get("reason", ""), activity


@pytest.mark.parametrize("parent", [None, "missing-parent", 1, [], {}, ["not-a-digest"]],
                         ids=["absent-control", "missing-control", "number-control", "list", "object", "nonempty-list"])
def test_malformed_parent_does_not_discard_after_execution_intake(monkeypatch, tmp_path, parent):
    value = store(tmp_path, row(custody={"parent_row": parent}))
    assert list(h._lineage(value, {digest(value): value})) == [value]
    seen = []
    monkeypatch.setattr(rm, "scope_id", lambda **kw: "s" * 64)
    state = {"invocations": 0, "pending": []}
    monkeypatch.setattr(rm, "_updating", lambda: nullcontext(state))
    monkeypatch.setattr(rm, "_allowed", lambda frame: True)
    monkeypatch.setattr(rm, "_check_events", lambda frame: {})
    monkeypatch.setattr(rm, "intake", lambda value, **kw: (seen.append(value) or ("saved", "e" * 64)))
    monkeypatch.setattr(rm, "_write", lambda *args, **kw: None)
    original_after, errors = rm._after, []

    def capture_error(*args):
        try:
            return original_after(*args)
        except Exception as exc:
            errors.append(exc)
            raise

    monkeypatch.setattr(rm, "_after", capture_error)
    # Receipt authenticates a reproduction from this review; the optional
    # malformed parent must be read as absent, just as _lineage reads it.
    rm.after_execution(SimpleNamespace(), {"change": change(tmp_path), "runs": [{"receipt": value["receipt"]}],
                                           "task": "keep added", "search": None})
    assert seen == [value], ("after_execution silently lost the authenticated defect's intake", errors)


@pytest.mark.parametrize("modules", [None, 1, {}, [None], [["calc.py"]]],
                         ids=["null", "number", "object", "null-item", "list-item"])
def test_real_reader_rejects_invalid_modules(tmp_path, modules):
    value = store(tmp_path, row())
    value = {**value, "modules": modules}
    assert not h._admitted(value, REPOSITORY)
    assert h._rows([{"kind": h.KIND, "id": digest(value), "body": value}], REPOSITORY) == ([], 1)


@pytest.mark.parametrize("custody", [None, 0, [], {}, "", "legacy", ["legacy"]])
def test_nonobject_custody_is_skipped_and_lineage_stops(tmp_path, custody):
    value = store(tmp_path, row(custody=custody))
    assert list(h._lineage(value, {digest(value): value})) == [value]
    assert len(rm.rank(h.read(tmp_path), change(tmp_path))) == 1
    checks, origins, skipped = h.retained_checks(change(tmp_path), "R")
    if isinstance(custody, dict):
        assert len(checks) == 1 and not skipped
    else:
        assert not checks and not origins and "custody" in skipped[0]["reason"]


@pytest.mark.parametrize("module", ["gone.py", "gone\nG6-EVENT.py", 'gone"quote.py', "gone\\slash.py",
                                     "gone\tname.py", "caf\u00e9.py"])
def test_missing_module_reason_uses_git_display_rule(monkeypatch, tmp_path, module):
    done = search(monkeypatch, tmp_path, row(modules=[module]), "passed", "failed")
    [activity] = done.activities
    assert activity["result"] == "counterexample"
    assert "exercised module gone: " + shown_name(module) in activity.get("reason", ""), activity
    assert len(activity["reason"].splitlines()) == 1


def test_both_trees_missing_named_selector_is_stale(monkeypatch, tmp_path):
    done = search(monkeypatch, tmp_path, row(), "missing_selector", "missing_selector")
    assert done.activities[0]["result"] == "stale", done.activities
    assert done.outcomes == [] and done.defects == []


@pytest.mark.parametrize("side", ["base", "patch"])
def test_environment_plus_repository_noncollection_keeps_both_reasons(monkeypatch, tmp_path, side):
    done = search(monkeypatch, tmp_path, row(), "environment" if side == "base" else "repository",
                  "environment" if side == "patch" else "repository")
    assert done.activities[0]["result"] == "check_error"
    assert "external_dependency" in done.activities[0]["detail"]
    assert "cannot import name added" in done.activities[0]["detail"]


@pytest.mark.parametrize("entry", ["budget", "not_run"])
def test_missing_module_named_when_replay_is_not_started(tmp_path, entry):
    store(tmp_path, row())
    changed = change(tmp_path)
    checks, origins, skipped = h.retained_checks(changed, "R")
    assert len(checks) == 1 and not skipped
    placed = vs.placements(tmp_path, checks)
    if entry == "budget":
        done = vs.search(changed, checks, placed, deadline=vs._clock(), artifact="d" * 64, origins=origins)
    else:
        done = vs.not_run(checks, placed, "review budget exhausted", origins=origins)
    [activity] = done.activities
    assert activity["result"] == "skipped"
    assert done.outcomes == []
    assert "exercised module gone: calc.py" in activity["reason"], activity


def test_one_bad_symbols_row_does_not_erase_another_rows_module_reason(monkeypatch, tmp_path):
    store(tmp_path, row(custody={"symbols": None}))
    good = row(modules=["other_gone.py"])
    good["check"] = {**good["check"], "file": "test_other.py"}
    good["node"] = "test_other.py::test_added"
    store(tmp_path, good)
    checks, origins, skipped = h.retained_checks(change(tmp_path), "R")
    assert len(checks) == 2 and not skipped
    good_check = next(one for one in checks if one.file == "test_other.py")
    assert origins[good_check.id].about.get("missing_modules") == ["other_gone.py"], origins[good_check.id].about


def test_missing_selector_on_both_trees_claims_no_outcome(monkeypatch, tmp_path):
    done = search(monkeypatch, tmp_path, row(), "missing_selector", "missing_selector")
    before = h.read(tmp_path).rows
    for check, node, patch_run, base_run, classification, origin, differs in done.outcomes:
        h.record_check(change(tmp_path), check, node, patch_run, base_run, classification,
                       origin=origin, refuted_by_difference=differs)
    appended = [value["classification"] for value in h.read(tmp_path).rows if value not in before]
    assert done.outcomes == [], {"outcomes": [outcome[4] for outcome in done.outcomes], "stored": appended}


# Re-run the repair author's acceptance tests on the selected snapshot with the
# ordinary-mkdir fixture above. These wrappers are regression evidence only.
@pytest.mark.parametrize("failure", ["environment", "untrusted", "untrusted_repository", "repository"])
def test_repair3_regression_failure_ruling(monkeypatch, tmp_path, failure):
    if not (Path(os.environ["REVIEW_SNAPSHOT"]) / "tests/harness/test_learning_w3b_repair3.py").exists():
        pytest.skip("repair 3 regression test absent at this revision")
    from tests.harness.test_learning_w3b_repair3 import test_only_real_noncollection_on_both_trees_is_stale
    test_only_real_noncollection_on_both_trees_is_stale(monkeypatch, tmp_path, failure)


@pytest.mark.parametrize("custody", ["legacy", ["legacy"], 1, None, False, [], ""])
def test_repair3_regression_custody_ruling(monkeypatch, tmp_path, custody):
    if not (Path(os.environ["REVIEW_SNAPSHOT"]) / "tests/harness/test_learning_w3b_repair3.py").exists():
        pytest.skip("repair 3 regression test absent at this revision")
    from tests.harness.test_learning_w3b_repair3 import test_receipt_admitted_nonobject_custody_is_skipped_with_reason
    test_receipt_admitted_nonobject_custody_is_skipped_with_reason(monkeypatch, tmp_path, custody)


def test_repair3_regression_legacy_module_ruling(monkeypatch, tmp_path):
    if not (Path(os.environ["REVIEW_SNAPSHOT"]) / "tests/harness/test_learning_w3b_repair3.py").exists():
        pytest.skip("repair 3 regression test absent at this revision")
    from tests.harness.test_learning_w3b_repair3 import test_missing_legacy_exercised_module_is_named_in_activity_reason
    test_missing_legacy_exercised_module_is_named_in_activity_reason(monkeypatch, tmp_path)


@pytest.mark.parametrize("case", ["bytes", "placement", "original_file", "neither_collects", "base_only"])
def test_repair2_regression_staleness(monkeypatch, tmp_path, case):
    from tests.harness.test_learning_w3b_repair2 import test_retained_staleness_keeps_the_lane_base_exceptions
    try:
        test_retained_staleness_keeps_the_lane_base_exceptions(monkeypatch, tmp_path, case)
    except AssertionError:
        if case == "neither_collects" and (Path(os.environ["REVIEW_SNAPSHOT"]) /
                                          "tests/harness/test_learning_w3b_repair3.py").exists():
            pytest.xfail("repair 2 fixture labels runs collection_error; repair 3 explicitly treats that as outside-code")
        raise


@pytest.mark.parametrize("source_field", [{}, {"source": None}, {"source": 42}], ids=["missing", "null", "number"])
@pytest.mark.parametrize("origin", [None, "stated"], ids=["no-origin", "stated"])
def test_repair2_regression_source_admission(monkeypatch, tmp_path, source_field, origin):
    from tests.harness.test_learning_w3b_repair2 import test_source_less_history_is_not_admitted_and_is_skipped_with_a_reason
    test_source_less_history_is_not_admitted_and_is_skipped_with_a_reason(monkeypatch, tmp_path, source_field, origin)
