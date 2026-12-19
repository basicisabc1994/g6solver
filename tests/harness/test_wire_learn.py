# SPDX-License-Identifier: Apache-2.0
"""0.5.0 wiring (owner direction 2026-12-09: no functionality present but not accessible): the coding learner
(``workforce.coding_learning``) and the §25 report (``workforce.activation``) on a coding mission's path, from the
user's door, the ``g6_mission_*`` tools in process.

Mission 1 (scope ``label``) has its differential check catch a change to ``accepts`` and is then repaired: its close
records the probe it learned, a candidate, and ``g6_mission_status`` says so. A person approves that probe through the
library (no MCP tool approves a learned check; the tool names are frozen). Mission 2 changes ``accepts`` so that
accepts(3) is False: its close replays the approved probe on its patch, holds the result at qualified-draft at most and
asks a person one question, all of which ``g6_mission_status`` shows; ``detail="full"`` adds the §25 report.

The mission's tests run confined (``confined_python``), as in ``tests/workforce``. Two seams are stood in for: the
check step's ``review_patch`` on the agent's working tree (``tests/core/test_mcp_mission.py`` does the same), and a
probe's replay, computed here in process so its outcome does not depend on the machine. No model is called.
"""
from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest

fastmcp = pytest.importorskip("fastmcp")
from fastmcp import Client  # noqa: E402

from g6.harness import patch_review  # noqa: E402
from g6.invariants import check_envelope  # noqa: E402
from g6.learning import PromotionPolicy  # noqa: E402
from g6.mcp import build_server  # noqa: E402
from g6.workforce import api, bench  # noqa: E402
from g6.workforce import coding_learning as cl  # noqa: E402

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")

TEMPLATE = 'def accepts(value):\n    return {body}\n\n\ndef label():\n    return "{label}"\n'
V1 = {"policy.py": TEMPLATE.format(body="value >= 3", label="wrong"),
      "tests/test_policy.py": ("from policy import accepts\n\ndef test_policy():\n"
                               "    assert accepts(4) is True\n    assert accepts(1) is False\n"),
      "tests/test_objective.py": 'from policy import label\n\ndef test_label():\n    assert label() == "ready"\n'}
CAUGHT = TEMPLATE.format(body="value > 3", label="ready")  # passes every frozen test, changes accepts(3)
REPAIRED = TEMPLATE.format(body="value >= 3", label="ready")
CAP = "from policy import accepts\n\ndef test_cap():\n    assert accepts(101) is False\n"
DISAGREEING = TEMPLATE.format(body="3 < value <= 100", label="ready")
BODIES = ("value >= 4", "value >= 5", "value >= 3 and value != 3", "not value < 3", "3 <= value")
LENIENT = PromotionPolicy(min_pairs=5, min_discordant=3, alpha=0.2)
PROBE = {"module": "policy.py", "function": "accepts", "input": 3, "expected": True}


def _commit(repo: Path, files: dict[str, str], message: str) -> None:
    for relative, text in files.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    for args in (("init", "-q"), ("add", "."), ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                                                "commit", "-q", "-m", message)):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _accepts(text: str, value):
    found: dict = {}
    exec(compile(text, "policy.py", "exec"), found)  # noqa: S102 - fixture text written above
    return found["accepts"](value)


def _replayed():
    """A probe's replay computed in this process from the change's text (``coding_learning.Replay``)."""
    count = iter(range(10_000))

    def replay(probe, files):
        return {"executed": True, "value": _accepts(files["policy.py"], probe["input"]),
                "execution_id": f"in-process-{next(count)}", "reason": ""}

    return replay


def _data(reply) -> dict:
    return reply.data if isinstance(reply.data, dict) else reply.structured_content


async def _finished(client, job: dict) -> dict:
    if "job_id" not in job:
        return job
    for _ in range(30000):
        got = _data(await client.call_tool("metaharness_job", {"job_id": job["job_id"], "detail": "compact"}))
        if got.get("status") == "completed":
            return got["result"]
        if got.get("status") == "failed":
            return got
        await asyncio.sleep(0.02)
    raise AssertionError("the job did not finish")


async def _named(message, response_type, params, context):
    return response_type(value="Ada")


