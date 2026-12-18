# SPDX-License-Identifier: Apache-2.0
"""First-failure ownership through the real boot, parent binding and comparison.

LEAD NOTE 2026-12-09 (w3b fu2 r3, ruling 2): PRESERVATION CONTROLS, passing at the base (1b7e06d2) by design:
test_root_failure_matrix[untouched-*] (six), [deleted-importerror-body], [deleted-runtimeerror-body] and
test_root_requires_bound_capture[missing-collection], [foreign-collection]. BASE-UNRUNNABLE, not evidence:
test_root_failure_matrix[environment-bare-body] and [deleted-bare-body] (the base read_report rejects even the
reduced run). test_import_failure_reason_is_reported_and_drives_the_outcome is head-only.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import textwrap

import pytest

from g6.harness import verification_search as vs
from g6.workforce import repo_tests as rt


NODE = "test_added.py::test_added"
ABSENT = "g6_repair3_absent_dependency"


def _write(path, source):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(source.encode("utf-8"))


def _launch(tree, scratch, *, damage=None):
    scratch.mkdir(parents=True)
    report, counted, loaded, variables = (scratch / name for name in
                                          ("junit.xml", "counted.json", "loaded.json", "env.json"))
    _write(variables, "{}")
    _write(tree / "pytest.ini", "[pytest]\n")
    nonce = secrets.token_hex(32)
    boot = rt._BOOT.replace("_g6_nonce = " + repr(rt._IMPORT_NONCE), "_g6_nonce = " + repr(nonce), 1)
    assert boot != rt._BOOT
    bootstrap = scratch / "bootstrap.py"
    bootstrap.write_text(boot, encoding="utf-8")
    process = subprocess.Popen(
        [sys.executable, "-I", "-B", "-X", "utf8", str(bootstrap), json.dumps([str(tree)]), "0", "", "",
         str(counted), str(variables), str(loaded), str(rt.LOADED_LIMIT), NODE,
         "-c", str(tree / "pytest.ini"), "--confcutdir", str(tree), "-q", "--junitxml=" + str(report),
         "--basetemp", str(scratch / "child-temp")],
        cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
             "G6_CLAUDE": r"C:\nonexistent\g6-no-host.exe", "G6_CODEX": r"C:\nonexistent\g6-no-host.exe"})
    try:
        stdout, stderr = process.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise
    output = stdout + stderr
    assert process.returncode in (0, 1, 2, 4), output
    if damage:
        capture = Path(str(report) + ".imports.json")
        if damage == "missing":
            capture.unlink()
        else:
            envelope = json.loads(capture.read_text(encoding="utf-8"))
            if damage == "no-first-failure":
                for context in envelope["contexts"].values():
                    context.pop("failure", None)
            else:
                envelope["nonce"] = "foreign"
            capture.write_bytes(json.dumps(envelope).encode("utf-8"))
    counts = rt._counts(report, tree, (tree,), capture_nonce=nonce, capture_pid=process.pid)
    assert counts is not None, output
    progress = rt._progress(counts, counted)
    inventory, whole = rt._loaded(loaded)
    fields = ("test_outcomes", "collected_ids", "failed_ids", "setup_errors", "omitted_ids",
              "failure_messages", "os_errors", "missing_modules", "not_found_ids", "collection_stopped")
    ran = {key: progress[key] for key in fields}
    ran.update(verdict=rt._judge(process.returncode, progress, output, []), said="", output=output,
               rootdir=rt._root(tree, progress.get("rootdir") or ""), seconds=0.0,
               completed=process.returncode == 0 and progress.get("expected") == progress.get("finished"),
               source_before="d" * 64, python=sys.executable, import_path=["."],
               loaded_outside=inventory, loaded_complete=whole, loaded_inside=rt._loaded_inside(loaded),
               import_failure_reason=counts.get("import_failure_reason", ""),
               unresolved_imports=counts.get("unresolved_imports", []))
    # LEAD NOTE 2026-12-09 (w3b fu2 r3, ruling 1): the run is ALWAYS built with the new field and must be
    # accepted. Only a revision whose read_report does not know import_failure_reason at all (feature probe:
    # it rejects even the field's default value) is read without it, so RED reaches the outcome asserts.
    if not rt.read_report(ran).valid:
        reduced = {key: value for key, value in ran.items() if key != "import_failure_reason"}
        assert not _knows_import_failure_reason(reduced), ran
        assert rt.read_report(reduced).valid, reduced
        ran = reduced
    return vs.reading(ran, NODE), counts, ran


def _knows_import_failure_reason(run):
    """Feature probe of read_report: does it accept the field at its default value?"""
    return rt.read_report({**run, "import_failure_reason": ""}).valid


def _source(kind, wrapper):
    statement = {
        "environment": f"import {ABSENT}\n",
        "deleted": "import helpers\nassert helpers.VALUE == 1\n",
        "untouched": "from helpers import missing_symbol\n",
        "unclassifiable": "raise ImportError('failure with no module name')\n",
    }[kind]
    if wrapper != "bare":
        exception = "ImportError" if wrapper == "importerror" else "RuntimeError"
        statement = ("try:\n" + textwrap.indent(statement, "    ")
                     + "except ImportError as error:\n"
                     + f"    raise {exception}('wrapper with no module name') from error\n")
    return statement


@pytest.mark.parametrize("phase", ["collection", "body"])
@pytest.mark.parametrize("wrapper", ["bare", "importerror", "runtimeerror"])
@pytest.mark.parametrize("kind", ["environment", "deleted", "untouched", "unclassifiable"])
def test_root_failure_matrix(tmp_path, kind, wrapper, phase):
    readings = {}
    for side in ("base", "patch"):
        tree = tmp_path / side
        if kind == "untouched" or kind == "deleted" and side == "base":
            _write(tree / "helpers.py", "VALUE = 1\n")
        statement = _source(kind, wrapper)
        source = (statement + "\ndef test_added():\n    assert True\n" if phase == "collection" else
                  "def test_added():\n" + textwrap.indent(statement, "    "))
        _write(tree / "test_added.py", source)
        readings[side], counts, ran = _launch(tree, tmp_path / ("run-" + side))
        assert bool(counts.get("import_custody_error")) == (kind == "unclassifiable"), counts
        if kind == "deleted" and phase == "body" and side == "patch":
            assert ran["verdict"] != "collection_error", counts
    stale = all(vs._repository_noncollection(readings[side]) for side in readings)
    verdict = vs.classify("preserve", readings["patch"], readings["base"])
    done = vs.Search()
    check = vs.ProposedCheck(id="root", requirement_id="R", intent="preserve", file="test_added.py",
                             source="def test_added():\n    pass\n", test="test_added")
    vs._found(done, check, {"node": NODE, "placed": "test_added.py", "sha256": "a" * 64},
              readings["patch"], readings["base"], verdict, "d" * 64, "b" * 40)
    if kind == "untouched":
        assert stale == (phase == "collection"), readings
        assert verdict["result"] == vs.FAILS_ON_BASE_TOO, verdict
    else:
        assert not stale, readings
        if kind == "deleted":
            assert verdict["result"] == vs.COUNTEREXAMPLE, verdict
            assert len(done.defects) == 1 and done.defects[0]["evidence_class"] == vs.DEFECT, done
            confirmed = vs._owned_dependency_change(readings["patch"], readings["base"])
            assert vs.evidence_class(confirmed) == vs.DEFECT, confirmed
            assert vs.classify("preserve", readings["base"], readings["patch"])["result"] == vs.NOT_REFUTED
        else:
            assert verdict["result"] == vs.CHECK_ERROR, verdict
            assert verdict.get("reason") == ("environment" if kind == "environment" else "check_error"), verdict
            assert not done.defects, done
            if kind == "environment":
                assert any(code == "environment" for code, _ in done.reasons), done


@pytest.mark.parametrize("phase", ["collection", "body"])
@pytest.mark.parametrize("damage", ["missing", "foreign", "no-first-failure"])
def test_root_requires_bound_capture(tmp_path, damage, phase):
    tree = tmp_path / "tree"
    _write(tree / "helpers.py", "VALUE = 1\n")
    statement = _source("untouched", "runtimeerror")
    _write(tree / "test_added.py", statement + "\ndef test_added():\n    pass\n" if phase == "collection" else
           "def test_added():\n" + textwrap.indent(statement, "    "))
    reading, counts, _ = _launch(tree, tmp_path / "run", damage=damage)
    assert counts.get("import_custody_error"), counts
    assert not vs._repository_noncollection(reading), reading
    assert vs.classify("preserve", reading, reading)["result"] == vs.CHECK_ERROR


@pytest.mark.parametrize("phase", ["collection", "body"])
def test_root_diagnostic_is_not_rewritten_by_wrapper(tmp_path, phase):
    tree = tmp_path / "tree"
    _write(tree / "helpers.py", "VALUE = 1\n")
    statement = (f"try:\n    import {ABSENT}\nexcept ImportError as error:\n"
                 "    error.name = 'helpers'\n"
                 "    error.args = (\"cannot import name 'missing' from 'helpers'\",)\n"
                 "    raise RuntimeError('wrapper') from error\n")
    _write(tree / "test_added.py", statement + "\ndef test_added():\n    pass\n" if phase == "collection" else
           "def test_added():\n" + textwrap.indent(statement, "    "))
    reading, counts, _ = _launch(tree, tmp_path / "run")
    assert counts.get("unresolved_imports") == [ABSENT], counts
    assert not vs._repository_noncollection(reading), reading
    verdict = vs.classify("preserve", reading, reading)
    assert verdict["result"] == vs.CHECK_ERROR and verdict.get("reason") == "environment", verdict


@pytest.mark.parametrize("phase", ["collection", "body"])
def test_import_failure_reason_is_reported_and_drives_the_outcome(tmp_path, phase):
    """LEAD NOTE 2026-12-09 (w3b fu2 r3, ruling 1): head-only node; the full report shape is never the reduced one."""
    tree = tmp_path / "tree"
    statement = _source("environment", "runtimeerror")
    _write(tree / "test_added.py", statement + "\ndef test_added():\n    pass\n" if phase == "collection" else
           "def test_added():\n" + textwrap.indent(statement, "    "))
    reading, counts, ran = _launch(tree, tmp_path / "run")
    assert counts.get("import_failure_reason") == "environment", counts
    assert ran.get("import_failure_reason") == "environment", ran
    report = rt.read_report(ran)
    assert report.valid and report.wire().get("import_failure_reason") == "environment", ran
    assert reading.get("reason") == "environment", reading
    # The field alone carries the environment reason once the other signals are absent.
    alone = {**ran, "unresolved_imports": [], "missing_modules": []}
    if rt.read_report(alone).valid:
        assert vs.reading(alone, NODE).get("reason") == "environment", alone
        assert vs.reading({**alone, "import_failure_reason": ""}, NODE).get("reason") != "environment", alone


@pytest.mark.parametrize("phase", ["collection", "body"])
def test_nonimport_root_is_unclassifiable(tmp_path, phase):
    tree = tmp_path / "tree"
    _write(tree / "helpers.py", "VALUE = 1\n")
    statement = ("try:\n    raise ValueError('root without a module')\nexcept ValueError as error:\n"
                 "    raise ImportError(\"cannot import name 'missing' from 'helpers'\") from error\n")
    _write(tree / "test_added.py", statement + "\ndef test_added():\n    pass\n" if phase == "collection" else
           "def test_added():\n" + textwrap.indent(statement, "    "))
    reading, counts, _ = _launch(tree, tmp_path / "run")
    assert counts.get("import_custody_error"), counts
    assert not vs._repository_noncollection(reading), reading
    verdict = vs.classify("preserve", reading, reading)
    assert verdict["result"] == vs.CHECK_ERROR and verdict.get("reason") == "check_error", verdict
