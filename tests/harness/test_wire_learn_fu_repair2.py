# SPDX-License-Identifier: Apache-2.0
"""User-path regressions for canonical grants and exact patched-tree replay.

Git fixtures are temporary repositories. Only execution adapters are synthetic;
MCP dialogs, clarification, grants, frozen contracts and close journals are real.
"""
import asyncio
import hashlib
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import patch_review
from g6.workforce import api, bench, coding, coding_learning as cl
from g6.workforce.runtime import Runtime

from . import test_wire_learn_fu_repair1 as fu1

r1 = fu1.r1
world = fu1.world
BASE = fu1.BASE
PATCH = fu1.PATCH
LAYOUT = {"README.md": b"# project\n", "extra.py": b"A = 1\n",
          "extra/helper.py": b"B = 2\n", "policy.py": BASE}


def _mcp_helpers():
    spec = importlib.util.spec_from_file_location(
        "fu_repair2_mcp_helpers", Path(__file__).parents[1] / "core" / "test_mcp_mission.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _awaiting_patch(monkeypatch, wf, mission_id):
    """A confirmed mission at its patch step, for the positive-grant setups.

    As the MCP mission rig's waiting_for_a_patch, only the step (until the mission
    is cancelled), the reproduction, the review and the mission's patch intake are
    stood in for; status stays real.
    """
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-4): a positive grant needs a confirmed mission at its patch step.
    assert not wf.runtime.confirmation_pending(mission_id)
    real_awaiting = Runtime.awaiting

    def awaiting(runtime, mid):
        if mid == mission_id and wf.missions.get(mid)["status"] != "cancelled":
            return [SimpleNamespace(key="patch")]
        return real_awaiting(runtime, mid)

    monkeypatch.setattr(Runtime, "awaiting", awaiting)
    monkeypatch.setattr(coding, "_reproduction", lambda wf, mid: {"tests": {}})
    monkeypatch.setattr(patch_review, "review_patch", lambda repo, **kwargs: {
        "ok": True, "assessment": {"outcome": patch_review.SUPPORTED, "report": "# the report", "reasons": [],
                                   "next_actions": [], "unknowns": []},
        "merge": {"status": "requires_separate_approval"}, "completion_state": "qualified-draft",
        "reliability_label": "qualified-draft", "warning_card": {"code": patch_review.CODE, "message": "m"},
        "evidence": [], "request_id": "r", "run_id": "u", "artifact_digest": "d"})
    monkeypatch.setattr(api, "submit_patch", lambda wf, mid, files, *, review=None: {
        "mission_id": mid, "status": "active", "completion_state": "", "awaiting_chat": [], "awaiting_human": []})


async def _submit_grant(core, client, mission_id, repo):
    """Drive consent through submit.

    A recorded grant belongs to a successful submission: its nested mission
    envelope is returned. A refused submission records no grant and is returned
    unchanged, so all refusal assertions still apply.
    """
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-4): no grant on a refused call.
    # A grant comes with the successful submission's mission envelope.
    wf = api.bind()
    before = list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))
    found = await core.finished(client, core.data(await client.call_tool("g6_mission_submit", {
        "mission_id": mission_id, "repo": str(repo)})))
    after = list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))
    if len(after) > len(before):
        assert found.get("ok") is True and found["mission"]["mission_id"] == mission_id, found
        return found["mission"]
    return found


def _expected(files):
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode() + b"\0" + files[name] + b"\0")
    return digest.hexdigest()


def _observe(monkeypatch):
    seen = []

    def observe(copy, module, function, inputs, scratch, **kwargs):
        tree = {p.relative_to(copy).as_posix(): p.read_bytes() for p in copy.rglob("*") if p.is_file()}
        seen.append(tree)
        namespace = {}
        exec(compile(tree[module], "fixture-module.py", "exec"), namespace)
        return [namespace[function](inputs[0])], {"execution_id": "fu-repair2"}

    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    return seen


