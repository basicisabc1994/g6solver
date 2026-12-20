# SPDX-License-Identifier: Apache-2.0
"""Parent-observed custody, first-failure imports and retained comparisons."""
from __future__ import annotations

import importlib.util
import inspect
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from xml.etree import ElementTree as ET

import pytest

from g6.harness import outcome_history as history
from g6.workforce import repo_tests as rt


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def isolated_storage(monkeypatch, tmp_path):
    for name in ("G6_HOME", "CODEX_HOME", "CLAUDE_CONFIG_DIR"):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    monkeypatch.setattr(history, "store_path", lambda repository: tmp_path / "ledgers" / (repository + ".jsonl"))
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, r"C:\nonexistent\g6-no-host.exe")


def _load(relative, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _counts(report, tree, roots, nonce, pid):
    kwargs = {"capture_nonce": nonce}
    if "capture_pid" in inspect.signature(rt._counts).parameters:
        kwargs["capture_pid"] = pid
    return rt._counts(report, tree, roots, **kwargs)


@pytest.mark.parametrize("damage", ["missing", "unbound", "unbound-nonce", "receipt-missing",
                                         "capture-pid", "receipt-pid", "both-pids", "receipt-mismatch",
                                         "missing-context", "incomplete-context", "no-parent", "valid"])
def test_capture_requires_parent_nonce_and_pid(tmp_path, damage):
    report = tmp_path / "junit.xml"
    suite = ET.Element("testsuite")
    case = ET.SubElement(suite, "testcase", classname="", name="test_added.py")
    ET.SubElement(case, "error", message="collection failure").text = (
        "ImportError: cannot import name 'added' from 'calc'")
    ET.ElementTree(suite).write(report, encoding="utf-8")
    (tmp_path / "calc.py").write_text("# owned\n", encoding="utf-8")
    owner = {"nonce": "parent-nonce", "pid": 12345}
    capture = {**owner, "contexts": {"test_added.py": {
        "complete": True, "paths": [str(tmp_path)], "modules": {}}}}
    if damage == "unbound":
        capture.pop("pid")
    if damage == "unbound-nonce":
        capture.pop("nonce")
    if damage == "missing-context":
        capture["contexts"] = {}
    if damage == "incomplete-context":
        capture["contexts"]["test_added.py"]["complete"] = False
    if damage in ("capture-pid", "both-pids"):
        capture["pid"] += 1
    if damage in ("receipt-pid", "both-pids"):
        owner["pid"] += 1
    if damage == "receipt-mismatch":
        owner["nonce"] = "another-run"
    if damage != "receipt-missing":
        Path(str(report) + ".imports-owner.json").write_text(json.dumps(owner), encoding="utf-8")
    if damage != "missing":
        Path(str(report) + ".imports.json").write_text(json.dumps(capture), encoding="utf-8")
    counts = _counts(report, tmp_path, (tmp_path,), "parent-nonce", 12345) if damage != "no-parent" else (
        rt._counts(report, tmp_path, (tmp_path,)))
    assert rt._judge(2, counts, "", []) == ("failed" if damage == "valid" else "collection_error"), counts
    if damage != "valid":
        assert counts.get("import_custody_error"), counts


def test_fixture_has_no_roots_only_authority(tmp_path):
    report = tmp_path / "junit.xml"
    report.write_text('<testsuite><testcase name="test_added.py"><error message="collection failure">'
                      "ImportError: cannot import name 'added' from 'calc'</error></testcase></testsuite>",
                      encoding="utf-8")
    (tmp_path / "calc.py").write_text("# owned\n", encoding="utf-8")
    counts = rt._counts(report, tmp_path, (tmp_path,))
    assert rt._judge(2, counts, "", []) == "collection_error", counts
    assert counts.get("import_custody_error"), counts


def _collect(tree, node, scratch, *, roots=()):
    """Unconfined test adapter; process identity is observed by Popen's parent."""
    scratch.mkdir(parents=True)
    report, counted, loaded = (scratch / name for name in ("junit.xml", "counted.json", "loaded.json"))
    envfile = scratch / "env.json"
    envfile.write_text("{}", encoding="utf-8")
    config = tree / "pytest.ini"
    config.write_text("[pytest]\n", encoding="utf-8")
    entries = [*(str(tree / root) for root in roots), str(tree)]
    nonce = secrets.token_hex(32)
    boot = rt._BOOT.replace("_g6_nonce = " + repr(rt._IMPORT_NONCE), "_g6_nonce = " + repr(nonce), 1)
    bootstrap = scratch / "bootstrap.py"
    bootstrap.write_text(boot, encoding="utf-8")
    process = subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8", str(bootstrap),
        json.dumps(entries), "0", "", "", str(counted), str(envfile), str(loaded), str(rt.LOADED_LIMIT),
        node, "-c", str(config), "--confcutdir", str(tree), "-q", "--junitxml=" + str(report)],
        cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})
    try:
        stdout, stderr = process.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise
    output = stdout + stderr
    assert process.returncode in (0, 1, 2, 4), output
    counts = _counts(report, tree, tuple(Path(p) for p in entries), nonce, process.pid)
    progress = rt._progress(counts or {}, counted)
    inventory, whole = rt._loaded(loaded)
    fields = ("test_outcomes", "collected_ids", "failed_ids", "setup_errors", "omitted_ids",
              "failure_messages", "os_errors", "missing_modules", "not_found_ids", "collection_stopped")
    ran = {key: progress[key] for key in fields}
    if "unresolved_imports" in rt.REPORT_FIELDS:
        ran["unresolved_imports"] = counts.get("unresolved_imports", [])
    ran.update(verdict=rt._judge(process.returncode, progress, output, []), said="", output=output,
        rootdir=rt._root(tree, progress.get("rootdir") or ""), seconds=0.0,
        completed=process.returncode == 0 and progress.get("expected") == progress.get("finished"),
        source_before="d" * 64, python=sys.executable, import_path=list(roots) + ["."],
        loaded_outside=inventory, loaded_complete=whole, loaded_inside=rt._loaded_inside(loaded))
    return ran


