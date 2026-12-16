"""0.5.0 wiring (owner direction 2026-12-09): g6-mcp attaches G6's research host runner when the owner's research
authority is on, so g6_research_start runs a bounded tick instead of always answering G6_E_RESEARCH_HOST_REQUIRED.
With the authority off the refusal stays, naming the next step. Every call goes through a real in-memory fastmcp
session; the research tools keep their consent checks (wire_declarations.issued is the test-only H1 stand-in) and
start keeps its client dialog."""
import json

import pytest

from .wire_declarations import issued
from .test_mcp_reach import _call, _grant


@pytest.fixture
def authority(monkeypatch, tmp_path):
    """The owner's authority file, in a temporary place: absent reads as every authority off."""
    from g6.mcp import distill_backend
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    path = tmp_path / "autonomy.json"
    monkeypatch.setattr(distill_backend, "AUTONOMY", path)
    return path


async def _owner(message, response_type, params, context):
    return response_type(confirm="change", name="Owner")


def _job(server, started):
    import time
    for _ in range(200):
        got = _call(server, "metaharness_job", {"job_id": started["job_id"]})
        if got.get("status") in ("completed", "failed"):
            return got
        time.sleep(0.05)
    raise AssertionError(got)


def test_authority_off_keeps_the_refusal_and_names_the_next_step(authority):
    from g6.mcp import build_server
    with issued():
        server = build_server()
        _grant("improvement")
        status = _call(server, "g6_research_status", {})
        started = _call(server, "g6_research_start", {}, handler=_owner)
    assert status == {"authority": "off", "host_configured": False, "status": "off"}
    assert started["warning_card"]["code"] == "G6_E_RESEARCH_AUTHORITY"
    assert "autonomy.json" in started["error"] and "issuance" in started["error"]
    assert "Next step" in started["error"] and "attaches" in started["error"]


def test_authority_on_attaches_the_host_runner_and_a_started_tick_runs_bounded(authority):
    from g6.mcp import build_server
    authority.write_text(json.dumps({"level": "draft_pr", "research": True}), encoding="utf-8")
    with issued():
        server = build_server()
        _grant("improvement", "jobs")
        status = _call(server, "g6_research_status", {})
        declined = _call(server, "g6_research_start", {})                   # no dialog: nothing starts
        started = _call(server, "g6_research_start", {}, handler=_owner)
        finished = _job(server, started)
        digest = _call(server, "g6_research_digest", {})
        stopped = _call(server, "g6_research_stop", {"reason": "owner test"})
        after = _call(server, "g6_research_status", {})
        again = _call(server, "g6_research_start", {}, handler=_owner)
    assert status == {"authority": "draft_pr", "host_configured": True, "status": "ready"}
    assert declined["warning_card"]["code"] == "G6_E_DISTILL_DIALOG"
    assert finished["status"] == "completed", finished
    # The job's reply to this client stays under the consent store's existing withholding (its inputs are unshared
    # sources); the tick itself is read from the runner's own ledger in G6's state folder.
    rows = [json.loads(line) for line in (authority.parent / "home" / "distill" / "runner_ledger.jsonl")
            .read_text(encoding="utf-8").splitlines()]
    wait, = [row["body"] for row in rows if row["kind"] == "wait"]
    # G6 measures its own admission state: with no measured budget room or isolation the tick holds, and says why
    assert wait["status"] == "blocked" and "admission state" in wait["reason"] and wait["next_at"] > wait["at"]
    assert not [row for row in rows if row["kind"] in ("cycle", "crash")]
    assert digest["ticks"] == 0
    assert stopped["status"] == "stopped" and after["status"] == "stopped"
    assert again["warning_card"]["code"] == "G6_E_RESEARCH_STOPPED"


def test_the_host_runner_never_reaches_a_repository_or_container_without_the_owners_ports(tmp_path):
    from g6.distill.host import research_host
    from g6.self_training.autonomy_gate import Autonomy
    runner = research_host(Autonomy(level="draft_pr", research=True, push=True, draft_pr=True), home=tmp_path)
    with pytest.raises(ValueError, match="repository"):
        runner.repository.propose(object())
    with pytest.raises(ValueError, match="container"):
        runner.execute(None, None, None, stop=lambda: False)
    assert runner.budget.reserve("claude", None, 1.0).admitted is False