def test_readme_and_directory_prefix_grant_matches_replay(world, monkeypatch):
    """A Path-sorted grant would deny the unchanged tree through the product door."""
    wf, _, standard = world
    root = bench._repo(standard["snapshot"], wf.venture_id)
    for name, data in LAYOUT.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    # Stand in only for git metadata: this test writes no git index or commit.
    monkeypatch.setattr(coding.repo_tests, "_git", lambda source, *args: (
        b"" if args[0] == "status" else standard["baseline_revision"].encode()))
    allowed = api.allow_execution(wf, standard["snapshot"], lambda lines: "Ada")
    assert allowed["digest"] == _expected(LAYOUT)
    assert allowed["digest"] == bench._digest(root)
    standard = {**standard, "repository": standard["snapshot"], "baseline_digest": allowed["digest"]}
    seen = _observe(monkeypatch)
    assert cl._replay(wf, standard, r1.PROBE, {})["executed"] is True
    assert seen == [LAYOUT]


def test_product_grants_the_frozen_tree_with_patch_and_constructed_check(world, monkeypatch):
    """The grant must include a check added to the frozen snapshot, not the checkout."""
    wf, mid, standard = world
    root = bench._repo(standard["snapshot"], wf.venture_id)
    generated = b"def test_generated(): pass\n"
    (root / "test_generated.py").write_bytes(generated)
    # This fixture's mission is already closed; terms may still be inspected for
    # explicit variant replay, independent of the MCP open-mission grant route.
    monkeypatch.setattr(coding, "frozen", lambda *args: {
        **standard, "baseline_digest": _expected({"policy.py": BASE, "test_generated.py": generated}),
        "permissions": {"files": ["policy.py"]}})
    got = api.allow_execution(wf, "project", lambda lines: "Ada", mission_id=mid,
                              files={"policy.py": PATCH.decode()})
    assert got["revision"] == standard["baseline_revision"]
    assert got["digest"] == _expected({"policy.py": PATCH, "test_generated.py": generated})
    seen = _observe(monkeypatch)
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-2): the patch grant replays with mission_id.
    assert cl._replay(wf, {**standard, "mission_id": mid}, r1.PROBE, {"policy.py": PATCH.decode()})["executed"] is True
    assert seen == [{"policy.py": PATCH, "test_generated.py": generated}]


def _trees(*roots):
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 4, real freeze): each root's file names and bytes, git metadata
    # excluded, so an alias written beside policy.py would show as a new name or changed bytes.
    return tuple({p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
                  if p.is_file() and ".git" not in p.relative_to(root).parts} for root in roots)


@pytest.mark.parametrize("alias", ["POLICY.py", "policy.py.", "policy.py ", "policy.py::$DATA"])
def test_close_refuses_alias_tree_before_any_materialization(world, monkeypatch, alias):
    """A formerly accepted alias grant must never let writes merge two entries."""
    wf, _, _ = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 4, real freeze): a REAL frozen mission (r1._frozen: suite and
    # preflight stood in only during the freeze, inactive afterwards; no coding.frozen stand-in), its probe approved
    # for its task key. Each alias is refused with the alias code BEFORE the person is asked; no grant is added to
    # the real freeze's baseline grant, nothing runs and no alias is materialized. With that real HEAD grant the
    # close finding is CHANGED (not DENIED).
    mid, standard = r1._frozen(wf, {"policy.py": BASE})
    r1._active(wf, r1._key(standard))
    grants = r1._evidence(wf)
    assert [g["digest"] for g in grants] == [standard["baseline_digest"]]
    source = api.repository_dir(wf) / standard["repository"]
    snapshot = bench._repo(standard["snapshot"], wf.venture_id)
    trees = _trees(source, snapshot)
    with pytest.raises(ValueError, match="^" + fu1.CHANGED):
        api.allow_execution(wf, standard["repository"], lambda lines: pytest.fail("an alias tree reached the person"),
                            mission_id=mid, files={alias: PATCH.decode()})
    assert r1._evidence(wf) == grants
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": {alias: PATCH.decode()}}, "artifact_id": "patch", "run_id": "run"})
    r1._never_materialized_or_executed(monkeypatch)
    row = cl.at_close(wf, mid)
    assert "error" not in row
    [finding] = row["review"]["probes"]
    assert finding["status"] == cl.NOT_RUN
    assert finding["reason"].startswith(fu1.CHANGED)
    assert r1._evidence(wf) == grants
    assert _trees(source, snapshot) == trees and trees[1] == {"policy.py": BASE}
    assert coding.frozen(wf, mid) == standard


@pytest.mark.parametrize("name", ["CON", "prn.py", "Aux.txt", "NUL", "COM1.py", "com9",
                                  "LPT1", "lpt9.txt", "dir/con.py", "file:stream"])
def test_grant_refuses_device_and_stream_paths(world, monkeypatch, name):
    wf, mid, standard = world
    monkeypatch.setattr(coding, "frozen", lambda *args: {**standard, "permissions": {"files": [name]}})
    before = list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 3): refused BEFORE the person is asked (the consent double
    # fails if called), no grant recorded, no EXECUTION_ALLOWED. Same outcome and code as before step 3.
    with pytest.raises(ValueError, match="G6_E_WORKFORCE_PROBE_CONTENT_CHANGED"):
        api.allow_execution(wf, "project", lambda lines: pytest.fail("unsafe grant reached the person"),
                            mission_id=mid, files={name: "text"})
    assert list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)) == before


