# SPDX-License-Identifier: Apache-2.0
"""0.5.0 wiring (owner direction 2026-12-09): the parts that improve the meta-harness's own method are reached from the
MCP door. ``metaharness_diagnose`` carries ``method_diagnosis`` (``method_rca``: causes in how tuning went, and the
method edits to test), and ``metaharness_propose`` chooses its strategy with the level-2 bandit (``level2``: credit only
for changes a person approved) and says so in ``strategy_choice``. Both are additive reply fields; every candidate
still goes through evaluate, the gate's decision and the person's approval in the client dialog, and nothing is applied
by the diagnosis."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from g6.invariants import check_envelope
from g6.metaharness import schema as S
from g6.metaharness.method import Method, TuningRun
from g6.metaharness.surface import Surface

fastmcp = pytest.importorskip("fastmcp")
from fastmcp import Client  # noqa: E402

from g6.mcp import build_server  # noqa: E402

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")

_spec = importlib.util.spec_from_file_location("metaharness_rig", Path(__file__).with_name("_rig.py"))
rig = sys.modules.setdefault(_spec.name, importlib.util.module_from_spec(_spec))
if not hasattr(rig, "build"):
    _spec.loader.exec_module(rig)

CAREFUL = {"routing": {"answer": "local"}, "prompt": "CAREFUL: add the two numbers digit by digit."}
BRIEF = {"routing": {"answer": "local"}, "prompt": "Be brief."}


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", "metaharness")   # evaluate runs the workflow's code: the person allows it


@dataclass
class Fixed:
    profile: dict
    name: str

    def propose(self, view, runner):
        return [self.profile]


def _data(result) -> dict:
    return result.data if isinstance(result.data, dict) else result.structured_content


def _surface(tmp_path, **entry) -> Surface:
    wf, _ = rig.build(7)
    surface = Surface({"arith": {"workflow": wf, "workspace": tmp_path / "ws", "clock": rig.Clock(), **entry}})
    surface.harness("arith").confirm("Ada")
    return surface


def _stale_run(mh) -> dict:
    """A recorded tuning run whose later cycles found no better champion: the method's 'exhausted' cause."""
    cycles = [{"cycle": 1, "new_champion": True, "raced": [], "strategies": {}},
              *({"cycle": c, "new_champion": False, "raced": [], "strategies": {}} for c in (2, 3))]
    run = TuningRun(Method().digest(), mh.workflow.digest(), "base", cycles=cycles, outcome="no_winner")
    body = run.to_dict()
    mh.ledger.append("tuning_run", "1:seed", body)
    return body


def test_diagnose_over_mcp_names_the_methods_own_causes_and_the_edits_to_test_and_applies_none(tmp_path) -> None:
    surface = _surface(tmp_path)
    mh = surface.harness("arith")
    _stale_run(mh)
    versions = len(mh.store.versions())

    async def flow() -> dict:
        async with Client(build_server(surface)) as agent:
            return _data(await agent.call_tool("metaharness_diagnose", {"workflow": "arith"}))

    reply = asyncio.run(flow())
    assert reply["warning_card"]["code"] == "G6_E_META_DIAGNOSED" and check_envelope(reply) == []
    assert reply["completion_state"] == "qualified-draft"
    method = reply["method_diagnosis"]
    assert method["runs"] == 1 and method["applied"] is False
    exhausted = next(c for c in method["causes"] if c["code"] == "exhausted")
    assert exhausted["evidence"] == {"stale_cycles": 2, "later_cycles": 2}
    edit, = exhausted["edits"]
    assert edit["change"] == {"reflect_calls": 5, "use_edits": True}
    assert set(edit["change"]) <= set(Method.model_fields)          # the method only: never what judges a change
    assert "compare_methods" in method["next_action"] and "person" in method["next_action"]
    assert len(mh.store.versions()) == versions                      # nothing applied, nothing activated


