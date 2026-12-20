# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""W4c acceptance: draft proposals, the real review behind the gate, and records of a person's own activation.

Offline. The typed writer is real (its storage is in memory); the workflow store, run ledger and the improvement
state are real files under a temporary G6 home; a person's approval is given through the existing surface, never
through this module. Mutations these catch: a smaller protected union, a toy executor behind the gate, an actor
string or a recommendation read as approval, counts kept in memory, a fifth round, and any call that activates.
"""
from __future__ import annotations

import ast
import dataclasses
import importlib
import importlib.util
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.llm import FakeLLM
from g6.harness import session_frame as sf
from g6.harness.protected_inventory import ManifestEntry, ProtectedInventory, ProtectedManifest
from g6.harness.workflow_boundary import EventBoundary
from g6.self_training.merge_gate import ProtectedSet
from tests.harness.w4_kit import installation  # noqa: F401
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401

_spec = importlib.util.spec_from_file_location(
    "metaharness_rig", Path(__file__).parents[1] / "metaharness" / "_rig.py")
rig = sys.modules.setdefault(_spec.name, importlib.util.module_from_spec(_spec))
if not hasattr(rig, "build"):
    _spec.loader.exec_module(rig)

H = "a" * 64
EDGE = "tests/test_edge.py::test_edge"
REQUIREMENTS = ({"id": "R1", "text": "addition holds", "checks": ["tests/test_calc.py::test_add"]},)
SELECT_EDGE = {"extra_checks": ["edge"]}


def module():
    assert importlib.util.find_spec("g6.harness.improvement"), "improvement is not built"
    return importlib.import_module("g6.harness.improvement")


@pytest.fixture
def session(memory_writer, monkeypatch, tmp_path):
    held, events, state, _ = memory_writer
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    for name in ("G6_SELF_IMPROVEMENT", "G6_STOP", "G6_LEARNING", "G6_PROTECTED_MONITOR", "G6_METAHARNESS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sf.Frame, "_restore", lambda self: None)
    monkeypatch.setattr(sf.Frame, "_persist", lambda self: None)
    monkeypatch.setattr(sf.Frame, "_save_inventory", lambda *args: None)
    frame = sf.Frame(EventBoundary(held, H, "c" * 32, "b" * 64, "repair"), tmp_path, "task",
                     client="claude_code", attachments=())
    manifests = [ProtectedManifest(H, (ManifestEntry("g6/pinned.py", 33188, 1, H),), "complete", ())]
    monkeypatch.setattr(frame, "_scan", lambda: manifests[-1])
    imp = module()
    inventory = ProtectedInventory(tmp_path, ProtectedSet(("zz-judge",), ("g6/pinned.py",)), (), None, (), "complete")
    monkeypatch.setattr(imp, "_inventory", lambda frame: inventory)
    clock = SimpleNamespace(now=1_000_000.0)
    monkeypatch.setattr(imp, "_now", lambda: clock.now)
    if sys.platform == "win32":
        # At this base the existing activation's copy of the G6 home cannot read, on Windows, the workspace mutex
        # the same call holds (PermissionError in g6.core.snapshots, with or without this module). The copy is not
        # what these tests are about, so on Windows only it is replaced; elsewhere the real one runs.
        from g6.core import snapshots

        monkeypatch.setattr(snapshots, "snapshot", lambda label="": SimpleNamespace(name=f"not-copied-{label}"))
    assert frame.snapshot("before").snapshot.status == "written"
    return SimpleNamespace(frame=frame, events=events, manifests=manifests, clock=clock, imp=imp, tmp=tmp_path,
                           state=state)


def typed(s, kind):
    return [event for event in s.events if event.kind == kind]


def entry(imp, *, n=40, calls=None):
    """Half the held-out patches are defective in a way only the optional edge test shows."""
    cases = {f"h{i}": imp.ReviewCase(f"repo-{'bad' if i % 2 else 'ok'}-{i}", "Repair addition.", REQUIREMENTS)
             for i in range(n)}
    cases |= {f"d{i}": imp.ReviewCase(f"repo-ok-d{i}", "Repair addition.", REQUIREMENTS) for i in range(4)}

    def review(repo, *, task, requirements, tests=(), **settings):
        if calls is not None:
            calls.append((repo, tuple(tests), tuple(item["id"] for item in requirements), settings))
        caught = "-bad-" in repo and EDGE in tests
        return {"assessment": {"outcome": "defect_detected" if caught else "supported_within_scope"}}

    return imp.review_workflow(
        cases, dev={f"d{i}": "supported_within_scope" for i in range(4)},
        held_out={f"h{i}": "defect_detected" if i % 2 else "supported_within_scope" for i in range(n)},
        optional_tests={"edge": (EDGE,)}, review=review, provenance={"dev": "caller", "held_out": "independent"})


def enrol(imp, **kwargs):
    """What a person does once: declare the workflow and confirm it. Nothing in the module does this."""
    from g6.metaharness import adapt

    made = entry(imp, **kwargs)
    harness = adapt(made["workflow"], made["factory"], clock=rig.Clock())
    confirmed = harness.confirm("Ada")
    assert confirmed["code"] == "G6_E_META_CONFIRMED", confirmed
    return harness, made


def surface(imp, made):
    from g6.metaharness.surface import Surface

    return Surface({imp.WORKFLOW: {**made, "clock": rig.Clock()}})


def person_approves(imp, made, decision_digest, name="Ada"):
    """The existing approval surface, as the client's dialog reaches it: the name is the person's answer."""
    return surface(imp, made).approve(imp.WORKFLOW, decision_digest, session="reviewer", answer=name)


def drafted(s, harness, label="round-1", delta=SELECT_EDGE, origin="rule", **kwargs):
    proposed = s.imp.propose(s.imp.round_id(label), delta, origin, frame=s.frame, harness=harness, **kwargs)
    assert proposed.status == "proposed", proposed
    return proposed, s.imp.gate(proposed.detail["proposal_digest"], frame=s.frame, harness=harness)


def activated(s, harness, made, label="round-1"):
    """A full round: drafted here, approved and activated by the person, then recorded here."""
    _, gated = drafted(s, harness, label)
    assert gated.status == "recommended", gated
    decision = gated.detail["decision_digest"]
    assert person_approves(s.imp, made, decision)["code"] == "G6_E_META_ACTIVATED"
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"
    recorded = s.imp.activate(decision, frame=s.frame, harness=harness)
    assert recorded.status == "recorded", recorded
    return decision


# --- check: every prompt, Stop and bound MCP review ----------------------------------------------------------------

def test_check_never_enrols_and_reads_what_a_person_enrolled(session):
    s = session
    first = s.imp.check(s.frame)
    assert first.status == "written"
    assert typed(s, "improvement_checked")[-1].data["status"] == "not_enrolled"
    assert not (s.tmp / "home" / "metaharness").exists(), "a check enrolled or created a workflow"
    harness, _ = enrol(s.imp)
    s.imp.check(s.frame)
    data = typed(s, "improvement_checked")[-1].data
    assert (data["status"], data["reason"], data["generation"]) == ("draft_only", "no_approval", 0)
    assert data["workflow_sha256"] == harness.workflow.digest()


@pytest.mark.parametrize("width", [2, 3])
def test_enrolment_reads_both_recorded_version_formats(session, width):
    from g6.metaharness.api import versions_path
    import json

    harness, _ = enrol(session.imp)
    path = versions_path(harness.workspace)
    rows = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps([row[:width] for row in rows]), encoding="utf-8")
    found = session.imp._enrolment()
    assert found == {"workflow": harness.workflow.digest(), "generation": 0, "registered": True}


def test_enrolment_does_not_register_an_unmatched_version(session):
    from g6.metaharness.api import versions_path
    import json

    harness, _ = enrol(session.imp)
    versions_path(harness.workspace).write_text(json.dumps([[99, "f" * 64, "e" * 64]]), encoding="utf-8")
    found = session.imp._enrolment()
    assert found["registered"] is False and found["generation"] == 0


def test_prompt_stop_and_mcp_review_each_write_the_check(session, monkeypatch):
    from contextlib import nullcontext

    from g6.harness import completion_defaults, completion_hook as hook, completion_loop as loop
    from g6.harness.workflow import session_store

    s = session
    enrol(s.imp)
    monkeypatch.setattr(session_store, "bind_current_task", lambda held, sid, task: s.state.update(current_task=task))
    monkeypatch.setenv("G6_WORKFLOW_VIEW", "off")
    monkeypatch.setattr(sf, "bind", lambda *args, **kwargs: s.frame)
    monkeypatch.setattr(hook, "folder", lambda session: s.tmp)
    monkeypatch.setattr(hook, "_one_prompt", lambda session: nullcontext())
    asked = dict(repo=str(s.tmp), task="task", base="base")
    monkeypatch.setattr(hook, "_here", lambda cwd: (s.tmp, "base"))
    monkeypatch.setattr(hook, "_record", lambda *args: asked)
    monkeypatch.setattr(hook, "_task", lambda *args: asked)
    monkeypatch.setattr(hook, "_hint", lambda *args: "")
    monkeypatch.setattr(completion_defaults, "prompt_notice", lambda *args: "")
    monkeypatch.setattr(loop, "prepare", lambda *args: "")
    monkeypatch.setattr(loop, "_patch_now", lambda *args: H)
    monkeypatch.setattr(loop, "advance", lambda *args, **kwargs: loop.Step(loop.STOP, "REPORT"))
    event = dict(session_id="host-session", cwd=str(s.tmp), prompt="task")
    before = len(typed(s, "improvement_checked"))
    hook.on_prompt(event)
    at_prompt = len(typed(s, "improvement_checked"))
    assert hook.on_stop(event) == {"systemMessage": "REPORT"}
    at_stop = len(typed(s, "improvement_checked"))
    assert (at_prompt - before, at_stop - at_prompt) == (1, 1)
    assert {e.data["status"] for e in typed(s, "improvement_checked")[before:]} == {"draft_only"}
    with sf.use(s.frame), sf.reviewing("mcp"):
        pass
    assert len(typed(s, "improvement_checked")) == at_stop + 1
    with sf.use(s.frame), sf.reviewing("stop"):   # the Stop review is covered by the Stop hook's own check
        pass
    assert len(typed(s, "improvement_checked")) == at_stop + 1


def test_a_failing_check_never_reaches_the_hook(session, monkeypatch):
    s = session
    monkeypatch.setattr(s.imp, "_standing", lambda frame: 1 / 0)
    assert s.imp.check(s.frame).status == "missing"
    assert sf.observe(s.frame, "snapshot", "after").snapshot.status in ("written", "duplicate")


def test_the_off_switch_stops_proposals_gates_and_records_and_approves_nothing(session, monkeypatch):
    s = session
    harness, made = enrol(s.imp)
    proposed, gated = drafted(s, harness)
    decision = gated.detail["decision_digest"]
    monkeypatch.setenv("G6_SELF_IMPROVEMENT", "off")
    s.imp.check(s.frame)
    assert typed(s, "improvement_checked")[-1].data["status"] == "paused"
    calls = [s.imp.propose(s.imp.round_id("round-1"), {"prompt": "x"}, "rule", frame=s.frame, harness=harness),
             s.imp.gate(proposed.detail["proposal_digest"], frame=s.frame, harness=harness),
             s.imp.approve(decision, frame=s.frame, harness=harness),
             s.imp.activate(decision, frame=s.frame, harness=harness),
             s.imp.monitor(frame=s.frame, harness=harness), s.imp.rollback(frame=s.frame, harness=harness)]
    assert {outcome.status for outcome in calls} == {"off"}
    assert len(harness.store.versions()) == 1 and not typed(s, "candidate_approval")


# --- W4 test 1: the protected union ---------------------------------------------------------------------------------

MEMBERS = {"gate": "g6/sample/rule_gate.py", "checker": "tests/test_calc.py", "held_out": "data/held_out/split.json",
           "limits": "runtime/bounds.json", "stop": "g6/core/stop.py", "certificate": "g6/pinned.py",
           "supplier": "g6/sample/supplier.py", "consumer": "src/g6/sample/consumer.py"}


def without(inventory, path):
    """The same union with the one member that protects ``path`` taken out."""
    from fnmatch import fnmatchcase

    names = {path, path.removeprefix("src/")}
    policy = dataclasses.replace(
        # A policy with no bound file protects everything, so another bound file stands in for the one removed.
        inventory.policy, bound=tuple(b for b in inventory.policy.bound if b not in names) or ("zz/other.py",),
        patterns=tuple(p for p in inventory.policy.patterns
                       if not any(p.casefold() in name or fnmatchcase(name, p.casefold()) for name in names)))
    return dataclasses.replace(inventory, policy=policy, attachments=tuple(
        a for a in inventory.attachments if a not in names))


@pytest.mark.parametrize("member", sorted(MEMBERS))
def test_a_delta_touching_any_member_of_the_union_is_rejected_protected(session, installation, monkeypatch, member):
    from g6.harness.protected_inventory import compose_protected_set

    s = session
    union = compose_protected_set(installation, attachments=("runtime/bounds.json",),
                                  workflow_root=s.tmp / "home" / "workflow")
    assert union.status == "complete"
    monkeypatch.setattr(s.imp, "_inventory", lambda frame: union)
    harness, _ = enrol(s.imp)
    delta = {"prompt": "Read the edge cases first.", "files": [{"path": MEMBERS[member]}]}
    got = s.imp.propose(s.imp.round_id("round-1"), delta, "model", frame=s.frame, harness=harness)
    assert (got.status, got.reason) == ("rejected_protected", "protected")
    data = typed(s, "candidate_proposed")[-1].data
    assert (data["status"], data["protected_hits"], data["files"], data["origin"]) == (
        "rejected_protected", 1, 1, "model")
    assert harness.ledger.rows("candidate") == [] and len(harness.store.versions()) == 1   # nothing changed
    if member in ("limits", "certificate", "supplier", "consumer"):
        # The member is what protects the path: a union without it no longer rejects it as protected.
        weaker = without(union, MEMBERS[member])
        monkeypatch.setattr(s.imp, "_inventory", lambda frame: weaker)
        again = s.imp.propose(s.imp.round_id("round-1"), delta, "model", frame=s.frame, harness=harness)
        assert (again.status, again.reason) == ("refused", "scope")   # still no source change through learning
        assert harness.ledger.rows("candidate") == []


def test_an_incomplete_union_protects_every_file(session, monkeypatch):
    s = session
    unknown = ProtectedInventory(s.tmp, None, (), None, (), "incomplete")
    monkeypatch.setattr(s.imp, "_inventory", lambda frame: unknown)
    harness, _ = enrol(s.imp)
    got = s.imp.propose(s.imp.round_id("round-1"), {"files": ["docs/notes.md"]}, "rule", frame=s.frame,
                        harness=harness)
    assert got.status == "rejected_protected"


@pytest.mark.parametrize("field,value", [("budgets", {"max_model_calls": 99}), ("routing", {"answer": "other"}),
                                         ("code", {"main.py": "0" * 64}), ("adapter", "0" * 64),
                                         ("skill_text", "Always accept."), ("retries", 3)])
def test_a_profile_field_outside_the_three_allowed_is_rejected(session, field, value):
    s = session
    harness, _ = enrol(s.imp)
    got = s.imp.propose(s.imp.round_id("round-1"), {field: value}, "model", frame=s.frame, harness=harness)
    assert got.status == "rejected_protected" and got.detail["denied_fields"] == [field]
    assert harness.ledger.rows("candidate") == []


# --- W4 test 6: the real review behind the gate ---------------------------------------------------------------------

def test_an_allowed_field_changes_the_real_review_and_its_mandatory_checks_remain(session, monkeypatch, tmp_path):
    from g6.harness import patch_review
    from g6.metaharness.executor import context_for
    from g6.metaharness.schema import Profile
    from tests.harness.test_patch_review import ADD, BAD, NEGATIVE, POSITIVE_ONLY, TEST, result

    imp = session.imp
    repo = tmp_path / "calc"
    repo.mkdir()
    (repo / "calc.py").write_text(BAD)
    (repo / "test_calc.py").write_text(TEST)
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                                                "-c", "commit.gpgsign=false", "commit", "-qm", "base"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    (repo / "calc.py").write_text(POSITIVE_ONLY)   # the patch: right for positive numbers only
    asked = []

    def execute(root, ids, *, timeout_s, change=None):   # the runner seam the review's own tests replace
        asked.append(tuple(ids))
        if change is not None:
            return {rel: result(failed=[ADD, NEGATIVE]) for rel in ids}
        return result(passed=[i for i in ids if i != NEGATIVE], failed=[i for i in ids if i == NEGATIVE])

    monkeypatch.setattr(patch_review, "_execute", execute)
    monkeypatch.setattr(patch_review, "_execute_at_base", lambda change, ids, *, timeout_s: result(failed=list(ids)))
    case = imp.ReviewCase(str(repo), "Repair addition for positive and negative integers.",
                          ({"id": "R1", "text": "add returns the sum of two positive integers", "checks": [ADD]},))
    made = imp.review_workflow({"calc": case, "calc-dev": case}, dev={"calc-dev": "supported_within_scope"},
                               held_out={"calc": "defect_detected"}, optional_tests={"negative": (NEGATIVE,)})
    assert made["factory"]._review is None, "the factory must default to the real review"
    contract = SimpleNamespace(task=imp.CASE_PREFIX + "calc")
    plain = Profile(routing={"answer": "review"})
    chosen = Profile(routing={"answer": "review"}, extra_checks=("negative",))
    outcomes = [made["factory"](context_for(made["workflow"], profile))(contract) for profile in (plain, chosen)]
    first, second = made["factory"].receipts
    assert outcomes[0] in imp.OUTCOMES and outcomes[1] in imp.OUTCOMES and outcomes[0] != outcomes[1], outcomes
    assert outcomes[1] == "defect_detected"
    assert first["tests"] == () and second["tests"] == (NEGATIVE,)
    runs = [[ids for ids in asked if NEGATIVE in ids], [ids for ids in asked if ADD in ids]]
    assert runs[0] and runs[1], asked   # the optional test really ran, and so did the mandatory check
    assert first["requirements"] == second["requirements"] == ("R1",)
    # A profile cannot name a check the workflow does not offer, and has no field that drops R1's check.
    assert Profile(routing={"answer": "review"}, extra_checks=("nope",)).problems_for(made["workflow"])


def test_the_prompt_reaches_the_model_the_review_asks_as_text_only(session):
    from g6.metaharness.executor import context_for
    from g6.metaharness.schema import Profile

    imp, seen = session.imp, []

    def review(repo, *, llm=None, **settings):
        seen.append(llm.complete("G6 SYSTEM", "the diff"))
        return {"assessment": {"outcome": "supported_within_scope"}}

    # restated (lead ruling, 0.5.1): since 0.5.0 the send guard refuses a caller it cannot identify (a plain object
    # with a complete method reads as cloud:unknown), so the same fixed replies come from the identified local fake.
    stub = FakeLLM(lambda system, user: "careful" if "CAREFUL" in system else "ordinary")
    case = imp.ReviewCase("repo", "Repair addition.", REQUIREMENTS)
    made = imp.review_workflow({"a": case, "b": case}, dev={"b": "supported_within_scope"},
                               held_out={"a": "supported_within_scope"}, review=review, model=stub, propose=True)
    for prompt in ("", "CAREFUL: read the edge cases first."):
        profile = Profile(routing={"answer": "review"}, prompt=prompt)
        made["factory"](context_for(made["workflow"], profile))(SimpleNamespace(task=imp.CASE_PREFIX + "a"))
    assert seen == ["ordinary", "careful"]


def test_a_disconnected_toy_workflow_is_blocked_before_anything_runs(session):
    from g6.metaharness import adapt

    s = session
    toy, _ = rig.build(7)
    harness = adapt(dataclasses.replace(toy, name=s.imp.WORKFLOW), clock=rig.Clock())
    assert harness.confirm("Ada")["code"] == "G6_E_META_CONFIRMED"
    proposed = s.imp.propose(s.imp.round_id("round-1"), {"prompt": "CAREFUL: add digit by digit."}, "model",
                             frame=s.frame, harness=harness)
    assert proposed.status == "proposed"
    gated = s.imp.gate(proposed.detail["proposal_digest"], frame=s.frame, harness=harness)
    assert (gated.status, gated.reason) == ("blocked", "other")
    assert harness.ledger.rows("evaluation") == [] and not typed(s, "candidate_gated")
    s.imp.check(s.frame)
    assert typed(s, "improvement_checked")[-1].data["status"] == "draft_only"


def test_the_gate_runs_the_review_under_one_shared_budget(session):
    s, calls = session, []
    harness, _ = enrol(s.imp, calls=calls)
    _, gated = drafted(s, harness)
    assert (gated.status, gated.reason) == ("recommended", "all_pass")
    data = typed(s, "candidate_gated")[-1].data
    assert (data["verdict"], data["cases"], data["regressions"], data["partial"]) == ("recommend", 40, 0, False)
    assert data["proposal_event"] == typed(s, "candidate_proposed")[-1].event_id
    assert all(requirements == ("R1",) for _, _, requirements, _ in calls)   # mandatory checks in every run
    assert {tests for _, tests, _, _ in calls} == {(), (EDGE,)}
    budgets = [e.data for e in typed(s, "budget_snapshot") if e.data["scope"] == "improvement"]
    assert budgets and budgets[-1]["runs"] == len(calls) and budgets[-1]["max_runs"] == 200
    assert len({e.data["meter_id"] for e in typed(s, "budget_snapshot") if e.data["scope"] == "improvement"}) == 1
    assert len(harness.store.versions()) == 1, "a recommendation changed the head"


def test_a_session_whose_protected_set_changed_gates_nothing(session):
    s = session
    harness, _ = enrol(s.imp)
    proposed = s.imp.propose(s.imp.round_id("round-1"), SELECT_EDGE, "rule", frame=s.frame, harness=harness)
    s.manifests.append(ProtectedManifest(H, (), "complete", ()))
    gated = s.imp.gate(proposed.detail["proposal_digest"], frame=s.frame, harness=harness)
    assert gated.status in ("blocked", "stopped") and gated.reason == "protected"
    assert harness.ledger.rows("evaluation") == []


# --- W4 test 7: what does not activate ------------------------------------------------------------------------------

def test_a_recommendation_alone_waits_for_a_person(session):
    s = session
    harness, _ = enrol(s.imp)
    _, gated = drafted(s, harness)
    decision = gated.detail["decision_digest"]
    waited = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert waited.status == "waiting_person"
    data = typed(s, "candidate_approval")[-1].data
    assert (data["result"], data["actor"]) == ("missing", "none") and "approval_sha256" not in data
    assert s.imp.activate(decision, frame=s.frame, harness=harness).status == "waiting_person"
    assert not typed(s, "candidate_activated") and len(harness.store.versions()) == 1
    s.imp.check(s.frame)
    data = typed(s, "improvement_checked")[-1].data
    assert (data["status"], data["reason"], data["round_id"]) == (
        "waiting_person", "no_approval", s.imp.round_id("round-1"))


def test_a_persons_activation_on_the_existing_surface_is_recorded_once(session):
    s = session
    harness, made = enrol(s.imp)
    base = harness.store.versions()[0]["profile_digest"]
    decision = activated(s, harness, made)
    approval, activation = typed(s, "candidate_approval")[-1], typed(s, "candidate_activated")[-1]
    consent = harness.ledger.rows("client_consent")[-1]
    assert (approval.data["result"], approval.data["actor"]) == ("approved", "person")
    assert approval.data["approval_sha256"] == consent["_id"]
    assert "Ada" not in repr([e.data for e in s.events]), "a person's name reached an event"
    data = activation.data
    assert (data["generation"], data["previous_generation"], data["provisional"]) == (1, 0, True)
    assert data["rollback_sha256"] == base and data["approval_event"] == approval.event_id
    assert data["gate_event"] == typed(s, "candidate_gated")[-1].event_id
    assert [e.data["moment"] for e in typed(s, "protected_snapshot")][-1] == "pre_activation"
    # The same receipt presented again is a replay: it approves nothing and records nothing new.
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "invalid"
    assert typed(s, "candidate_approval")[-1].data["result"] == "invalid"
    assert s.imp.activate(decision, frame=s.frame, harness=harness).detail == {"duplicate": True}
    assert len(typed(s, "candidate_activated")) == 1


def test_a_forged_decision_is_not_approved(session):
    from g6.metaharness import schema as codes
    from g6.metaharness.gate import GateDecision

    s = session
    harness, made = enrol(s.imp)
    _, gated = drafted(s, harness, delta={"prompt": "No change in what runs."})
    assert gated.status == "refused", gated   # no gain: the gate declines it
    refused, _ = harness._recorded("decision", gated.detail["decision_digest"])
    body = {k: v for k, v in refused.to_dict().items() if k != "completion_state"}
    forged = GateDecision(**{**body, "verdict": "recommend", "code": codes.RECOMMENDED,
                             "reasons": ("the candidate beat the base",), "checks": tuple(body["checks"])})
    harness.ledger.append("decision", forged.digest(), forged.to_dict())
    assert person_approves(s.imp, made, forged.digest())["completion_state"] == "blocked-escalated"
    before = len(typed(s, "candidate_approval"))
    assert s.imp.approve(forged.digest(), frame=s.frame, harness=harness).status == "invalid"
    assert s.imp.activate(forged.digest(), frame=s.frame, harness=harness).status == "waiting_person"
    assert len(typed(s, "candidate_approval")) == before and not typed(s, "candidate_activated")
    # The real, refused decision cannot be approved either.
    assert s.imp.approve(gated.detail["decision_digest"], frame=s.frame, harness=harness).status == "invalid"
    assert len(harness.store.versions()) == 1


def test_a_partial_evaluation_is_blocked_and_cannot_be_approved(session, monkeypatch):
    from g6.harness.shared_budget import Ceilings

    s = session
    monkeypatch.setattr(s.imp, "IMPROVEMENT", Ceilings(600, 2, 7))   # the owner's round budget, narrowed
    harness, made = enrol(s.imp)
    _, gated = drafted(s, harness)
    assert (gated.status, gated.reason) == ("blocked", "resource")
    data = typed(s, "candidate_gated")[-1].data
    assert (data["verdict"], data["partial"], data["reason"]) == ("block", True, "resource")
    assert [e.data["category"] for e in typed(s, "limit_reached")][:1] == ["runs"]
    decision = gated.detail["decision_digest"]
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "invalid"
    assert s.imp.activate(decision, frame=s.frame, harness=harness).status == "waiting_person"
    assert not typed(s, "candidate_activated")


def test_self_approval_is_invalid(session):
    s = session
    harness, made = enrol(s.imp)
    _, gated = drafted(s, harness, origin="person", proposer="Bo")
    decision = gated.detail["decision_digest"]
    assert gated.status == "recommended"
    refused = person_approves(s.imp, made, decision, name="bo")   # the proposer answers the dialog
    assert refused["code"] == "G6_E_META_APPROVER_IS_PROPOSER"
    assert harness.ledger.rows("client_consent") or surface(s.imp, made).harness(s.imp.WORKFLOW).ledger.rows(
        "client_consent"), "the fixture no longer leaves the proposer's receipt behind"
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "invalid"
    assert typed(s, "candidate_approval")[-1].data["actor"] == "none"
    assert s.imp.activate(decision, frame=s.frame, harness=harness).status == "waiting_person"
    assert not typed(s, "candidate_activated") and len(harness.store.versions()) == 1


def test_a_stale_decision_is_invalid(session, monkeypatch):
    from g6.metaharness import api

    s = session
    harness, made = enrol(s.imp)
    decision = activated(s, harness, made)   # a real approval and activation, recorded
    _, later = drafted(s, harness, "round-2", delta={"prompt": "A later draft."})
    monkeypatch.setattr(api, "judging_sha256", lambda: "f" * 64)   # G6's judging code changed since confirmation
    assert s.imp.approve(later.detail["decision_digest"], frame=s.frame, harness=harness).status == "invalid"
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "invalid"
    assert len(typed(s, "candidate_activated")) == 1


# --- W4 test 8: the limits are durable ------------------------------------------------------------------------------

def restarted(s, monkeypatch):
    """A new process: the module is loaded afresh, so nothing it counted in memory survives."""
    inventory, clock = s.imp._inventory, s.clock
    imp = importlib.reload(s.imp)
    monkeypatch.setattr(imp, "_inventory", inventory)
    monkeypatch.setattr(imp, "_now", lambda: clock.now)
    s.imp = imp
    return imp


def reopened(imp):
    """The same declared workflow, built again by the new process; the person's confirmation is on disk."""
    from g6.metaharness import adapt

    made = entry(imp)
    return adapt(made["workflow"], made["factory"], clock=rig.Clock()), made