@pytest.mark.parametrize("files", [
    {"extra.py": "one", "EXTRA.py": "two"},
    {"extra/a.py": "one", "EXTRA/b.py": "two"},
    {"extra": "file", "EXTRA/helper.py": "child"},
    {"extra/helper.py": "one", "extra\\helper.py": "two"},
])
def test_patch_paths_cannot_collapse_before_the_grant(world, monkeypatch, files):
    wf, mid, standard = world
    monkeypatch.setattr(coding, "frozen", lambda *args: {**standard, "permissions": {"files": list(files)}})
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 3): refused BEFORE the person is asked (the consent double
    # fails if called), no grant recorded, no EXECUTION_ALLOWED. Same outcome and code as before step 3.
    with pytest.raises(ValueError, match="G6_E_WORKFORCE_PROBE_CONTENT_CHANGED"):
        api.allow_execution(wf, "project", lambda lines: pytest.fail("colliding tree reached consent"),
                            mission_id=mid, files=files)
    assert r1._evidence(wf) == []


@pytest.mark.usefixtures("declared_mcp_grants")
def test_mcp_create_clarify_grant_and_learned_probe_on_patch_at_close(tmp_path, monkeypatch):
    """The existing MCP dialog can grant a mission's changed tree at its base HEAD."""
    from fastmcp import Client
    from g6.learning import PromotionPolicy

    core = _mcp_helpers()
    rig = core.Rig(tmp_path, monkeypatch)
    # README and directory-prefix names also exercise the real registration path.
    core._commit(rig.repo, {name: text.decode() for name, text in LAYOUT.items() if name != "policy.py"})
    arguments = {**rig.arguments(), "objective": "Fix the retry logic in double."}

    async def call(tool, **args):
        async with rig.client() as client:
            return await core.finished(client, core.data(await client.call_tool(tool, args)))

    made = asyncio.run(call("g6_mission_create", **arguments))
    mid = made["mission_id"]
    assert made["status"] == "eliciting", made
    clarified = asyncio.run(call("g6_mission_clarify", mission_id=mid, replay_semantics="not_applicable"))
    assert clarified["status"] == "awaiting_plan", clarified
    wf = rig.wf
    standard = coding.frozen(wf, mid)
    policy = PromotionPolicy(min_pairs=5, min_discordant=3, alpha=0.2)
    key = {k: standard["task_signature"][k] for k in r1.KEY}
    with cl.store(wf, promotion_policy=policy) as probes:
        theory = cl.propose(probes, key, {"module": "calc.py", "function": "double", "input": [3],
                                         "baseline_output": 7, "candidate_output": 6})
        variants = [cl.LabelledVariant({"calc.py": str(i)}, regression=i < 3,
                                       label_source={"kind": "hidden_evaluator", "run_id": str(i)}) for i in range(5)]
        decision = cl.validate(probes, theory.theory_id, variants, lambda probe, files: {
            "executed": True, "value": 6 if int(files["calc.py"]) < 3 else 7,
            "execution_id": "labelled-variant"}, policy=policy)
        cl.approve(probes, decision, lambda lines: "Ada")
    asyncio.run(call("g6_mission_confirm", mission_id=mid))
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-4): confirmed, at its patch step.
    _awaiting_patch(monkeypatch, wf, mid)
    (rig.repo / "calc.py").write_bytes(core.FIXED.encode())
    rig.asked.clear()
    async def grant():
        async with rig.client() as client:
            return await _submit_grant(core, client, mid, rig.repo)

    granted = asyncio.run(grant())
    assert granted.get("mission_id") == mid, granted
    [question] = rig.asked
    tree = {p.relative_to(bench._repo(standard["snapshot"], wf.venture_id)).as_posix(): p.read_bytes()
            for p in bench._repo(standard["snapshot"], wf.venture_id).rglob("*") if p.is_file()}
    tree["calc.py"] = core.FIXED.encode()
    assert standard["baseline_revision"] in question
    assert _expected(tree) in question
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-2): pass mission_id; another mission is refused.
    assert coding.execution_allowed(wf, standard["repository"], standard["baseline_revision"], _expected(tree),
                                    mission_id=mid)
    assert not coding.execution_allowed(wf, standard["repository"], standard["baseline_revision"], _expected(tree),
                                        mission_id=mid + "-other")
    seen = _observe(monkeypatch)
    # The close has a real frozen contract and an actual patch artifact lookup;
    # only the execution adapter and the ledger producer are synthetic here.
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": {"calc.py": core.FIXED}}, "artifact_id": "patch", "run_id": "run"})
    wf.missions.cancel(mid, reason="fixture closes the granted mission", actor="code")
    row = cl.at_close(wf, mid)
    [finding] = row["review"]["probes"]
    assert finding["status"] == cl.DISAGREES, finding
    assert finding["actual"] == 6
    assert seen == [tree]

    async def status():
        async with Client(rig.server) as client:
            return core.data(await client.call_tool("g6_mission_status", {"mission_id": mid}))

    assert asyncio.run(status())["learning"]["review"]["probes"] == [finding]