class Door:
    """A person's repository, a fresh G6 home, and the MCP server, called as an agent calls it."""

    def __init__(self, tmp_path: Path, monkeypatch, confined_python) -> None:
        from g6.core import confine
        from g6.workforce import repo_tests, truth

        name, why = confine.backend(confined_python)
        if name is None:
            pytest.skip(f"the Windows backend cannot run here: {why}")
        monkeypatch.setattr(truth, "_python", lambda: confined_python)
        monkeypatch.setattr(repo_tests, "interpreter", lambda repo: confined_python)
        monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
        monkeypatch.delenv(bench.ENV_DB_DIR, raising=False)
        monkeypatch.delenv("G6_WORKFORCE_CERTIFICATE_POLICY", raising=False)
        monkeypatch.setenv("G6_MCP_SENSITIVE", "workforce.mission")
        self.repo = tmp_path / "project"
        _commit(self.repo, V1, "v1")
        self.server = build_server()

        def review(repo, **kwargs):  # the check step's in-place review, stood in for as in test_mcp_mission.py
            return {"ok": True, "assessment": {"outcome": patch_review.SUPPORTED, "report": "# the report",
                                               "reasons": [], "next_actions": [], "unknowns": []},
                    "merge": {"status": "requires_separate_approval"}, "completion_state": "qualified-draft",
                    "reliability_label": "qualified-draft", "warning_card": {"code": patch_review.CODE, "message": "m"},
                    "evidence": [], "request_id": "r", "run_id": "u", "artifact_digest": "d"}

        monkeypatch.setattr(patch_review, "review_patch", review)

    def call(self, tool: str, **arguments) -> dict:
        async def flow():
            async with Client(self.server, elicitation_handler=_named) as client:
                return await _finished(client, _data(await client.call_tool(tool, arguments)))

        return asyncio.run(flow())

    def mission(self, objective: str, function: str, *patches: str) -> tuple[str, dict]:
        made = self.call("g6_mission_create", repo=str(self.repo), objective=objective, module="policy.py",
                         function=function)
        assert "mission_id" in made, made
        mid = made["mission_id"]
        confirmed = self.call("g6_mission_confirm", mission_id=mid)
        assert confirmed["status"] == "waiting", confirmed      # at its patch step
        submitted: dict = {}
        for text in patches:
            (self.repo / "policy.py").write_text(text, encoding="utf-8", newline="\n")
            submitted = self.call("g6_mission_submit", mission_id=mid, repo=str(self.repo))
        return mid, submitted


def test_a_missions_close_records_what_it_learned_and_applies_approved_checks_and_status_reports_both(
        tmp_path, monkeypatch, confined_python):
    door = Door(tmp_path, monkeypatch, confined_python)
    first, _ = door.mission("Fix the label beside the acceptance rule and preserve its behavior.", "label",
                            CAUGHT, REPAIRED)
    shown = door.call("g6_mission_status", mission_id=first)
    assert check_envelope(shown) == [] and (shown["status"], shown["completion_state"]) == ("done", "qualified-draft")
    # the close recorded what the mission learned: one candidate, used on nothing until a person approves it
    learning = shown["learning"]
    [learned] = learning["learned"]
    assert (learned["probe"], learned["status"]) == (PROBE, "candidate")
    assert learning["review"] is None

    wf = api.bind()
    with cl.store(wf, promotion_policy=LENIENT) as probes:
        variants = [cl.LabelledVariant({"policy.py": TEMPLATE.format(body=body, label="ready")},
                                       regression=not all(_accepts(TEMPLATE.format(body=body, label="ready"), v)
                                                          is (v >= 3) for v in range(-5, 11)),
                                       label_source={"kind": "hidden_evaluator", "run_id": f"hidden-{index}"})
                    for index, body in enumerate(BODIES)]
        decision = cl.validate(probes, learned["theory_id"], variants, _replayed(), policy=LENIENT)
        assert decision.recommendation == "promote", decision
        cl.approve(probes, decision, lambda lines: "probe-test approver")
    # the status of the mission that learned it now says the check is active
    assert door.call("g6_mission_status", mission_id=first)["learning"]["learned"][0]["status"] == "active"

    monkeypatch.setattr(cl, "_replay", lambda wf, standard, probe, files: _replayed()(probe, files))
    _commit(door.repo, {"policy.py": REPAIRED, "tests/test_cap.py": CAP}, "v2: a cap on accepts")
    second, submitted = door.mission("Fix accepts so that values above 100 are not accepted, and preserve its "
                                     "behavior.", "accepts", DISAGREEING)
    assert submitted["mission"]["status"] == "done", submitted
    later = door.call("g6_mission_status", mission_id=second)
    assert check_envelope(later) == [] and later["completion_state"] == "qualified-draft"
    applied = later["learning"]["review"]
    assert applied["lowered"] is False and applied["state_with_probes"] == "qualified-draft"
    assert applied["warning_card"]["code"] == cl.PROBE_DISAGREES
    [probe] = applied["probes"]
    assert (probe["status"], probe["expected"], probe["actual"]) == (cl.DISAGREES, True, False)
    [question] = applied["questions"]
    assert [q["unit"] for q in later["awaiting_human"]] == [question["unit"]]
    assert later["learning"]["learned"] == []

    full = door.call("g6_mission_status", mission_id=second, detail="full")
    report = full["activation"]
    assert report["missions"]["finished"] == 2 and "memory_retrieval" in report["metrics"]
    assert full["learning"]["review"]["questions"] == applied["questions"]