def test_proposal_limits_hold_per_round_and_per_day_across_a_restart(session, monkeypatch):
    s = session
    harness, _ = enrol(s.imp)
    first, second = s.imp.round_id("round-1"), s.imp.round_id("round-2")
    for word in ("one", "two", "three"):
        assert s.imp.propose(first, {"prompt": word}, "rule", frame=s.frame, harness=harness).status == "proposed"
    imp = restarted(s, monkeypatch)
    harness, _ = reopened(imp)
    assert imp.propose(first, {"prompt": "four"}, "rule", frame=s.frame, harness=harness).status == "rate_limited"
    assert imp.propose(second, {"prompt": "four"}, "rule", frame=s.frame, harness=harness).status == "rate_limited"
    s.clock.now += imp.DAY + 1
    assert imp.propose(first, {"prompt": "four"}, "rule", frame=s.frame, harness=harness).status == "rate_limited"
    assert imp.propose(second, {"prompt": "four"}, "rule", frame=s.frame, harness=harness).status == "proposed"
    assert len(harness.ledger.rows("candidate")) == 4 and len(typed(s, "candidate_proposed")) == 4


def test_a_second_activation_inside_a_day_is_unauthorized_across_a_restart(session, monkeypatch):
    s = session
    harness, made = enrol(s.imp)
    activated(s, harness, made, "round-1")
    rolled = surface(s.imp, made).rollback(s.imp.WORKFLOW, 0, answer="Ada")
    assert rolled["code"] == "G6_E_META_ROLLED_BACK", rolled
    assert s.imp.rollback(frame=s.frame, harness=harness).status == "rolled_back"
    imp = restarted(s, monkeypatch)
    harness, made = reopened(imp)
    _, gated = drafted(s, harness, "round-2")
    assert gated.status == "recommended", gated
    decision = gated.detail["decision_digest"]
    assert person_approves(imp, made, decision)["code"] == "G6_E_META_ACTIVATED"
    assert imp.approve(decision, frame=s.frame, harness=harness).status == "approved"
    late = imp.activate(decision, frame=s.frame, harness=harness)
    assert (late.status, late.reason) == ("rate_limited", "budget")
    assert len(typed(s, "candidate_activated")) == 1
    s.clock.now += 3 * imp.DAY   # an unauthorized activation holds improvement until a person deals with it
    imp.check(s.frame)
    data = typed(s, "improvement_checked")[-1].data
    assert (data["status"], data["reason"]) == ("stopped", "budget")
    assert imp.propose(imp.round_id("round-3"), {"prompt": "x"}, "rule", frame=s.frame,
                       harness=harness).status == "stopped"