@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("mode", ["decline", "changed_after_dialog", "out_of_scope", "ambiguous"])
def test_mcp_patch_grant_cannot_escape_its_displayed_terms(tmp_path, monkeypatch, mode):
    core = _mcp_helpers()
    rig = core.Rig(tmp_path, monkeypatch)
    mid = rig.create()["mission_id"]
    wf = rig.wf
    if mode != "ambiguous":
        # restated (lead ruling, 0.5.1): R2 refuses an unconfirmed mission before its grant dialog, so the
        # displayed-terms cases start from a mission the person confirmed in the client's own dialog.
        assert rig.confirm(mid)["ok"] is True
        assert not wf.runtime.confirmation_pending(mid)
    status = wf.missions.get(mid)["status"]
    before = list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))
    (rig.repo / "calc.py").write_bytes(core.FIXED.encode())
    rig.asked.clear()

    def submit(handler=core.named):
        async def flow():
            async with rig.client(handler) as client:
                return await _submit_grant(core, client, mid, rig.repo)
        return asyncio.run(flow())

    if mode == "decline":
        got = submit(core.declined)
        assert got["consent_status"] == "declined"
    elif mode == "changed_after_dialog":
        from g6.mcp import mission
        request = mission.submission_execution(mid, str(rig.repo))
        assert "lines" in request

        async def change(message, response_type, params, context):
            (rig.repo / "calc.py").write_bytes(b"def double(x): return 0\n")
            return response_type(value="Ada")

        got = submit(change)
        assert got["completion_state"] == "blocked-escalated"
    elif mode == "out_of_scope":
        (rig.repo / "new.py").write_bytes(b"EXTRA = True\n")
        got = submit()
        assert got["warning_card"]["code"] == "G6_E_MISSION_OUT_OF_SCOPE"
        assert rig.asked == []
    else:
        # A second clean-baseline mission exists before the patch is offered.
        (rig.repo / "calc.py").write_bytes(core.BUGGY.encode())
        rig.create()
        (rig.repo / "calc.py").write_bytes(core.FIXED.encode())
        rig.asked.clear()
        # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-4): an unconfirmed mission records no grant.
        # Both accepted submits are refused: blocked-escalated, no submitted patch, no grant.
        # restated (lead ruling, 0.5.1): R2 refuses the unconfirmed mission before any grant dialog opens, so no
        # retry asks the person at all, and the refusal names the missing confirmation.
        before = list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))
        monkeypatch.setattr(api, "submit_patch", lambda *args, **kwargs: pytest.fail("a refused submit sent a patch"))
        for _ in range(2):
            rig.asked.clear()
            got = submit()
            assert got["completion_state"] == "blocked-escalated", got
            assert "mission" not in got, got
            assert got["warning_card"]["code"] == "G6_E_HUMAN_APPROVAL_REQUIRED", got
            assert rig.asked == []
            assert list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)) == before
        assert status == "awaiting_plan"
    assert list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)) == before
    assert wf.missions.get(mid)["status"] == status
