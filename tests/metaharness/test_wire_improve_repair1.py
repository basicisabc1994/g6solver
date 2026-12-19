# SPDX-License-Identifier: Apache-2.0
"""Repair 1: project-bound strategy credit and structured invalid-workflow refusals."""
import shutil
from dataclasses import dataclass, replace

import pytest

from g6.invariants import check_envelope
from g6.metaharness import level2
from g6.metaharness.surface import Surface
from . import _rig as rig


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")


@dataclass
class Fixed:
    name: str
    prompt: str

    def propose(self, view, runner):
        return [{"routing": {"answer": "local"}, "prompt": self.prompt}]


@pytest.fixture
def approved_project(tmp_path):
    wf, _ = rig.build(7)
    careful = Fixed("careful", "CAREFUL: add the two numbers digit by digit.")
    brief = Fixed("brief", "Be brief.")
    surface = Surface({"arith": {"workflow": wf, "workspace": tmp_path / "a", "clock": rig.Clock(),
                                "strategies": [careful, brief]}})
    mh = surface.harness("arith")
    mh.confirm("Ada")
    proposal = surface.propose("arith", session="a")["proposal_digests"][0]
    report = surface.evaluate("arith", proposal)
    decision = surface.decide("arith", report["report_digest"], proposal)
    assert surface.approve("arith", decision["decision_digest"], session="a", answer="Ada")["head_version"] == 1
    mh.propose(brief)
    return surface, wf, careful, brief


def test_foreign_activation_has_no_credit_and_cannot_displace_the_declared_first_arm(tmp_path, approved_project):
    source, wf, careful, brief = approved_project
    assert level2.credit(source.harness("arith"))["careful"]["approved"] == 1
    shutil.copytree(tmp_path / "a", tmp_path / "b")
    copied = Surface({"arith": {"workflow": wf, "workspace": tmp_path / "b", "clock": rig.Clock(),
                               "strategies": [brief, careful]}})
    mh = copied.harness("arith")
    assert mh.confirm("Bob")["head_version"] == 0
    assert level2.credit(mh)["careful"]["approved"] == 0
    result = copied.propose("arith", session="b")
    assert result["strategy_choice"]["chosen"] == "brief"
    assert result["strategy_choice"]["credit"]["careful"]["approved"] == 0
    assert check_envelope(result) == []


def test_activation_credit_is_bound_to_its_recorded_workflow(approved_project):
    source, wf, _, _ = approved_project
    mh = source.harness("arith")
    mh.workflow = replace(wf, name="another-workflow")
    assert level2.credit(mh)["careful"]["approved"] == 0


def assert_invalid(reply):
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= reply.keys()
    assert check_envelope(reply) == []


def test_propose_preserves_the_invalid_ledger_refusal(tmp_path):
    wf, _ = rig.build(7)
    workspace = tmp_path / "invalid"
    workspace.mkdir()
    (workspace / "ledger.jsonl").write_text("{broken ledger\n", encoding="utf-8")
    surface = Surface({"arith": {"workflow": wf, "workspace": workspace,
                                "strategy": Fixed("careful", "CAREFUL")}})
    assert_invalid(surface.propose("arith", session="repair1"))


@pytest.mark.parametrize("entry", [None, {"workflow": None}, {"workflow": "invalid"}, {}])
def test_propose_returns_an_envelope_for_a_malformed_workflow_entry(tmp_path, entry):
    surface = Surface({"arith": entry}, workflow_root=tmp_path / "workflows")
    assert_invalid(surface.propose("arith", session="repair1"))


@pytest.mark.parametrize("changes", [{"suite": None}, {"task": None}, {"task": "no input placeholder"}])
def test_propose_returns_an_envelope_for_malformed_workflow_fields(tmp_path, changes):
    wf, _ = rig.build(7)
    surface = Surface({"arith": {"workflow": replace(wf, **changes), "workspace": tmp_path / "ws",
                                "strategy": Fixed("careful", "CAREFUL")}})
    assert_invalid(surface.propose("arith", session="repair1"))


@pytest.mark.parametrize("strategies", [[None], ["invalid"], {"careful": {}}, 42])
def test_propose_returns_an_envelope_for_malformed_strategies(tmp_path, strategies):
    wf, _ = rig.build(7)
    surface = Surface({"arith": {"workflow": wf, "workspace": tmp_path / "ws", "strategies": strategies}})
    surface.harness("arith").confirm("Ada")
    assert_invalid(surface.propose("arith", session="repair1"))
