"""Review wlearn-fu2 2, (a)/(e): the closed selection grammar now also judges the node ids pytest itself reports.

98dfe0a8 made repo_tests.shape_problem call truth._test_selection_error for what == "collected node" as well as
"test". repo_tests._read_collection runs every node of a collection report through shape_problem(node, "collected
node") and turns the whole answer "uncertain" on the first one it refuses. A node pytest reports is not a caller's
selection: ordinary parametrize ids (a space, a comma, a slash, an empty string, an escaped non-ASCII string) are
refused by the selection grammar, so one such test anywhere in the collected scope makes the whole collection
uncertain (the change map of g6_review_patch reads this answer through repo_tests.collect).

The node ids below are produced by a real pytest --collect-only run on a fixture file of this test's own (the fixture
code is collected, never run as tests), then written into the report shape _read_collection reads. Only the
collection report file is synthetic; _read_collection is production code from the revision under review.
"""
from pathlib import Path
import json
import os
import subprocess
import sys

from g6.workforce import repo_tests

FIXTURE = '''import pytest


@pytest.mark.parametrize("text", ["hello world", "a,b", "", "caf\\u00e9", "x/y"])
def test_ids(text):
    assert isinstance(text, str)


def test_plain():
    assert True
'''


def _real_ids(repo: Path) -> list[str]:
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "COMSPEC") if k in os.environ}
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1")
    (repo / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
                           "--rootdir", str(repo), "-c", str(repo / "pytest.ini"), "tests/test_ids.py"], cwd=repo, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120)
    ids = [line.strip() for line in done.stdout.splitlines() if "::" in line]
    assert ids, done.stdout + done.stderr
    return ids


def test_ordinary_parametrize_ids_keep_a_collection_available(tmp_path):
    repo = tmp_path / "project"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_ids.py").write_text(FIXTURE, encoding="utf-8")
    ids = _real_ids(repo)
    report = repo / "counted.collection.json"
    report.write_text(json.dumps({"exit": 0, "root": str(repo), "nodes": ids}), encoding="utf-8")
    answer = repo_tests._read_collection(report, 0, repo, evidence=({}, False))
    refused = {node: repo_tests.shape_problem(node, "collected node") for node in ids}
    assert answer.get("status") == "available", (
        f"pytest's own collection of an ordinary parametrized test reads as {answer!r}; the selection grammar "
        f"refuses these reported ids: {[(n, why) for n, why in refused.items() if why]!r}")
    assert sorted(answer["nodes"]) == sorted(ids)


def test_a_plain_collection_stays_available_control(tmp_path):
    repo = tmp_path / "project"
    (repo / "tests").mkdir(parents=True)
    report = repo / "counted.collection.json"
    ids = ["tests/test_ids.py::test_plain", "tests/test_ids.py::test_ids[x0]"]
    report.write_text(json.dumps({"exit": 0, "root": str(repo), "nodes": ids}), encoding="utf-8")
    answer = repo_tests._read_collection(report, 0, repo, evidence=({}, False))
    assert answer.get("status") == "available", answer