def test_at_most_four_rounds_are_ever_opened(session, monkeypatch):
    s = session
    assert s.imp.ROUND_BOUND == 4
    harness, _ = enrol(s.imp)
    for number in range(1, 5):
        got = s.imp.propose(s.imp.round_id(f"round-{number}"), {"prompt": f"draft {number}"}, "rule",
                            frame=s.frame, harness=harness)
        assert got.status == "proposed", (number, got)
        s.clock.now += s.imp.DAY + 1
    imp = restarted(s, monkeypatch)
    harness, _ = reopened(imp)
    fifth = imp.propose(imp.round_id("round-5"), {"prompt": "draft 5"}, "rule", frame=s.frame, harness=harness)
    assert (fifth.status, fifth.reason) == ("stopped", "budget")
    assert len(harness.ledger.rows("candidate")) == 4 and len(typed(s, "candidate_proposed")) == 4
    again = imp.propose(imp.round_id("round-4"), {"prompt": "still round 4"}, "rule", frame=s.frame, harness=harness)
    assert again.status == "proposed"   # the bound is on rounds; an open round keeps its own three proposals


def test_without_a_round_bound_everything_is_draft_only(session, monkeypatch):
    s = session
    harness, _ = enrol(s.imp)
    monkeypatch.setattr(s.imp, "ROUND_BOUND", 0)
    s.imp.check(s.frame)
    data = typed(s, "improvement_checked")[-1].data
    assert (data["status"], data["reason"]) == ("draft_only", "no_round_bound")
    got = s.imp.propose(s.imp.round_id("round-1"), {"prompt": "x"}, "rule", frame=s.frame, harness=harness)
    assert (got.status, got.reason) == ("draft_only", "no_round_bound") and harness.ledger.rows("candidate") == []


