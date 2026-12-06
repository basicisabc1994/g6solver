# SPDX-License-Identifier: Apache-2.0
"""Evidence custody on the review path a person uses: ``g6_review_patch`` through ``fastmcp.Client(build_server())``,
with real confined test runs (no runner is replaced). Each run G6 made carries its custody record in the reply, G6's
own store holds it (who ran it, on which bytes, under which isolation), and the issuer's statement says each record is
G6-observed. Where no operating-system boundary can confine a run, the review is refused with
``G6_E_ISOLATION_UNAVAILABLE`` and this test skips, naming the backend (environment, never a weakened test)."""
from __future__ import annotations

import asyncio
import subprocess
import time

import pytest

pytest.importorskip("fastmcp")
from fastmcp import Client  # noqa: E402

from g6.mcp import build_server  # noqa: E402
from tests.core.test_mcp_mission import data  # noqa: E402

BASE = "def add(a, b):\n    return a - b\n"
PATCH = "def add(a, b):\n    return a + b\n"
TEST = "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"
ADD = "test_calc.py::test_add"
REQUIREMENTS = [{"id": "R1", "text": "add returns the sum of two integers", "checks": [ADD]}]
NO_BOUNDARY = "G6_E_ISOLATION_UNAVAILABLE"


def _git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", "patch_review.review")
    root = tmp_path / "repo"
    root.mkdir()
    (root / "calc.py").write_text(BASE, encoding="utf-8", newline="\n")
    (root / "test_calc.py").write_text(TEST, encoding="utf-8", newline="\n")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
         "commit", "-qm", "base")
    (root / "calc.py").write_text(PATCH, encoding="utf-8", newline="\n")   # the agent's patch fixes add
    return root


def _review(repo, *, wait_s: float = 900.0) -> dict:
    """The finished review, polled as an agent polls it, for up to ``wait_s`` seconds of wall time (a review makes
    about a hundred git calls, each slow where a scanner inspects every new process)."""
    async def go():
        async with Client(build_server()) as client:
            job = data(await client.call_tool("g6_review_patch", {
                "repo": str(repo), "task": "Make add return the sum of two integers.",
                "requirements": REQUIREMENTS, "search": {"propose": False, "test_adequacy": False}}))
            if "job_id" not in job:
                return job
            deadline = time.monotonic() + wait_s
            while time.monotonic() < deadline:
                got = data(await client.call_tool("metaharness_job", {"job_id": job["job_id"], "detail": "full"}))
                if got.get("status") == "completed":
                    return got["result"]
                if got.get("status") == "failed":
                    return got
                await asyncio.sleep(0.25)
            raise AssertionError(f"the review did not finish in {wait_s} s")
    return asyncio.run(go())


def _backend() -> str:
    from g6.core import confine

    chosen, why = confine._select()
    return f"{chosen.name if chosen is not None else 'none'}{f' ({why})' if why else ''}"


def _assessment(reply: dict) -> dict:
    assert reply.get("ok") and "assessment" in reply, reply
    return reply["assessment"]


class HostExecutor:
    """Stands in for G6's confined executor where no boundary exists (``patch_review._execute`` and
    ``_execute_at_base``): the check passes on the patch and fails at the base commit, and custody is recorded by G6's
    own producer (``custody_runs.observation`` read from the run's typed report, then ``custody_runs.record_run``).
    With ``forge``, it records nothing and declares that custody receipt instead, as a runner G6 did not watch would.
    The tree's digest is taken once per folder (each git call is slow on some Windows machines)."""

    def __init__(self, monkeypatch, *, forge: str = ""):
        from g6.harness import patch_review
        from tests.harness.test_patch_review import result

        subjects: dict[str, str] = {}

        def ran(root, ids, *, at_base, subject):
            from g6.core.ledger import digest
            from g6.workforce import custody_runs, repo_tests

            found = {**(result(failed=[ADD], messages={ADD: "assert -1 == 5"}) if at_base else result([ADD])),
                     "loaded_outside": {}, "loaded_complete": True}
            if not subject:
                if str(root) not in subjects:
                    subjects[str(root)] = digest(repo_tests.snapshot(root))
                subject = subjects[str(root)]
            found["source_before"] = subject
            if forge:
                found["custody_receipt"] = forge
                return found
            observed = custody_runs.observation(root, {}, {}, list(ids), found)   # a scripted run moves no file
            assert observed is not None, found
            found["custody_receipt"] = custody_runs.record_run(artifact=subject, producer="scripted host executor",
                                                               isolation=found["isolation"], **observed)
            return found

        def execute(root, ids, *, timeout_s, change=None, roots=()):
            assert change is None, "no replay at the base commit in this review"
            return ran(root, ids, at_base=False, subject="")

        def execute_at_base(change, ids, *, timeout_s, roots=()):
            return ran(change.repo, ids, at_base=True, subject="b" * 64)   # a copy's own digest

        monkeypatch.setattr(patch_review, "_execute", execute)
        monkeypatch.setattr(patch_review, "_execute_at_base", execute_at_base)