def test_diagnose_with_no_tuning_runs_says_there_is_nothing_to_learn_from_yet(tmp_path) -> None:
    surface = _surface(tmp_path)

    async def flow() -> dict:
        async with Client(build_server(surface)) as agent:
            return _data(await agent.call_tool("metaharness_diagnose", {"workflow": "arith"}))

    method = asyncio.run(flow())["method_diagnosis"]
    assert method["runs"] == 0 and method["causes"] == [] and method["applied"] is False


def test_propose_over_mcp_chooses_its_strategy_by_approved_credit_and_the_person_still_approves(tmp_path) -> None:
    careful, brief = Fixed(CAREFUL, "careful"), Fixed(BRIEF, "brief")
    surface = _surface(tmp_path, strategies=[careful, brief])
    mh = surface.harness("arith")
    asked = []

    async def ada(message, response_type, params, context):
        asked.append(message)
        return response_type(value="Ada")

    async def flow() -> list[dict]:
        replies = []
        async with Client(build_server(surface), elicitation_handler=ada) as agent:
            replies.append(_data(await agent.call_tool("metaharness_propose", {"workflow": "arith"})))
            first = replies[0]["proposal_digests"][0]
            r = _data(await agent.call_tool("metaharness_evaluate", {"workflow": "arith", "proposal_digest": first}))
            d = _data(await agent.call_tool("metaharness_decide", {"workflow": "arith", "report_digest":
                                                                   r["report_digest"], "proposal_digest": first}))
            assert d["warning_card"]["code"] == S.RECOMMENDED
            replies.append(_data(await agent.call_tool("metaharness_propose", {"workflow": "arith"})))
            replies.append(_data(await agent.call_tool("metaharness_approve", {
                "workflow": "arith", "decision_digest": d["decision_digest"]})))
            replies.append(_data(await agent.call_tool("metaharness_propose", {"workflow": "arith"})))
        return replies

    first, second, approved, third = asyncio.run(flow())
    # untried strategies first, in the order declared
    assert first["strategy_choice"]["chosen"] == "careful" and second["strategy_choice"]["chosen"] == "brief"
    assert first["strategy_choice"]["credit"] == {"careful": {"proposed": 0, "approved": 0},
                                                  "brief": {"proposed": 0, "approved": 0}}
    # activation came only from the person's answer in the dialog, through the gate's recommend
    assert len(asked) == 1 and approved["head_version"] == 1
    assert mh.store.versions()[-1]["accepted_by"] == "Ada"
    # the approval is the only credit: the careful strategy earned it, the brief one did not
    assert third["strategy_choice"]["credit"] == {"careful": {"proposed": 1, "approved": 1},
                                                  "brief": {"proposed": 1, "approved": 0}}
    assert third["strategy_choice"]["chosen"] == "careful"
    for reply in (first, second, third):
        assert check_envelope(reply) == [] and reply["completion_state"] != "verified"
        json.dumps(reply)


def test_a_declared_search_space_races_beside_recovery_and_the_first_call_is_unchanged(tmp_path) -> None:
    surface = _surface(tmp_path, space={"prompt": ["", "CAREFUL: add the two numbers digit by digit."]})

    async def flow() -> dict:
        async with Client(build_server(surface)) as agent:
            return _data(await agent.call_tool("metaharness_propose", {"workflow": "arith"}))

    reply = asyncio.run(flow())
    choice = reply["strategy_choice"]
    assert choice["chosen"] == "search" and set(choice["credit"]) == {"search", "recovery"}
    assert reply["warning_card"]["code"] == "G6_E_META_PROPOSED"


def test_a_profile_the_agent_wrote_is_not_a_strategy_choice(tmp_path) -> None:
    surface = _surface(tmp_path, strategies=[Fixed(CAREFUL, "careful")])
    reply = surface.propose("arith", session="s1", profile=BRIEF)
    assert reply["warning_card"]["code"] == "G6_E_META_PROPOSED" and "strategy_choice" not in reply