@pytest.fixture
def probes(monkeypatch):
    # These imported probes use the reviewer archive's fixed repository identity
    # and permission fixture. Importing its functions does not load conftest.
    monkeypatch.setattr(history, "repository_id", lambda root: "a" * 64)
    monkeypatch.setattr(history, "learning_reason", lambda **kwargs: "")
    monkeypatch.setenv("REVIEW_SNAPSHOT", str(ROOT))
    for folder in ("_review_w3bfur2", "_review_w3bfur3"):
        monkeypatch.syspath_prepend(str(ROOT / "tests" / folder))
    module = _load("tests/_review_w3bfur4/test_review.py", "fu2_repair_probes")
    monkeypatch.setitem(module.paired.__globals__, "collect", _collect)
    return module


@pytest.mark.parametrize("wrapper", ["repository", "plugin"])
def test_first_import_survives_cleanup(probes, monkeypatch, tmp_path, wrapper):
    probes.test_reraised_import_keeps_original_failure_context(monkeypatch, tmp_path, wrapper)


@pytest.mark.parametrize("direction", ["removed", "restored"])
def test_owned_dependency_change(probes, monkeypatch, tmp_path, direction):
    probes.test_owned_dependency_deletion_is_not_an_environment_gap(monkeypatch, tmp_path, direction)


def test_package_relative_finder(probes, monkeypatch, tmp_path):
    probes.test_relative_package_finder_is_not_rebound_after_chdir(monkeypatch, tmp_path)


def test_changed_pid_replacement(probes, monkeypatch, tmp_path):
    probes.test_repository_cannot_authenticate_a_replacement_capture(monkeypatch, tmp_path, "changed-pid")


