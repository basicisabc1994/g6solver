# SPDX-License-Identifier: Apache-2.0
"""Repair 3: replay bytes, canonical trees, MCP recovery and fail-closed replies.

Only the execution adapter is synthetic; grants, frozen standards and journals are real.
No model, host agent, git-writing fixture or confinement workaround is used.
"""
from dataclasses import asdict, replace
import hashlib
import json
import subprocess
import sys

import pytest

from g6.algorithm_design import autonomous, codes, step
from g6.workforce import api, bench, coding, coding_learning as cl, repo_tests

from . import test_wire_learn_repair2 as r2

r1 = r2.r1
world = r1.world


def _digest(files):
    value = hashlib.sha256()
    for name, data in sorted(files.items()):
        value.update(name.encode() + b"\0" + data + b"\0")
    return value.hexdigest()


@pytest.mark.parametrize("names", [("extra.py", "extra/helper.py"), ("Z_extra.py",)],
                         ids=["directory_prefix", "mixed_case"])
def test_tree_grant_matches_replay(world, monkeypatch, names):
    wf, _, _ = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission over the tree the loop below
    # writes (its writes are now the same bytes); the tree grant is made through the door.
    mid, standard = r1._frozen(wf, {"policy.py": b"def accepts(x):\n    return x >= 3\n",
                                    **{name: b"VALUE = True\n" for name in names}})
    root = bench._repo(standard["snapshot"], wf.venture_id)
    for name in names:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"VALUE = True\n")
    captured = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    expected = _digest(captured)
    assert bench._digest(root) == expected
    assert r1._allow(wf, mid, standard)["digest"] == expected
    seen = []

    def observe(copy, *args, **kwargs):
        seen.append(bench._digest(copy))
        return [True], {"execution_id": "repair3"}

    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    assert cl._replay(wf, standard, r1.PROBE, {})["executed"] is True
    assert seen == [expected]


@pytest.mark.usefixtures("declared_mcp_grants")
def test_patch_only_grant_replays_at_close_without_changing_baseline(world, monkeypatch):
    wf, _, _ = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission (the probe is approved for its
    # task key); the patch grant is made through the door. Stale premise: the public path grants the baseline before
    # it freezes, so "without a baseline grant" (assert not cl._allowed) cannot hold and is not asserted; every
    # patch-part assert below is unchanged.
    mid, standard = r1._frozen(wf, {"policy.py": b"def accepts(x):\n    return x >= 3\n"})
    r1._active(wf, r1._key(standard))
    root = bench._repo(standard["snapshot"], wf.venture_id)
    before = (root / "policy.py").read_bytes()
    patch = "def accepts(x): return True\n"
    patch_digest = _digest({"policy.py": patch.encode()})
    assert patch_digest != standard["baseline_digest"]
    assert r1._allow(wf, mid, standard, {"policy.py": patch})["digest"] == patch_digest
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *a: {
        "content": {"files": {"policy.py": patch}}, "artifact_id": "patch", "run_id": "repair3"})
    seen = []

    def observe(copy, *args, **kwargs):
        seen.append(bench._digest(copy))
        return [True], {"execution_id": "repair3"}

    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    cl.at_close(wf, mid)
    monkeypatch.setenv("G6_WORKFORCE_DB_DIR", str(wf.db_dir))
    h = r2._load("repair3_door", "test_wire_learn_2.py")
    got = h._call("g6_mission_status", mission_id=mid, detail="summary")
    assert got["learning"]["review"]["probes"][0]["status"] == cl.AGREES
    assert seen == [patch_digest]
    assert coding.frozen(wf, mid) == standard
    assert (root / "policy.py").read_bytes() == before


@pytest.mark.parametrize("surface", ["reopen", "status", "mcp"])
@pytest.mark.usefixtures("declared_mcp_grants")
def test_dead_close_owner_is_recovered_without_learning(world, monkeypatch, surface):
    wf, mid, _ = world
    r1._active(wf)
    token = cl._close_claim(wf, mid)
    assert token
    monkeypatch.setattr(cl, "_owner_alive", lambda pid: False)

    def forbidden(*args):
        pytest.fail("recovery must never repeat learning or replay")

    monkeypatch.setattr(cl, "learn", forbidden)
    monkeypatch.setattr(cl, "_replay", forbidden)
    if surface == "reopen":
        api.bind(db_dir=wf.db_dir)
    elif surface == "status":
        assert api.status(wf, mid)["learning"]["abandoned"] is True
    else:
        monkeypatch.setenv("G6_WORKFORCE_DB_DIR", str(wf.db_dir))
        h = r2._load("repair3_recovery_door", "test_wire_learn_2.py")
        got = h._call("g6_mission_status", mission_id=mid, detail="summary")
        assert got["learning"]["abandoned"] is True
    assert cl.closed(wf, mid)["abandoned"] is True
    assert not cl._close_finish(wf, mid, token, {"learned": [], "review": None})
    assert len([m for m in wf.missions.messages(mid, to="learning") if cl.CLOSE_REF in m["refs"]]) == 1


