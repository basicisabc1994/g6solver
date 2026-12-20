# SPDX-License-Identifier: Apache-2.0
"""Genuine collected contents and bounded ancestor admission remain useful."""
import json
import os
import subprocess
import sys

import pytest

from g6.harness import change_map
from g6.workforce import repo_tests
from tests._review_cmfu2.test_authority import mapped
from tests._review_changemap1.test_review import repository
from tests.harness.test_change_map_repair2 import API


def oracle(root, selection="test_api.py", collect_only=True, extra=()):
    """Run the complete collection bootstrap from a file, within Windows' argv limit."""
    own = root.parent / (root.name + "-reports")
    own.mkdir(exist_ok=True)
    counted, variables = own / "counted.json", own / "env.json"
    variables.write_text("{}", encoding="utf-8")
    bootstrap = own / "collection_boot.py"
    bootstrap.write_text(repo_tests._COLLECTION_BOOT, encoding="utf-8")
    args = [selection, "-q", "--confcutdir", str(root), "--rootdir", str(root),
            "--basetemp", str(own / "oracle-temp"), "--junitxml=" + str(own / "report.xml"),
            "--log-file=" + str(own / "pytest.log")]
    if collect_only:
        args.append("--collect-only")
    args.extend(extra)
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1")
    command = [sys.executable, "-I", "-B", "-X", "utf8", str(bootstrap), json.dumps([str(root)]),
               "0", "", "", str(counted), str(variables), str(own / "loaded.json"),
               str(repo_tests.LOADED_LIMIT), str(root), *args]
    ran = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True, timeout=30)
    answer = repo_tests._read_collection(own / "counted.json.collection.json", ran.returncode, root)
    return ran, answer


def test_oracle_keeps_large_bootstrap_off_command_line(tmp_path, monkeypatch):
    root = tmp_path / "source"
    root.mkdir()
    bootstrap = "# collection bootstrap\n" + "# payload\n" * 5000
    monkeypatch.setattr(repo_tests, "_COLLECTION_BOOT", bootstrap)
    monkeypatch.setattr(repo_tests, "_read_collection", lambda *args: {"nodes": []})
    observed = []

    def run(command, **kwargs):
        observed.append(command)
        assert "-c" not in command
        assert len(subprocess.list2cmdline(command)) < 32767
        assert (root.parent / "source-reports/collection_boot.py").read_text(encoding="utf-8") == bootstrap
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    _, answer = oracle(root)
    assert observed and answer == {"nodes": []}


@pytest.mark.parametrize("kind", ["plain", "future_nested", "inherited", "assertion"])
def test_genuine_collected_contents_keep_positive(tmp_path, monkeypatch, kind):
    source = "from api import neighbour\ndef test_call():\n    neighbour()\n"
    others = {}
    if kind == "future_nested":
        source = ("from __future__ import annotations\nfrom api import neighbour\n"
                  "def test_call() -> None:\n"
                  "    def inner() -> None:\n        neighbour()\n    inner()\n")
    elif kind == "inherited":
        others["base.py"] = ("from __future__ import annotations\nfrom api import neighbour\n"
                             "class Parent:\n    def test_call(self) -> None:\n        neighbour()\n")
        source = "from base import Parent\nclass TestAPI(Parent):\n    pass\n"
    elif kind == "assertion":
        source = "from api import neighbour\ndef test_call():\n    assert neighbour() == 2\n"
    root = tmp_path / "reviewed"
    before = {"api.py": API, "test_api.py": source, **others}
    delta = repository(root, before, {**before, "api.py": API.replace("return 1", "return 2")})
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    run, answer = oracle(root, extra=("--rootdir", str(tmp_path)))
    assert run.returncode == 0, run.stdout + run.stderr
    node = "test_api.py::" + ("TestAPI::" if kind == "inherited" else "") + "test_call"
    assert answer["nodes"] == [node]
    assert answer.get("unresolved", []) == []
    assert answer["codes"][node]
    assert answer["bodies"][node]["file"] == ("base.py" if kind == "inherited" else "test_api.py")
    assert mapped(delta, answer)["exercised"] is True


@pytest.mark.parametrize("suppressed", [False, True])
def test_deep_shared_ancestor_module_keeps_bounded_admission(suppressed):
    base = "from api import neighbour\nclass Base0:\n    def test_call(self):\n        neighbour()\n"
    base += "".join(f"class Base{i}(Base{i - 1}):\n    pass\n" for i in range(1, 450))
    if suppressed:
        base += "Base0.__test__ = False\n"
    source = "from base import Base449\nclass TestDeep(Base449):\n    pass\n"
    node = "test_api.py::TestDeep::test_call"
    found = change_map.exercised([{"binding": "api.neighbour"}], {node: source, "base.py": base})
    assert found == {"api.neighbour": [] if suppressed else [node]}
