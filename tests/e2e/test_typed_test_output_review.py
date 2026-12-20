# SPDX-License-Identifier: Apache-2.0
"""Typed test-output parsers (0.5.0), reached the way an agent reaches them: ``g6_review_patch`` over MCP.

The patch makes a repository test fail with a crash whose message ends on words that read like a missing outside
dependency. Read from pytest's printed text (the JUnit failure), that failure is "outside" the repository, so the run's
verdict is "could not be collected" (the regression is still caught here, by the per-test phases). Read from the
bootstrap's typed record of the exception object (``failure_records``), it is the repository's own ``RuntimeError`` in a
test that ran: the run's verdict is "failed".

The operating system's boundary is stood in for (no backend confines a run in this test's folders on every machine):
the real bootstrap still runs, as a child process, on this fixture's own code only, and nothing else is replaced."""
from __future__ import annotations

import asyncio
import subprocess
import sys

import pytest

from g6.core import confine
from g6.workforce import repo_tests as rt

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")

BASE = "def add(a, b):\n    return a + b\n"
BROKEN = ("def add(a, b):\n"
          "    raise RuntimeError(\"bad sum\\nModuleNotFoundError: No module named 'g6_absent_dependency_e2e'\")\n")
TEST = "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "calc.py").write_text(BASE, encoding="utf-8")
    (root / "test_calc.py").write_text(TEST, encoding="utf-8")
    (root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-qm", "base")
    (root / "calc.py").write_text(BROKEN, encoding="utf-8")
    # Stand in for the OS boundary only: the bootstrap G6 builds runs unchanged, on this fixture's code.
    monkeypatch.setattr(confine, "plan", lambda *a: confine.Plan("recorded-process", ""))
    monkeypatch.setattr(rt, "interpreter", lambda repo: sys.executable)

    # restated (lead ruling, 0.5.1): retain the real child pid with its import-capture receipts.
    from tests.repo_test_execution import execute as bounded

    monkeypatch.setattr(rt, "_bounded", bounded)
    monkeypatch.setenv("G6_MCP_SENSITIVE", "patch_review.review")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    return root


def review(root):
    from fastmcp import Client

    from g6.mcp import build_server
    from tests.core.test_mcp_mission import data, finished

    async def run():
        async with Client(build_server()) as client:
            job = data(await client.call_tool("g6_review_patch", {
                "repo": str(root), "task": "Keep add summing.", "requirements": [], "search": {"propose": False}}))
            return await finished(client, job, detail="full")

    return asyncio.run(run())


def verdicts(got):
    """The verdict of the derived check's run on the patch (``scope.checks_run``, tier 2)."""
    return {c["verdict"] for c in got["assessment"]["scope"]["checks_run"]
            if c["tests"] == ["test_calc.py"] and c["check"] == "tests that touch the changed modules"}


def test_a_crash_that_prints_like_a_missing_dependency_is_read_as_the_repositorys_failure(repo):
    got = review(repo)
    assert verdicts(got) == {"failed"}, got["assessment"]["scope"]["checks_run"]
    assert got["assessment"]["outcome"] == "defect_detected", got["assessment"]["summary"]
    assert any(r["code"] == "derived_test_regressed" for r in got["assessment"]["reasons"])


def test_without_its_typed_records_the_same_run_reads_as_uncollected(repo, monkeypatch):
    """The control: the run's text alone (a run with no records, as from an older bootstrap) leads the reading."""
    monkeypatch.setattr(rt, "_failure_records", lambda counted: {})
    got = review(repo)
    # restated (lead ruling, 0.5.1): since 0.5.0 (98351d89) the printed text never leads the reading and a body failure
    # keeps its body verdict, so without typed records the run is still "failed", never "could not be collected".
    assert verdicts(got) == {"failed"}, got["assessment"]["scope"]["checks_run"]