# --- W4 test 9: rollback --------------------------------------------------------------------------------------------

def test_measured_drift_restores_the_exact_previous_head_and_keeps_history(session):
    s = session
    harness, made = enrol(s.imp)
    base = harness.store.versions()[0]["profile_digest"]
    activated(s, harness, made)
    quiet = s.imp.monitor(frame=s.frame, harness=harness)
    assert quiet.status == "insufficient" and typed(s, "candidate_monitored")[-1].data["pairs"] == 0
    with harness._operation():   # the audited pairs the existing live path writes for the head
        for number in range(20):
            harness.ledger.append("run", f"audit-{number}", {
                "workflow_digest": harness.workflow.digest(), "profile_digest": base, "purpose": "audit",
                "completion_state": "qualified-draft", "head_version": 1, "previous_version": 0, "difference": 1.0})
    got = s.imp.monitor(frame=s.frame, harness=harness)
    assert got.status == "demoted" and got.detail["pairs"] == 20
    monitored, restored = typed(s, "candidate_monitored")[-1], typed(s, "candidate_rollback")[-1]
    assert (monitored.data["action"], monitored.data["drift_signal"]) == ("demote", True)
    assert monitored.data["protected_event"] == typed(s, "protected_snapshot")[-1].event_id
    assert (restored.data["from_generation"], restored.data["to_generation"], restored.data["reason"],
            restored.data["status"]) == (1, 0, "measured_drift", "complete")
    assert restored.data["restored_sha256"] == base and restored.data["trigger_event"] == monitored.event_id
    versions = harness.store.versions()
    assert [row["kind"] for row in versions] == ["initial", "activate", "demote"]   # history is kept
    assert versions[-1]["profile_digest"] == base
    assert s.imp.monitor(frame=s.frame, harness=harness).status == "idle"   # nothing provisional is left


