# SPDX-License-Identifier: Apache-2.0
"""A plain roster request reaches a checked answer through the real MCP server, without a model."""
from __future__ import annotations

import asyncio
import copy
import json
import os
import re
from contextlib import asynccontextmanager

import pytest

from g6.mcp import build_server
from g6.core.skills import skill_examples

os.environ["FASTMCP_ENV_FILE"] = os.devnull
os.environ["FASTMCP_CHECK_FOR_UPDATES"] = "off"
pytest.importorskip("fastmcp")
from fastmcp import Client  # noqa: E402
from mcp.types import Implementation  # noqa: E402

TASK = ("make next week's staff roster for 5 people: each shift needs 2 people, nobody works more than 5 shifts "
        "or two shifts in a row, respect availability, minimise overtime cost")
OPS = ("solve_lp", "solve_mip", "solve_cp", "solve_knapsack", "solve_job_shop", "solve_assignment",
       "solve_max_flow", "solve_min_cost_flow", "solve_routing", "minimise", "global_search")
CONSENT = "G6_E_CLOUD_CONSENT_REQUIRED"
WITHHELD = re.compile(r"Withheld source identifiers: (?P<sources>[^ ]+(?:, [^ ]+)*)\. Provider: (?P<provider>\S+)\.")


@pytest.fixture(autouse=True)
def fresh_home(monkeypatch, tmp_path):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.delenv("G6_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("G6_MCP_SENSITIVE", raising=False)


async def call(client, name, arguments):
    reply = await client.call_tool(name, arguments)
    return json.loads(next(part.text for part in reply.content if part.type == "text"))


class ScriptedPerson:
    """Accepts in the client's own dialog, typing a name; keeps every question shown."""

    def __init__(self):
        self.dialogs = []

    async def __call__(self, message, response_type, params, context):
        schema = getattr(params, "requestedSchema", None) or {}
        self.dialogs.append({"message": message, "fields": sorted(schema.get("properties", {}))})
        return response_type(value="Fresh Person")


class Agent:
    """Follows only a withheld reply's named sources and its grant repair template."""

    def __init__(self, session, person):
        self.session, self.person = session, person
        self.withheld, self.grants = [], []

    async def call(self, tool, arguments):
        return await call(self.session, tool, arguments)

    async def grant_from(self, withheld):
        assert withheld["ok"] is False and withheld["completion_state"] == "blocked-escalated", withheld
        assert withheld["repair"]["by"] == "person", withheld
        template = withheld["repair"]["call"]
        found = WITHHELD.search(withheld["error"])
        assert found and template["tool"] == "g6_cloud_grant", withheld
        for source in found["sources"].split(", "):
            arguments = {**template["arguments"], "source": source, "provider": found["provider"]}
            assert set(arguments) == set(template["arguments"]), (template, arguments)
            before = len(self.person.dialogs)
            granted = await self.call(template["tool"], arguments)
            assert granted["ok"] and granted["result"]["status"] == "granted", granted
            self.grants.append(source)
            assert len(self.person.dialogs) == before + 1, self.person.dialogs
            dialog = self.person.dialogs[-1]
            assert source in dialog["message"] and found["provider"] in dialog["message"], dialog
            assert "cannot be recalled" in dialog["message"] and dialog["fields"] == ["value"], dialog

    async def shared(self, tool, arguments):
        before = len(self.person.dialogs)
        reply = await self.call(tool, arguments)
        if reply.get("cloud_consent_code") == CONSENT:
            # A later call in this same fresh home must reuse the person's grant.
            assert not self.grants, ("asked again after consent", len(self.person.dialogs), reply)
            self.withheld.append(reply)
            await self.grant_from(reply)
            reply = await self.call(tool, arguments)
            assert reply.get("cloud_consent_code") != CONSENT, (len(self.person.dialogs), reply)
        else:
            assert len(self.person.dialogs) == before, self.person.dialogs
        assert len(self.person.dialogs) == len(self.grants), (self.person.dialogs, self.grants)
        return reply


@asynccontextmanager
async def fresh_client():
    person = ScriptedPerson()
    async with Client(build_server(), client_info=Implementation(name="claude-code", version="test"),
                      elicitation_handler=person) as session:
        yield Agent(session, person)


async def describe(client):
    return await client.call("g6_describe", {"component": "optimisation"})


async def invoke(client, op, params):
    return await client.shared("g6_invoke", {
        "component": "optimisation", "op": op, "params_json": json.dumps(params)})


def roster_from_skill(info):
    blocks = re.findall(r"```python\n(# weekly-roster\n.*?)```", info["skill"], re.DOTALL)
    assert len(blocks) == 1, "describe must carry the executable weekly-roster worked example"
    namespace = {}
    exec(blocks[0], namespace)  # trusted shipped documentation, no model or caller code
    return namespace["roster"]


def test_plain_request_selects_integer_optimisation_with_runnable_template():
    async def run():
        async with fresh_client() as client:
            selected = await client.call("g6_select", {"task": TASK})
            candidates = [c for c in selected["candidates"][:3]
                          if c["call"].get("arguments", {}).get("component") == "optimisation"
                          and c["call"]["arguments"].get("op") in ("solve_cp", "solve_mip")]
            assert candidates, selected["candidates"][:3]
            candidate = candidates[0]
            info = await describe(client)
            examples = dict(skill_examples(info["skill"]))
            args = candidate["call"]["arguments"]
            assert json.loads(args["params_json"]) == examples[args["op"]]
            reply = await client.shared(candidate["call"]["tool"], args)
            assert len(client.withheld) == 1
            first = client.withheld[0]
            assert first["ok"] is False and first["cloud_consent_code"] == CONSENT, first
            assert first["completion_state"] == "blocked-escalated", first
            assert first["repair"]["call"]["tool"] == "g6_cloud_grant" and first["repair"]["by"] == "person"
            named = WITHHELD.search(first["error"])["sources"].split(", ")
            assert client.grants == named and len(client.person.dialogs) == len(named)
            assert reply["ok"] and reply["result"]["check"]["passed"], reply
            # Now adapt the returned shape to the person's actual task, once.
            roster = roster_from_skill(info)
            assert set(roster) <= set(examples[args["op"]])
            dialogs = len(client.person.dialogs)
            answer = await client.shared(candidate["call"]["tool"], {
                **args, "params_json": json.dumps(roster)})
            assert len(client.person.dialogs) == dialogs, client.person.dialogs
            result = answer["result"]
            assert answer["ok"] and result["check"]["passed"], answer
            assert result["objective"] == result["bound"] and result["gap"] == 0
            for row in roster["constraints"]:
                assert repr(row["name"]) in " ".join(result["check"]["checked"])
            assert "proved optimal by the solver (" in result["warning_card"]["message"]
            assert len([n for n, v in result["solution"]["values"].items() if n.startswith("x_") and v == 1]) == 14
    asyncio.run(run())


@pytest.mark.parametrize("op", OPS)
def test_every_op_has_a_copyable_checked_example(op):
    from g6.skills import corpus

    async def run():
        async with fresh_client() as client:
            info = await describe(client)
            examples = dict(skill_examples(info["skill"]))
            assert op in examples, f"missing ready-to-copy example for {op}"
            entry = next(e for e in corpus.entries() if e["id"] == f"op:optimisation.{op}")
            assert json.loads(entry["call"]["arguments"]["params_json"]) == examples[op]
            help_reply = await invoke(client, "help", {})
            assert help_reply["result"]["examples"][op] == examples[op]
            reply = await invoke(client, op, examples[op])
            assert reply["ok"] and reply["result"]["check"]["passed"], reply
            assert reply["result"]["completion_state"] == "qualified-draft"
            if op == "solve_lp":
                result = reply["result"]
                assert result["check"]["certificate"] == "duals"
                assert "duals" in result["warning_card"]["message"]
                assert "which G6 checked" in result["warning_card"]["message"]
    asyncio.run(run())


@pytest.mark.parametrize("op,solver", [("solve_cp", "CP-SAT"), ("solve_mip", "SCIP")])
def test_documented_roster_solves_first_call_and_names_every_checked_rule(op, solver):
    async def run():
        async with fresh_client() as client:
            info = await describe(client)
            roster = roster_from_skill(info)
            template = dict(skill_examples(info["skill"]))[op]
            assert set(roster) <= set(template), "worked example must use documented input fields"
            reply = await invoke(client, op, roster)
            assert reply["ok"], reply
            result = reply["result"]
            assert result["check"]["passed"] and result["optimal"] is True, result
            values = result["solution"]["values"]
            # Inspect the actual roster independently of G6's checker.
            for shift in range(7):
                assert sum(values[f"x_{p}_{shift}"] for p in range(5)) == 2
            for person in range(5):
                assigned = [values[f"x_{person}_{s}"] for s in range(7)]
                assert sum(assigned) <= 5
                assert all(a + b <= 1 for a, b in zip(assigned, assigned[1:]))
                assert values[f"ot_{person}"] == max(0, sum(assigned) - 2)
            assert values["x_0_0"] == 0  # unavailable
            assert result["objective"] == sum((p + 1) * values[f"ot_{p}"] for p in range(5))
            checked = " ".join(result["check"]["checked"])
            for row in roster["constraints"]:
                assert repr(row["name"]) in checked, row["name"]
            message = result["warning_card"]["message"]
            assert f"proved optimal by the solver ({solver}), gap 0" in message
            assert f"bound ({result['bound']:g})" in message
            assert result["gap"] == 0 and result["bound"] == result["objective"]
            assert result["completion_state"] == "qualified-draft"
    asyncio.run(run())


def test_fixed_bad_roster_is_refuted_with_the_broken_rule_name():
    from g6.optimisation.checks import check_cp
    from g6.optimisation.envelope import finish
    from g6.optimisation.schema import CpProblem

    async def run():
        async with fresh_client() as client:
            roster = roster_from_skill(await describe(client))
            reply = await invoke(client, "solve_cp", roster)
            result = reply["result"]
            bad = copy.deepcopy(result["solution"]["values"])
            # Keep the assignment fixed, but break exactly the named coverage row.
            person = next(p for p in range(5) if bad[f"x_{p}_0"] == 1)
            bad[f"x_{person}_0"] = 0
            check = check_cp(CpProblem.model_validate(roster), bad, result["objective"], result["bound"])
            assert not check.passed and any("coverage_0" in f for f in check.failures)
            refused = finish("solve_cp", engine="CP-SAT", solution={"values": bad}, check=check)
            assert refused.completion_state == "blocked-escalated"
            assert "coverage_0" in refused.reason and not refused.solution
    asyncio.run(run())


def test_documented_impossible_roster_names_checked_minimal_clash_through_mcp():
    async def run():
        async with fresh_client() as client:
            info = await describe(client)
            blocks = re.findall(r"```python\n(# impossible-roster\n.*?)```", info["skill"], re.DOTALL)
            assert len(blocks) == 1, "describe must carry the impossible-roster worked example"
            namespace = {}
            exec(blocks[0], namespace)  # trusted shipped documentation
            reply = await invoke(client, "solve_cp", namespace["impossible"])
            assert not reply["ok"], reply
            result = reply["result"]
            assert result["code"] == "G6_E_OPTIM_INFEASIBLE"
            clash = result["certificate"]["infeasibility"]
            assert {row["name"] for row in clash["constraints"]} == {"coverage_monday", "availability_monday"}
            assert clash["subset_infeasible"] is True and clash["minimal"] is True
            assert not clash["unfinished"]
            for phrase in ("coverage_monday", "availability_monday", "fresh solve", "minimal", "relax one"):
                assert phrase in result["reason"]
            assert result["completion_state"] == "blocked-escalated"
    asyncio.run(run())


@pytest.mark.parametrize("params", [{"variables": []}, {"variables": {"x": {}},
                                                        "constraints": [{"terms": {"x": 1}}]}])
def test_malformed_input_repair_points_to_the_ops_own_example(params):
    async def run():
        async with fresh_client() as client:
            refused = await invoke(client, "solve_cp", params)
            repair = refused["repair"]
            assert repair["fix_by"] == "input", refused
            assert repair["by"] == "agent", refused
            assert "example" in repair["step"] and "solve_cp" in repair["step"], repair
            assert repair["call"] == {"tool": "g6_invoke", "arguments": {
                "component": "optimisation", "op": "help", "params_json": "{}"}}
            help_reply = await client.shared(repair["call"]["tool"], repair["call"]["arguments"])
            fixed = await invoke(client, "solve_cp", help_reply["result"]["examples"]["solve_cp"])
            assert fixed["ok"] and fixed["result"]["check"]["passed"], fixed
    asyncio.run(run())