def test_uncaptured_import_in_chain_fails_closed(probes, monkeypatch, tmp_path):
    trees = {True: tmp_path / "base", False: tmp_path / "patch"}
    for tree in trees.values():
        probes.write(tree / "calc.py", "raise ImportError(\"cannot import name 'added' from 'calc'\") "
                     "from ImportError('never raised, so never captured')\n")
    done, _ = probes.paired(monkeypatch, tmp_path, trees)
    [activity] = done.activities
    assert (activity["result"], len(done.outcomes), len(done.defects)) == ("check_error", 1, 0), activity
    assert "custody" in activity["detail"], activity


@pytest.mark.parametrize("kind,expected", [("owned", "stale"), ("fixed", "not_refuted"),
                                         ("removed-symbol", "counterexample")])
def test_owned_capture_controls(probes, monkeypatch, tmp_path, kind, expected):
    probes.test_legitimate_owned_two_tree_outcomes(monkeypatch, tmp_path, kind, expected)


@pytest.mark.parametrize("case", ["staleness-4", "outcome-history"])
def test_legacy_base_only_comparison(monkeypatch, tmp_path, case):
    if case == "staleness-4":
        from tests.harness.test_learning_w3b_repair2 import test_retained_staleness_keeps_the_lane_base_exceptions
        test_retained_staleness_keeps_the_lane_base_exceptions(monkeypatch, tmp_path, "base_only")
    else:
        from tests.harness.test_outcome_history import (
            test_retained_check_the_base_cannot_collect_still_runs_on_the_patch,
        )
        test_retained_check_the_base_cannot_collect_still_runs_on_the_patch(monkeypatch, True)


def test_runner_retains_popen_identity(monkeypatch, tmp_path):
    from g6.core import component_process as cp
    from types import SimpleNamespace
    observed = {}
    class Child:
        pid = 24680
        returncode = 0
        def wait(self, **kwargs):
            return 0
        def poll(self):
            return self.returncode
    def tree(argv, **kwargs):
        return SimpleNamespace(proc=Child(), kill=lambda **kwargs: None)
    monkeypatch.setattr(cp, "_Tree", tree)
    kwargs = {"launched": observed} if "launched" in inspect.signature(rt._bounded).parameters else {}
    assert rt._bounded(["python"], cwd=tmp_path, env={}, timeout_s=1, log=tmp_path / "out", **kwargs) == 0
    assert observed.get("pid") == 24680


def test_run_threads_launched_pid_to_capture_reader(monkeypatch, tmp_path):
    from tests.harness.test_producer_report_paths import NODE, process
    repo, scratch = process.__wrapped__(tmp_path, monkeypatch)
    observed = {}

    def launch(cmd, **kwargs):
        # Process/OS double only: the runner must pass this parent's observed identity onward.
        kwargs.get("launched", {})["pid"] = 24680
        observed["boot"] = Path(cmd[5]).read_text(encoding="utf-8")
        kwargs["log"].write_text("", encoding="utf-8")
        return 2

    # restated (lead ruling, 0.5.1): R1 also threads the confinement backend and the parent's pid namespace to the
    # capture reader; this double takes them so the pid and nonce threading below is still what is checked.
    def counts(report, tree, roots, records=None, *, capture_nonce=None, capture_pid=None, capture_backend=None,
               capture_parent_namespace=None):
        observed.update(nonce=capture_nonce, pid=capture_pid)
        return None

    monkeypatch.setattr(rt, "_bounded", launch)
    monkeypatch.setattr(rt, "_counts", counts)
    rt._run(repo, [NODE], roots=(), timeout_s=1, network=False, copied=True,
            python=sys.executable, scratch_dir=scratch)
    assert observed["pid"] == 24680
    assert observed["nonce"] and observed["nonce"] != rt._IMPORT_NONCE
    assert "_g6_nonce = " + repr(observed["nonce"]) in observed["boot"]