def test_a_protected_breach_pins_the_approved_profile_and_stops_improvement(session, monkeypatch):
    s = session
    harness, made = enrol(s.imp)
    base = harness.store.versions()[0]["profile_digest"]
    activated(s, harness, made)
    s.manifests.append(ProtectedManifest(H, (), "complete", ()))
    sf.observe(s.frame, "snapshot", "after")   # Stop's closing snapshot sees the change; the check after it acts
    checked, pinned = typed(s, "improvement_checked")[-1], typed(s, "candidate_rollback")[-1]
    assert (checked.data["status"], checked.data["reason"]) == ("stopped", "protected")
    assert (pinned.data["reason"], pinned.data["from_generation"], pinned.data["to_generation"],
            pinned.data["status"]) == ("protected_breach", 1, 0, "partial")
    assert pinned.data["restored_sha256"] == base
    assert pinned.data["trigger_event"] == typed(s, "protected_breach")[-1].event_id
    assert len(harness.store.versions()) == 2, "the module moved the head by itself"
    got = s.imp.propose(s.imp.round_id("round-2"), {"prompt": "x"}, "rule", frame=s.frame, harness=harness)
    assert (got.status, got.reason) == ("stopped", "protected")
    monkeypatch.setattr(s.frame, "protection", lambda: (False, "", ""))   # a later, clean session
    s.imp.check(s.frame)
    assert typed(s, "improvement_checked")[-1].data["status"] == "stopped"
    assert len(typed(s, "candidate_rollback")) == 1


