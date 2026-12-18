# SPDX-License-Identifier: Apache-2.0
"""Bind import custody across a Windows venv launcher, and no further."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

import pytest

from g6.workforce import repo_tests as rt
from tests._review_w3bfur2 import conftest as review_conftest
from tests.harness import test_learning_w3b_fu2_repair1 as prior


@pytest.fixture(autouse=True)
def isolated_storage(monkeypatch, tmp_path):
    prior.isolated_storage.__wrapped__(monkeypatch, tmp_path)
    # The shared probes come from tests/_review_w3bfur2, whose conftest fixture `isolated` (repository identity,
    # learning reason, no host program) does not reach tests/harness; apply it here unchanged.
    monkeypatch.setenv("REVIEW_SNAPSHOT", str(prior.ROOT))
    review_conftest.isolated.__wrapped__(monkeypatch, tmp_path)


@pytest.fixture
def probes(monkeypatch):
    return prior.probes.__wrapped__(monkeypatch)


def _ran(counts, counted, loaded, tree, python, code, output):
    progress = rt._progress(counts or {}, counted)
    inventory, whole = rt._loaded(loaded)
    fields = ("test_outcomes", "collected_ids", "failed_ids", "setup_errors", "omitted_ids",
              "failure_messages", "os_errors", "missing_modules", "not_found_ids", "collection_stopped")
    ran = {key: progress[key] for key in fields}
    ran.update(verdict=rt._judge(code, progress, output, []), said="", output=output,
               rootdir=rt._root(tree, progress.get("rootdir") or ""), seconds=0.0,
               completed=code == 0 and progress.get("expected") == progress.get("finished"),
               source_before="d" * 64, python=str(python), import_path=["."],
               loaded_outside=inventory, loaded_complete=whole, loaded_inside=rt._loaded_inside(loaded),
               unresolved_imports=counts.get("unresolved_imports", []))
    assert rt.read_report(ran).valid, ran
    return ran


def _synthetic_collect(owner, envelope):
    def collect(tree, node, scratch, *, roots=()):
        scratch.mkdir(parents=True)
        report = scratch / "junit.xml"
        # Complete failure-point evidence would place this missing symbol in owned calc.py.
        file = node.partition("::")[0]
        report.write_text('<testsuite><testcase name="' + file + '"><error message="collection failure">'
                          "ImportError: cannot import name 'added' from 'calc'</error></testcase></testsuite>",
                          encoding="utf-8")
        Path(str(report) + ".imports-owner.json").write_text(json.dumps(owner), encoding="utf-8")
        Path(str(report) + ".imports.json").write_text(json.dumps({**envelope, "contexts": {
            file: {"complete": True, "paths": [str(tree)], "modules": {}}}}), encoding="utf-8")
        (scratch / "counted.json").write_text(json.dumps({
            "collected": 0, "deselected": 0, "started": 0, "finished": 0,
            "test_outcomes": {}, "collected_ids": [], "failed_ids": [], "setup_errors": {}, "omitted_ids": [],
            "rootdir": str(tree), "messages": {file: "ImportError: cannot import name 'added' from 'calc'"},
            "os_errors": [], "missing_modules": [], "not_found_ids": [], "collection_stopped": True,
        }), encoding="utf-8")
        (scratch / "loaded.json").write_text(json.dumps({"modules": {}, "inside": {}, "complete": True}),
                                            encoding="utf-8")
        counts = rt._counts(report, tree, (tree,), capture_nonce="this-run", capture_pid=111)
        return _ran(counts, scratch / "counted.json", scratch / "loaded.json", tree,
                    sys.executable, 2, "")
    return collect


def _paired(probes, monkeypatch, tmp_path, collect, *, fixed_base=False):
    trees = {True: tmp_path / "base", False: tmp_path / "patch"}
    for side, tree in trees.items():
        probes.write(tree / "calc.py", "def added():\n    return 1\n" if fixed_base and side else
                     "def existing():\n    return 1\n")
    monkeypatch.setitem(probes.paired.__globals__, "collect", collect)
    return probes.paired(monkeypatch, tmp_path, trees, named=False)


@pytest.mark.parametrize("pid,ppid", [(111, 444), (222, 111)], ids=["direct", "launcher-child"])
def test_agreeing_bound_pair_keeps_owned_result(probes, monkeypatch, tmp_path, pid, ppid):
    owner = dict(nonce="this-run", pid=pid, ppid=ppid)
    done, records = _paired(probes, monkeypatch, tmp_path, _synthetic_collect(owner, owner))
    assert all(ran["verdict"] == "failed" for ran in records.values()), records
    [activity] = done.activities
    assert activity["result"] == "stale", activity
    assert not done.outcomes and not done.defects


@pytest.mark.parametrize("owner", [
    {"pid": 222, "ppid": 222},
    {"pid": 333, "ppid": 222, "gppid": 111},
], ids=["unrelated", "grandparent-only"])
def test_unrelated_or_grandparent_capture_has_no_owned_outcome(probes, monkeypatch, tmp_path, owner):
    owner = {"nonce": "this-run", **owner}
    done, records = _paired(probes, monkeypatch, tmp_path, _synthetic_collect(owner, owner))
    assert all(ran["verdict"] == "collection_error" for ran in records.values()), records
    [activity] = done.activities
    assert activity["result"] == "check_error", activity
    assert not done.defects
    assert all(outcome[4] == "check_error" for outcome in done.outcomes)


@pytest.mark.parametrize("receipt_pair,capture_pair", [
    ((111, 222), (111, 333)),
    ((222, 111), (333, 111)),
    ((222, 111), (222, 333)),
    ((111, 222), (111, None)),
], ids=["direct-ppid", "launcher-pid", "launcher-ppid", "missing-ppid"])
def test_receipt_and_envelope_must_agree_on_pair(probes, monkeypatch, tmp_path, receipt_pair, capture_pair):
    owner = dict(nonce="this-run", pid=receipt_pair[0], ppid=receipt_pair[1])
    envelope = dict(nonce="this-run", pid=capture_pair[0], ppid=capture_pair[1])
    done, records = _paired(probes, monkeypatch, tmp_path, _synthetic_collect(owner, envelope))
    assert all(ran["verdict"] == "collection_error" for ran in records.values()), records
    [activity] = done.activities
    assert activity["result"] == "check_error", activity
    assert not done.defects
    assert all(outcome[4] == "check_error" for outcome in done.outcomes)


@pytest.mark.parametrize("ppid", [None, "111", True, 0, -1, 111.0, [], {}])
@pytest.mark.parametrize("pid,expected", [(111, "stale"), (222, "check_error")])
def test_invalid_parent_pid_only_allows_direct_pid(probes, monkeypatch, tmp_path, ppid, pid, expected):
    owner = dict(nonce="this-run", pid=pid, ppid=ppid)
    done, _ = _paired(probes, monkeypatch, tmp_path, _synthetic_collect(owner, owner))
    [activity] = done.activities
    assert activity["result"] == expected, activity
    assert not done.defects


@pytest.mark.skipif(sys.platform != "win32", reason="Windows venv python.exe launcher regression")
def test_real_windows_venv_launcher_owned_outcome_lands(probes, monkeypatch, tmp_path):
    environment = tmp_path / "venv"
    try:
        creation = subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(environment)],
                                  capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        pytest.skip(f"cannot create test venv: {type(exc).__name__}: {exc}")
    if creation.returncode:
        pytest.skip(f"cannot create test venv (exit {creation.returncode}): {creation.stdout}{creation.stderr}")
    python = environment / "Scripts" / "python.exe"
    # Reuse already installed pytest and its dependencies, without installing or downloading anything.
    (environment / "Lib" / "site-packages" / "g6-test-dependencies.pth").write_text(
        str(Path(pytest.__file__).resolve().parent.parent) + "\n", encoding="utf-8")
    observations = []

    def collect(tree, node, scratch, *, roots=()):
        scratch.mkdir(parents=True)
        report, counted, loaded, envfile, log = (scratch / name for name in (
            "junit.xml", "counted.json", "loaded.json", "env.json", "output.txt"))
        envfile.write_text("{}", encoding="utf-8")
        config = tree / "pytest.ini"
        config.write_text("[pytest]\n", encoding="utf-8")
        nonce = secrets.token_hex(32)
        boot = rt._BOOT.replace("_g6_nonce = " + repr(rt._IMPORT_NONCE), "_g6_nonce = " + repr(nonce), 1)
        # Production bootstrap, argv prefix, owned Popen launch and parent-side pid propagation.
        bootstrap = scratch / "bootstrap.py"
        bootstrap.write_text(boot, encoding="utf-8")
        cmd = [str(python), "-I", "-B", "-X", "utf8", str(bootstrap), json.dumps([str(tree)]),
               "0", "", "", str(counted), str(envfile), str(loaded), str(rt.LOADED_LIMIT),
               node, "-c", str(config), "--confcutdir", str(tree), "-q", "--junitxml=" + str(report)]
        launched = {}
        code = rt._bounded(cmd, cwd=tree, env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
                           timeout_s=30, log=log, launched=launched)
        output = log.read_text(encoding="utf-8")
        assert code in (0, 1, 2, 4), output
        owner = json.loads(Path(str(report) + ".imports-owner.json").read_text(encoding="utf-8"))
        envelope = json.loads(Path(str(report) + ".imports.json").read_text(encoding="utf-8"))
        assert owner["pid"] != launched["pid"], (owner, launched)
        assert owner.get("ppid") == launched["pid"], (owner, launched)
        assert (envelope.get("pid"), envelope.get("ppid")) == (owner["pid"], owner["ppid"])
        counts = rt._counts(report, tree, (tree,), capture_nonce=nonce, capture_pid=launched["pid"])
        observations.append((owner, envelope, counts))
        return _ran(counts, counted, loaded, tree, python, code, output)

    done, records = _paired(probes, monkeypatch, tmp_path, collect, fixed_base=True)
    assert len(observations) == 2
    assert records[True]["verdict"] == "passed", records
    assert records[False]["verdict"] == "failed", records
    [activity] = done.activities
    assert activity["result"] == "counterexample", activity
    assert len(done.outcomes) == len(done.defects) == 1
    assert done.outcomes[0][4] == "counterexample"