@pytest.mark.usefixtures("declared_mcp_grants")
def test_over_mcp_each_run_names_its_custody_and_the_issuer_reads_it_as_g6_observed(repo, monkeypatch):
    HostExecutor(monkeypatch)
    assessment = _assessment(_review(repo))
    runs = assessment["scope"]["checks_run"]
    assert runs and all(run["custody_receipt"] for run in runs), runs
    evidence = assessment["requirement_evidence"]
    assert evidence["custody"] and {one["evidence_basis"] for one in evidence["custody"]} == {"g6-observed"}, evidence
    assert evidence["requirements"][0]["checked"] and not evidence["refused"], evidence


@pytest.mark.usefixtures("declared_mcp_grants")
def test_over_mcp_a_forged_custody_receipt_reads_as_caller_declared_and_counts_for_nothing(repo, monkeypatch):
    HostExecutor(monkeypatch, forge="f" * 64)
    assessment = _assessment(_review(repo))
    assert {run["custody_receipt"] for run in assessment["scope"]["checks_run"]} == {"f" * 64}
    evidence = assessment["requirement_evidence"]
    assert evidence["custody"] and {one["evidence_basis"] for one in evidence["custody"]} == {"caller-declared"}
    assert not evidence["requirements"][0]["checked"] and evidence["state"] != "verified", evidence
    codes = {code["code"] for refused in evidence["refused"] for code in refused["codes"]}
    assert "G6_E_EVIDENCE_EXECUTION_NOT_OBSERVED" in codes, evidence["refused"]


@pytest.mark.usefixtures("declared_mcp_grants")
def test_each_run_g6_made_carries_custody_the_store_holds_and_the_issuer_reads_as_g6_observed(repo):
    from g6.workforce import custody_runs

    reply = _review(repo)
    card = reply.get("warning_card") or {}
    if card.get("code") == NO_BOUNDARY:
        pytest.skip(f"no operating-system boundary confines this run here (isolation backend: {_backend()}; "
                    f"{str(card.get('message', '')).partition('. ')[0]})")
    assessment = _assessment(reply)
    runs = assessment["scope"]["checks_run"]
    first = next(run for run in runs if run["tier"] == 1)
    # the run in place: its test receipt is its custody record, bound to the bytes under review
    assert first["custody_receipt"] and first["custody_receipt"] == first["receipt"], first
    assert first["source_before"] == assessment["scope"]["artifact_digest"]
    body, _ = custody_runs.held(first["custody_receipt"], first["source_before"])
    assert body["checks"][ADD]["result"] == "pass"
    # the run at the base commit, in a copy: a custody record of its own, which failed there (the control)
    base = next(run for run in runs if run["check"] == "stated checks at the base commit")
    control, _ = custody_runs.held(base["custody_receipt"], base["source_before"])
    assert control["checks"][ADD]["result"] == "fail" and control["producer"] == "g6.workforce.repo_tests"
    assert control["isolation"]["backend"], control
    # the issuer's statement: every record it rests on is G6's own observation, and the requirement is counted
    evidence = assessment["requirement_evidence"]
    assert evidence["custody"] and {one["evidence_basis"] for one in evidence["custody"]} == {"g6-observed"}, evidence
    assert evidence["requirements"][0]["checked"], evidence
    assert not evidence["refused"], evidence["refused"]
