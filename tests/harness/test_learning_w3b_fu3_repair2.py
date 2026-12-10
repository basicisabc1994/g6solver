# SPDX-License-Identifier: Apache-2.0
"""Repair 2: released report paths, custody diagnostics and executable bootstraps."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from types import SimpleNamespace

import pytest

from g6.harness import patch_review, verification_search as vs
from g6.workforce import repo_tests as rt
from tests.harness import test_producer_report_paths as producers
from tests.harness.test_report_consumer_parity import assert_parity


@pytest.fixture
def process(tmp_path, monkeypatch):
    return producers.process.__wrapped__(tmp_path, monkeypatch)


@pytest.mark.parametrize("copied", [False, True], ids=["in-place", "copy"])
@pytest.mark.parametrize("kind", ["passed", "failed", "collection_error", "could_not_start", "timed_out"])
def test_released_report_path_parity(process, monkeypatch, copied, kind):
    repo, scratch = process
    monkeypatch.setattr(rt, "_bounded", lambda cmd, **kw: producers.emit(cmd, repo, kind, kw["log"]))
    raw = rt._run(repo, [producers.NODE], roots=(), timeout_s=10, network=False, copied=copied,
                  python=sys.executable, scratch_dir=scratch)
    assert_parity(raw, case=kind)


@pytest.mark.parametrize("kind", ["baseline_failed", "mismatch", "passed", "failed"])
def test_replay_report_path_parity(process, monkeypatch, kind):
    original = rt._run

    def run(*args, **kwargs):
        raw = original(*args, **kwargs)
        assert_parity(raw, case="no_tests_collected" if raw["verdict"] == "no_tests_collected" else "complete")
        return raw

    monkeypatch.setattr(rt, "_run", run)
    producers.test_every_replay_exit_builds_a_schema_report(process, monkeypatch, kind)


@pytest.mark.parametrize("kind,want", [("changed", "changed_tracked_files"), ("copy_timeout", "timed_out")])
def test_snapshot_report_path_parity(process, monkeypatch, kind, want):
    original = rt._run

    def run(*args, **kwargs):
        raw = original(*args, **kwargs)
        assert_parity(raw, case=kind)
        return raw

    monkeypatch.setattr(rt, "_run", run)
    producers.test_post_process_snapshot_exits_keep_the_full_report(process, monkeypatch, kind, want)


def test_hook_records_object_name_without_a_trace_snapshot(tmp_path):
    writer = producers.counted_writer(tmp_path / "counted.json")
    writer.pytest_collection_finish(SimpleNamespace(config=SimpleNamespace(rootpath="", rootdir=""), items=[]))
    error = ModuleNotFoundError("arbitrary display", name="g6_repair2_missing")
    writer.pytest_exception_interact(None, SimpleNamespace(excinfo=SimpleNamespace(value=error)),
                                    SimpleNamespace(nodeid="test_added.py"))
    assert json.loads((tmp_path / "counted.json").read_text(encoding="utf-8"))["missing_modules"] == [error.name]
    assert writer.import_context["test_added.py"]["complete"] is False


def test_capture_lifecycle_keeps_the_released_progress_bytes(tmp_path):
    path = tmp_path / "counted.json"
    writer = producers.counted_writer(path)
    item = SimpleNamespace(nodeid="test_api.py::test_call")
    session = SimpleNamespace(items=[item], exitstatus=0,
                              config=SimpleNamespace(rootpath="", rootdir=""))
    writer.pytest_itemcollected(item)
    writer.pytest_collection_finish(session)
    writer.pytest_sessionfinish(session)
    assert path.read_bytes() == (
        b'{"collected": 1, "deselected": 0, "started": 0, "finished": 0, "failed_ids": [], '
        b'"setup_errors": {}, "test_outcomes": {}, "collected_ids": ["test_api.py::test_call"], '
        b'"omitted_ids": [], "rootdir": "", "messages": {}, "os_errors": [], "missing_modules": [], '
        b'"not_found_ids": [], "collection_stopped": false}'
    )
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert rt.read_report({**raw, "verdict": "incomplete", "said": "", "output": ""}).valid


@pytest.mark.parametrize("collection_only", [False, True], ids=["run", "collection"])
@pytest.mark.parametrize("failure", ["import", "nonimport"])
def test_real_generated_bootstrap_compiles_and_runs(tmp_path, collection_only, failure):
    tree, scratch = tmp_path / "tree", tmp_path / "run"
    tree.mkdir()
    scratch.mkdir()
    source = ("import g6_repair2_missing\n" if failure == "import" else "raise ValueError('ordinary')\n")
    (tree / "test_added.py").write_text(source + "def test_added(): pass\n", encoding="utf-8")
    (tree / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    counted, envfile, loaded, report = (scratch / name for name in ("counted.json", "env.json", "loaded.json", "junit.xml"))
    envfile.write_text("{}", encoding="utf-8")
    nonce = secrets.token_hex(32)
    boot = (rt._COLLECTION_BOOT if collection_only else rt._BOOT).replace(
        "_g6_nonce = " + repr(rt._IMPORT_NONCE), "_g6_nonce = " + repr(nonce), 1)
    compile(boot, "<real-generated-bootstrap>", "exec")
    args = [json.dumps([str(tree)]), "0", "", "", str(counted), str(envfile), str(loaded), str(rt.LOADED_LIMIT)]
    if collection_only:
        args += [str(tree)]
    args += ["test_added.py", "--junitxml=" + str(report), "--basetemp", str(scratch / "pytest-temp")]
    if collection_only:
        args += ["--collect-only"]
    child = subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8", "-c", boot, *args], cwd=tree,
                             env=dict(os.environ), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        stdout, stderr = child.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        child.kill()
        child.communicate()
        raise
    assert child.returncode == 2, stdout + stderr
    envelope = json.loads(Path(str(report) + ".imports.json").read_text(encoding="utf-8"))
    context = envelope["contexts"]["test_added.py"]
    assert context["complete"] is True
    assert context["failure"]["kind"] == ("ModuleNotFoundError" if failure == "import" else "ValueError")
    if failure == "import":
        assert context["failure"]["name"] == "g6_repair2_missing"
        assert context["failure"]["path"] is None
        assert json.loads(counted.read_text(encoding="utf-8"))["missing_modules"] == ["g6_repair2_missing"]
    else:
        counts = rt._counts(report, tree, (tree,), capture_nonce=nonce, capture_pid=child.pid)
        assert not counts.get("import_failure_reason"), counts
        assert rt._judge(2, counts, stdout + stderr, []) == "failed", counts
    if collection_only:
        assert json.loads(Path(str(counted) + ".collection.json").read_text(encoding="utf-8"))["exit"] == 2


def test_valid_parent_nonce_retains_diagnostic_without_text_authority(tmp_path):
    report = tmp_path / "junit.xml"
    report.write_text('<testsuite><testcase name="test_added.py"><error message="collection failure">'
                      "words deliberately carry no exception facts</error></testcase></testsuite>", encoding="utf-8")
    owner = {"nonce": "parent-nonce", "pid": 12345}
    Path(str(report) + ".imports-owner.json").write_text(json.dumps(owner), encoding="utf-8")
    Path(str(report) + ".imports.json").write_text(json.dumps({**owner, "contexts": {
        "test_added.py": {"complete": True, "paths": [str(tmp_path)], "modules": {}}}}), encoding="utf-8")
    counts = rt._counts(report, tmp_path, (tmp_path,), capture_nonce=owner["nonce"], capture_pid=owner["pid"])
    assert rt._judge(2, counts, "", []) == "failed", counts
    assert counts["import_failure_reason"] == "check_error", counts
    assert not counts.get("unresolved_imports"), counts


@pytest.mark.parametrize("mode", ["delete", "forge", "replay", "wrong-nonce", "wrong-pid"])
def test_parent_custody_reason_survives_legacy_projection(tmp_path, mode):
    report, counted = tmp_path / "junit.xml", tmp_path / "counted.json"
    report.write_text('<testsuite><testcase name="test_added.py"><error message="collection failure">'
                      "ModuleNotFoundError: dependency.optional</error></testcase></testsuite>", encoding="utf-8")
    writer = producers.counted_writer(counted)
    writer.pytest_collection_finish(SimpleNamespace(config=SimpleNamespace(rootpath=tmp_path), items=[]))
    writer.pytest_collectreport(SimpleNamespace(nodeid="test_added.py", skipped=False, failed=True,
                                               longrepr="ModuleNotFoundError: dependency.optional"))
    owner = {"nonce": "parent", "pid": 12345}
    Path(str(report) + ".imports-owner.json").write_text(json.dumps(owner), encoding="utf-8")
    envelope = {**owner, "contexts": {}}
    if mode == "forge":
        envelope = {"test_added.py": {"paths": [str(tmp_path)], "modules": {}}}
    elif mode == "replay":
        envelope.update(nonce="earlier-run", pid=99999)
    elif mode == "wrong-nonce":
        envelope["nonce"] = "wrong"
    elif mode == "wrong-pid":
        envelope["pid"] = -1
    if mode != "delete":
        Path(str(report) + ".imports.json").write_text(json.dumps(envelope), encoding="utf-8")
    counts = rt._counts(report, tmp_path, (tmp_path,), capture_nonce="parent", capture_pid=12345)
    progress = rt._progress(counts, counted)
    raw = rt._not_run_report("")
    fields = ("test_outcomes", "collected_ids", "failed_ids", "setup_errors", "omitted_ids",
              "failure_messages", "os_errors", "missing_modules", "not_found_ids", "collection_stopped")
    raw.update({key: progress[key] for key in fields})
    raw.update(verdict=rt._judge(2, progress, "", []), rootdir="", loaded_complete=True, loaded_outside={})
    for projected in (raw, patch_review._confined(raw)):
        found = vs.reading(projected, "test_added.py")
        assert "custody" in found["detail"] and "dependency.optional" in found["detail"], found
        assert vs.classify("preserve", found, found)["result"] == vs.CHECK_ERROR


@pytest.mark.parametrize("sources", [[], ["dependency/optional.py"]], ids=["absent", "present"])
@pytest.mark.parametrize("unresolved", [[], ["dependency.optional"]], ids=["unnamed", "named"])
def test_python_sources_alone_never_owns_a_failure(sources, unresolved):
    # Treating inventory membership (or absence) as owned import evidence would
    # turn this diagnostic into a counterexample without an owned counterpart load.
    raw = rt._not_run_report("")
    raw.update(verdict="collection_error", test_outcomes={}, collected_ids=[],
               failure_messages={"test_added.py": "ModuleNotFoundError: dependency.optional"},
               python_sources=sources, unresolved_imports=unresolved,
               loaded_complete=True, loaded_outside={})
    assert rt.read_report(raw).valid, raw
    base = {"result": "passed", "verdict": "passed", "detail": "one test passed"}
    for projected in (raw, patch_review._confined(raw)):
        found = vs.reading(projected, "test_added.py")
        compared = vs._owned_dependency_change(found, base)
        assert not compared.get("repository_dependency_change"), compared
        assert vs.evidence_class(compared) == vs.CHECK_ERROR
        assert not vs._repository_noncollection(compared)
        assert vs.classify("preserve", found, base)["result"] == vs.CHECK_ERROR


def test_incomplete_progress_keeps_identity_without_body_authority():
    raw = {"verdict": "incomplete", "said": "", "output": "", "rootdir": "",
           "test_outcomes": {}, "collected_ids": ["test_api.py::test_call"],
           "failed_ids": [], "setup_errors": {}, "omitted_ids": [],
           "collected": 1, "deselected": 0, "started": 0, "finished": 0}
    for projected in (raw, patch_review._confined(raw)):
        report = rt.read_report(projected)
        assert report.valid, projected
        assert report.selected("test_api.py::test_call")
        assert report.body_result("test_api.py::test_call") == "unknown"
        assert vs.evidence_class(vs.reading(projected, "test_api.py::test_call")) == vs.CHECK_ERROR
    # The same missing phases cannot authorize a completed pass or a failure.
    for verdict in ("passed", "failed"):
        assert not rt.read_report({**raw, "verdict": verdict}).valid


def test_owned_collection_retirement_requires_structured_root(tmp_path):
    # The accepted stale/untouched replacements preserve an older outcome.
    # This companion also detects rollback of the fu3 structured capture hunk.
    from tests.harness.test_learning_w3b_fu2_repair3 import _launch

    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "helpers.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tree / "test_added.py").write_text(
        "from helpers import missing\n\ndef test_added():\n    pass\n", encoding="utf-8")
    found, _, raw = _launch(tree, tmp_path / "run")
    envelope = json.loads((tmp_path / "run/junit.xml.imports.json").read_text(encoding="utf-8"))
    context = envelope["contexts"]["test_added.py"]
    assert context["raised_kind"] == "ImportError", context
    [root] = context["failures"]
    assert root["complete"] is True
    assert root["failure"]["name"] == "helpers"
    assert "message" not in root["failure"]
    assert rt.read_report(raw).valid, raw
    assert found["result"] == "failed" and found["collection"], found
    assert vs._repository_noncollection(found)
    assert vs.evidence_class(found) == vs.CHECK_ERROR


@pytest.mark.parametrize("binding", ["valid", "mismatched-nonce", "missing-owner", "unreadable-owner"])
def test_legacy_capture_binding_preserves_diagnostic_only(tmp_path, binding):
    # Removing the legacy-only custody exception breaks the valid row; relaxing
    # receipt binding breaks the other rows. Neither route grants owned evidence.
    report = tmp_path / "junit.xml"
    report.write_text('<testsuite><testcase name="test_added.py"><error message="collection failure">'
                      "ImportError: cannot import name 'missing' from 'helpers'</error></testcase></testsuite>",
                      encoding="utf-8")
    owner = {"nonce": "parent-nonce", "pid": 12345}
    receipt = Path(str(report) + ".imports-owner.json")
    if binding == "unreadable-owner":
        receipt.write_bytes(b"\xff")
    elif binding != "missing-owner":
        receipt.write_text(json.dumps(owner), encoding="utf-8")
    envelope = {**owner, "contexts": {
        "test_added.py": {"complete": True, "paths": [str(tmp_path)], "modules": {}}}}
    if binding == "mismatched-nonce":
        envelope["nonce"] = "other-run"
    Path(str(report) + ".imports.json").write_text(json.dumps(envelope), encoding="utf-8")
    counts = rt._counts(report, tmp_path, (tmp_path,), capture_nonce="parent-nonce", capture_pid=12345)
    assert bool(counts.get("import_custody_error")) == (binding != "valid"), counts
    verdict = rt._judge(2, counts, "", [])
    assert verdict == ("failed" if binding == "valid" else "collection_error"), counts
    assert counts["import_failure_reason"] == "check_error", counts
    assert not counts.get("unresolved_imports"), counts
    raw = rt._not_run_report("")
    raw.update(verdict=verdict, rootdir="", test_outcomes={}, collected_ids=[],
               failure_messages={"test_added.py": "collection failure"},
               import_failure_reason=counts["import_failure_reason"],
               loaded_complete=True, loaded_outside={})
    for projected in (raw, patch_review._confined(raw)):
        found = vs.reading(projected, "test_added.py")
        assert found["result"] == "error" and found["reason"] == "check_error", found
        assert vs.evidence_class(found) == vs.CHECK_ERROR
        assert not vs._repository_noncollection(found)
        assert vs.classify("preserve", found, found)["result"] == vs.CHECK_ERROR


def test_legacy_capture_cannot_hide_an_unclassifiable_structured_root(tmp_path):
    # Exempting the whole run because it contains any legacy capture would hide
    # this second, genuinely unclassifiable structured import.
    report = tmp_path / "junit.xml"
    report.write_text('<testsuite><testcase name="test_legacy.py"><error message="collection failure">'
                      'legacy</error></testcase><testcase name="test_unknown.py">'
                      '<error message="collection failure">unknown</error></testcase></testsuite>', encoding="utf-8")
    owner = {"nonce": "parent-nonce", "pid": 12345}
    Path(str(report) + ".imports-owner.json").write_text(json.dumps(owner), encoding="utf-8")
    legacy = {"complete": True, "paths": [str(tmp_path)], "modules": {}}
    unknown = {**legacy, "failure": {"kind": "ImportError", "name": None, "path": None}}
    Path(str(report) + ".imports.json").write_text(json.dumps({**owner, "contexts": {
        "test_legacy.py": legacy, "test_unknown.py": unknown}}), encoding="utf-8")
    counts = rt._counts(report, tmp_path, (tmp_path,), capture_nonce="parent-nonce", capture_pid=12345)
    assert counts.get("import_custody_error"), counts
    assert counts["import_failure_reason"] == "check_error", counts
    assert not counts.get("unresolved_imports"), counts


def test_collection_wrapper_preserves_structured_owned_import_root(tmp_path):
    # Proposed correction of the earlier companion: pytest raises CollectError
    # from the actual ImportError. Collapsing those facts would lose wrapper type.
    from tests.harness.test_learning_w3b_fu2_repair3 import _launch

    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "helpers.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tree / "test_added.py").write_text(
        "from helpers import missing\n\ndef test_added():\n    pass\n", encoding="utf-8")
    found, _, raw = _launch(tree, tmp_path / "run")
    envelope = json.loads((tmp_path / "run/junit.xml.imports.json").read_text(encoding="utf-8"))
    context = envelope["contexts"]["test_added.py"]
    assert context["raised_kind"] == "CollectError", context
    [root] = context["failures"]
    assert root["complete"] is True
    assert root["failure"]["kind"] == "ImportError"
    assert root["failure"]["name"] == "helpers"
    assert "message" not in root["failure"]
    assert rt.read_report(raw).valid, raw
    assert found["result"] == "failed" and found["collection"], found
    assert vs._repository_noncollection(found)
    assert vs.evidence_class(found) == vs.CHECK_ERROR
