# SPDX-License-Identifier: Apache-2.0
"""Capture binding across a real Windows venv launcher, below learning.

LEAD NOTE 2026-12-09 (w3b fu2 r2, ruling 3): these call repo_tests._import_capture directly on the
artifacts of a real launch of the production boot text; no outcome_history, learning_reason or
review support is involved.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from types import SimpleNamespace

import pytest

from g6.workforce import repo_tests as rt


def _venv_python(folder: Path) -> Path:
    if sys.platform != "win32":
        pytest.skip("the Windows venv python.exe launcher exists only on Windows")
    base = getattr(sys, "_base_executable", None) or sys.executable
    try:
        made = subprocess.run([base, "-m", "venv", "--without-pip", str(folder)],
                              capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        pytest.skip(f"cannot create the test venv from {base}: {type(exc).__name__}: {exc}")
    python = folder / "Scripts" / "python.exe"
    if made.returncode or not python.is_file():
        pytest.skip(f"cannot create the test venv from {base} (exit {made.returncode}): {made.stdout}{made.stderr}")
    # The production boot imports pytest: reuse the installed one, without installing or downloading anything.
    (folder / "Lib" / "site-packages" / "g6-test-dependencies.pth").write_text(
        str(Path(pytest.__file__).resolve().parent.parent) + "\n", encoding="utf-8")
    return python


def _launch(python: Path, tree: Path, scratch: Path, nonce: str) -> SimpleNamespace:
    """Production boot text with this run's nonce, production argv layout, Popen as _run's runner."""
    scratch.mkdir(parents=True)
    report, counted, loaded, envfile = (scratch / n for n in ("junit.xml", "counted.json", "loaded.json",
                                                              "env.json"))
    envfile.write_text("{}", encoding="utf-8")
    boot = rt._BOOT.replace("_g6_nonce = " + repr(rt._IMPORT_NONCE), "_g6_nonce = " + repr(nonce), 1)
    assert boot != rt._BOOT
    bootstrap = scratch / "bootstrap.py"
    bootstrap.write_text(boot, encoding="utf-8")
    process = subprocess.Popen(
        [str(python), "-I", "-B", "-X", "utf8", str(bootstrap), json.dumps([str(tree)]), "0", "", "",
         str(counted), str(envfile), str(loaded), str(rt.LOADED_LIMIT), "test_added.py",
         "-c", str(tree / "pytest.ini"), "--confcutdir", str(tree), "-p", "no:cacheprovider", "-q",
         "--junitxml=" + str(report)],
        cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})
    try:
        stdout, stderr = process.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise
    assert process.returncode in (1, 2), stdout + stderr
    owner = json.loads(Path(str(report) + ".imports-owner.json").read_text(encoding="utf-8"))
    envelope = json.loads(Path(str(report) + ".imports.json").read_text(encoding="utf-8"))
    return SimpleNamespace(report=report, nonce=nonce, pid=process.pid, owner=owner, envelope=envelope,
                           output=stdout + stderr)


@pytest.fixture(scope="module")
def launches(tmp_path_factory):
    root = tmp_path_factory.mktemp("binding")
    python = _venv_python(root / "venv")
    tree = root / "tree"
    tree.mkdir()
    (tree / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tree / "calc.py").write_text("def existing():\n    return 1\n", encoding="utf-8")
    (tree / "test_added.py").write_text("from calc import added\n\n\ndef test_added():\n    assert added() == 1\n",
                                        encoding="utf-8")
    nonce = secrets.token_hex(32)
    # Two separate launches of the same run text: the second is the unrelated process for the first.
    return SimpleNamespace(first=_launch(python, tree, root / "first", nonce),
                           second=_launch(python, tree, root / "second", nonce))


def test_direct_child_of_the_venv_launcher_is_accepted(launches):
    run = launches.first
    imports, error = rt._import_capture(run.report, run.nonce, run.pid)
    assert error == "", (error, run.pid, run.owner, run.output)
    assert run.owner.get("ppid") == run.pid, (run.pid, run.owner)
    assert run.owner["pid"] != run.pid, (run.pid, run.owner)
    assert (run.envelope.get("pid"), run.envelope.get("ppid")) == (run.owner["pid"], run.owner["ppid"])
    assert imports.get("test_added.py", {}).get("complete") is True, imports


def test_unrelated_pid_and_ppid_are_refused(launches):
    run, other = launches.first, launches.second
    assert other.pid not in (run.owner["pid"], run.owner.get("ppid")), (other.pid, run.owner)
    imports, error = rt._import_capture(run.report, run.nonce, other.pid)
    assert (imports, error) == ({}, "startup owner does not match this run")


def test_wrong_nonce_is_refused(launches):
    run = launches.first
    imports, error = rt._import_capture(run.report, secrets.token_hex(32), run.pid)
    assert (imports, error) == ({}, "startup owner does not match this run")


def test_grandchild_is_refused(launches):
    # This test process launched the venv launcher, whose child is the interpreter: only a grandparent matches.
    run = launches.first
    grandparent = os.getpid()
    assert run.owner.get("ppid") != grandparent and run.owner["pid"] != grandparent, (grandparent, run.owner)
    imports, error = rt._import_capture(run.report, run.nonce, grandparent)
    assert (imports, error) == ({}, "startup owner does not match this run")