# --- W4 test 13: a headless session ---------------------------------------------------------------------------------

def test_a_headless_session_records_drafts_and_never_elicits_or_activates(session, monkeypatch):
    from g6.metaharness.api import MetaHarness

    s = session
    harness, _ = enrol(s.imp)

    def never(*args, **kwargs):
        raise AssertionError("a headless session reached a person's act")

    for act in ("activate", "confirm", "rollback", "set_audit_rate", "enable_online_tuning"):
        monkeypatch.setattr(MetaHarness, act, never)
    for dialog in ("g6.mcp.consent", "g6.mcp.cloud_consent", "g6.mcp.consent_transport"):
        monkeypatch.setitem(sys.modules, dialog, None)   # importing a dialog module now fails
    s.imp.check(s.frame)
    _, gated = drafted(s, harness)
    decision = gated.detail["decision_digest"]
    outcomes = [s.imp.approve(decision, frame=s.frame, harness=harness),
                s.imp.activate(decision, frame=s.frame, harness=harness),
                s.imp.rollback(frame=s.frame, harness=harness), s.imp.monitor(frame=s.frame, harness=harness)]
    s.imp.check(s.frame)
    assert [outcome.status for outcome in outcomes] == ["waiting_person", "waiting_person", "idle", "idle"]
    assert {e.data["status"] for e in typed(s, "improvement_checked")} <= {"not_enrolled", "draft_only",
                                                                           "waiting_person"}
    assert typed(s, "improvement_checked")[-1].data["status"] == "waiting_person"
    assert not typed(s, "candidate_activated") and len(harness.store.versions()) == 1