@pytest.mark.usefixtures("declared_mcp_grants")
def test_mcp_status_recovers_a_real_crashed_close_owner(world, monkeypatch):
    wf, mid, _ = world
    r1._active(wf)
    child = subprocess.run([sys.executable, "-c", (
        "import os, sys; from g6.workforce import api, coding_learning as cl; "
        "wf=api.bind(db_dir=sys.argv[1]); assert cl._close_claim(wf, sys.argv[2]); os._exit(73)"
    ), str(wf.db_dir), mid], capture_output=True, text=True, timeout=20)
    assert child.returncode == 73, (child.stdout, child.stderr)
    monkeypatch.setenv("G6_WORKFORCE_DB_DIR", str(wf.db_dir))
    h = r2._load("repair3_crash_door", "test_wire_learn_2.py")
    got = h._call("g6_mission_status", mission_id=mid, detail="summary")
    assert got["learning"]["abandoned"] is True
    assert len([m for m in wf.missions.messages(mid, to="learning") if cl.CLOSE_REF in m["refs"]]) == 1


PAIRS = [
    ("def double(x):\n    def inner(amount, /, **kw): return amount + kw.get('amount', 0) + 2\n"
     "    return inner(x, amount=x)\n",
     "def double(x):\n    def inner(total, /, **kw): return total + kw.get('amount', 0) + 2\n"
     "    return inner(x, total=x)\n"),
    ("def double(x):\n    def inner(**kw): return kw.get('kw', 0) + 2\n    return inner(kw=x)\n",
     "def double(x):\n    def inner(**other): return other.get('kw', 0) + 2\n    return inner(other=x)\n"),
    ("def double(x):\n    import os.path\n    return x + 2 + hasattr(os, 'path')\n",
     "def double(x):\n    import os.path as item\n    return x + 2 + hasattr(item, 'path')\n"),
    ("def double(x):\n    value=x+x\n    return eval('locals().get(\"value\", 2)')+2\n",
     "def double(x):\n    total=x+x\n    return eval('locals().get(\"value\", 2)')+2\n"),
]


@pytest.mark.parametrize("first,second", PAIRS, ids=["posonly_keyword", "kw_keyword", "dotted_import", "eval_local"])
def test_distinct_bindings_are_not_repeat_evidence(tmp_path, monkeypatch, first, second):
    mission = r1._mission(tmp_path, monkeypatch)
    monkeypatch.setattr(step, "RUNNER", r1.Runner)
    values = []
    for source in (first, second):
        scope = {}
        exec(compile(source, "repair3_fixture.py", "exec"), scope)
        values.append(scope["double"](2))
    assert values[0] != values[1]
    candidate = autonomous.PatchProposal(mission.target_path, first, "swe_refactor")
    assert step.run(mission, candidate).code == codes.COUNTEREXAMPLE
    assert step.run(mission, replace(candidate, source=second)).code == codes.COUNTEREXAMPLE


@pytest.mark.parametrize("call", ["eval('x')", "exec('x=1')", "locals()", "vars()", "globals()",
                                  "builtins.eval('x')"])
def test_reflective_calls_are_unknown_and_never_repeats(tmp_path, monkeypatch, call):
    source = f"def double(x):\n    value=x+x\n    {call}\n    return value+2\n"
    assert autonomous._candidate_sha(source) == "unknown"
    mission = r1._mission(tmp_path, monkeypatch, attempts=2)
    monkeypatch.setattr(step, "RUNNER", r1.Runner)
    candidate = autonomous.PatchProposal(mission.target_path, source, "swe_refactor")
    for used in (1, 2):
        got = step.run(mission, candidate)
        assert got.code == codes.COUNTEREXAMPLE
        assert got.body["stop"]["attempts_used"] == used
    assert step.run(mission, candidate).code == codes.REPAIR_LIMIT


@pytest.mark.parametrize("source", [
    "def f(x):\n    target=lambda **kw: x\n    return target(amount=x)\n",
    "def f(x):\n    def inner(*, amount): return amount\n    alias=inner\n    return alias(amount=x)\n",
    "from math import *\ndef f(x): return x\n",
])
def test_unresolved_bindings_are_unknown(source):
    assert autonomous._candidate_sha(source) == "unknown"


@pytest.mark.parametrize("path", ["~/repair3-private", r"~\repair3-private", r"D:\repair3-private\test.py"])
@pytest.mark.parametrize("where", ["refusal", "observation", "counterexample", "constructor"])
@pytest.mark.usefixtures("declared_mcp_grants")
def test_every_reply_field_masks_or_withholds_paths(tmp_path, monkeypatch, path, where):
    h = r2._load("repair3_privacy_door", "test_wire_learn_2.py")
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", h.ALLOW)

    class Runner(r1.Runner):
        unconfined = ""

        def __init__(self, *args, **kwargs):
            if where == "constructor":
                raise ValueError("cannot open " + path)
            super().__init__(*args, **kwargs)

        def _observation(self, source):
            return replace(super()._observation(source), failed_tests=(path + "::test_double",),
                           log_excerpt="failed at " + path, backend=path)

        def run(self, *args, **kwargs):
            if where == "counterexample":
                return super().run(*args, **kwargs)

            def boundary():
                raise repo_tests.RepoRefused("G6_E_ISOLATION_UNAVAILABLE", "cannot read " + path)

            return step.ConfinedRunner._noted(self, boundary)

    monkeypatch.setattr(step, "RUNNER", Runner)
    got = h._invoke("algorithm_design", "autonomous_step", h._step(tmp_path / "repo", r1.BAD))
    assert "repair3-private" not in json.dumps(got)
    assert got["completion_state"] == "blocked-escalated"


def test_step_fields_are_sanitized_recursively():
    got = step.Step("blocked-escalated", codes.INPUT_INVALID, "cannot open ~/repair3-private", {
        "unknowns": ["D:/repair3-private"], "observations": [{"failed_tests": ["~/repair3-private"]}]})
    assert "repair3-private" not in json.dumps(asdict(got))