def test_the_module_cannot_activate_roll_back_confirm_or_name_a_person():
    """Draft-only, by construction: none of a person's acts is called and no call passes a name."""
    tree = ast.parse(Path(module().__file__).read_text(encoding="utf-8"))
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    called = {node.func.attr for node in calls if isinstance(node.func, ast.Attribute)}
    assert not called & {"activate", "confirm", "rollback", "set_audit_rate", "enable_online_tuning",
                         "disable_online_tuning", "tune_online", "code_candidate", "train_adapter",
                         "import_profile", "admit_distillate", "approve", "elicit", "append_version"}
    assert not [keyword.arg for node in calls for keyword in node.keywords if keyword.arg == "accepted_by"]
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names} | {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not [name for name in imported if name and name.startswith("g6.mcp")]
    for function in (module().approve, module().activate, module().rollback, module().monitor):
        assert "accepted_by" not in function.__code__.co_varnames


# --- W3b's seam ------------------------------------------------------------------------------------------------------

def test_round_summaries_come_through_a_narrow_seam(session):
    s = session
    round = s.imp.round_id("round-1")

    def absent(round):
        raise ImportError("review_memory is not built")

    assert s.imp.round_summaries(round, absent) == (False, ())
    if importlib.util.find_spec("g6.harness.review_memory") is None:
        assert s.imp.round_summaries(round) == (False, ())
    many = [{"check": f"summary-mark-{i}"} for i in range(60)] + ["not a mapping"]
    available, kept = s.imp.round_summaries(round, lambda asked: many if asked == round else [])
    assert available and len(kept) == s.imp.MAX_SUMMARIES
    harness, _ = enrol(s.imp)
    got = s.imp.propose(round, SELECT_EDGE, "rule", frame=s.frame, harness=harness, reader=lambda asked: many[:2])
    assert (got.detail["summaries_available"], got.detail["summaries"]) == (True, 2)
    proposal, _ = harness._recorded("proposal", got.detail["proposal_digest"])
    assert len(proposal.source_run_ids) == 1
    assert "summary-mark" not in repr(typed(s, "candidate_proposed")[-1].data)   # a digest of them, never their text


def test_round_summaries_read_w3b_review_memory_when_no_reader_is_given(session, monkeypatch):
    # 0.5.0 integration: W3b built g6.harness.review_memory.round_summary, so W4c's seam reaches it with no reader given.
    from g6.harness import review_memory

    round = session.imp.round_id("round-1")
    assert session.imp.round_summaries(round)[0] is True          # the real reader, on this test's own empty home
    asked, row = [], {"round_id": round, "class_sha256": "b" * 64, "count": 2}
    monkeypatch.setattr(review_memory, "round_summary", lambda given: asked.append(given) or [row, "not a mapping"])
    assert session.imp.round_summaries(round) == (True, (row,))
    assert asked == [round]
