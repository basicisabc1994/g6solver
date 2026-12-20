# SPDX-License-Identifier: Apache-2.0
"""Repair 1: exact replay permission, once-only close, canonical candidates and durable attempts.

Repository execution is stood in for; no model or host agent is called. Concurrent closes use separate real
SQLite connections and threads. These tests do not establish OS confinement.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
import os
from pathlib import Path
import subprocess
import threading

import pytest

from g6.algorithm_design import autonomous, codes, step
from g6.algorithm_design.ir import DesignProblem
from g6.algorithm_design.resources import DeviceBudget
from g6.complexity.ir import FrozenIntent, Obligation, Requirement
from g6.learning import PromotionPolicy
from g6.workforce import api, bench, coding, coding_learning as cl, objective, truth
from g6.workforce.acceptance import AcceptanceContract
from g6.workforce.decisions import principal

KEY = {"repository_identity": "r" * 64, "module": "policy.py", "function": "accepts"}
SIGNATURE = {"version": 1, "task_kind": "code_change", **KEY, "sha256": "s" * 64}
PROBE = {"module": "policy.py", "function": "accepts", "input": 3, "expected": True}
BASE = "def double(x):\n    return x + x + 1\n"
BAD = "def double(x):\n    total = x + x\n    return total + 2\n"


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    wf = api.bind(db_dir=tmp_path / "workforce")
    root = api.repository_dir(wf) / "frozen"
    root.mkdir(parents=True)
    (root / "policy.py").write_text("def accepts(x):\n    return x >= 3\n", encoding="utf-8")
    standard = {"repository": "project", "snapshot": "frozen", "baseline_revision": "a" * 40,
                "baseline_digest": bench._digest(root), "task_signature": SIGNATURE,
                "intake": {}, "scope": {}, "derivation": {}}
    mid = wf.missions.create(wf.venture_id, objective="preserve accepts", risk_tier="R0", budget_cents=0,
                             actor="code")
    wf.missions.accept(mid, AcceptanceContract((), (), "exploratory", "qualified-draft",
                                             metadata={"coding": standard}), actor="code")
    wf.missions.cancel(mid, reason="fixture closes without executing code", actor="code")
    return wf, mid, standard


def _permit(wf, standard, digest):
    coding.allow_execution(wf, {"repository": standard["repository"], "revision": standard["baseline_revision"],
                                "digest": digest, "lines": ["fixture permission"]}, reason="repair regression",
                           decided_by="approver:Ada", principal=principal("approver:Ada", channel="approver"))


# LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): the recorder now refuses a digest-only grant (_permit),
# so a node that needs a grant only as setup gets a REAL frozen mission: ``tree`` committed to a real git repository
# ``project``, allowed at HEAD through api.allow_execution (which coding.start requires before it runs the suite),
# then frozen by api.create_coding_mission. Only tests/core/test_mcp_mission.py's Rig stand-ins (truth.run_suite,
# objective.preflight) are live, and only around that freeze call; they are gone before any probe, consent or grant
# (_frozen asserts it; test_freeze_stand_ins_are_inactive_after_the_freeze proves they refuse once exited).
FROZEN_NODE = "policy.py::TestStoodIn::test_accepts"  # the suite stand-in's one countable node; no test file is added


@contextmanager
def _freeze_suite_stood_in():
    live = [True]

    def run_suite(*args, **kwargs):
        assert live[0], "the freeze's run_suite stand-in was called after the freeze"
        return {"ran": True, "started": True, "why": "", "collect_errors": [], "collect_skipped": [], "seconds": 0.0,
                "outcomes": {FROZEN_NODE: "passed"}}

    def preflight(*args, **kwargs):
        assert live[0], "the freeze's preflight stand-in was called after the freeze"
        return {}

    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(truth, "run_suite", run_suite)
            patch.setattr(objective, "preflight", preflight)
            yield run_suite, preflight
    finally:
        live[0] = False


def _git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test", "-c",
                    "commit.gpgsign=false", "-c", "core.autocrlf=false", "-c", "core.longpaths=true", "-C", str(root),
                    *args],
                   env=env, check=True, capture_output=True, timeout=60)


def _frozen(wf, tree, repo="project"):
    """(mission id, frozen standard) of a real, closed coding mission over ``tree`` ({posix name: bytes})."""
    root = api.repository_dir(wf) / repo
    for name, data in tree.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    for args in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "fixture")):
        _git(root, *args)
    api.allow_execution(wf, repo, lambda lines: "Ada", reason="repair regression")
    real = (truth.run_suite, objective.preflight)
    with _freeze_suite_stood_in() as stand_ins:
        mid = api.create_coding_mission(wf, "preserve accepts", repo, module="policy.py",
                                        function="accepts")["mission_id"]
    assert (truth.run_suite, objective.preflight) == real, "a freeze stand-in outlived the freeze"
    for stood_in in stand_ins:
        with pytest.raises(AssertionError, match="called after the freeze"):
            stood_in()
    wf.missions.cancel(mid, reason="fixture closes without executing code", actor="code")
    return mid, coding.frozen(wf, mid)


def _allow(wf, mid, standard, files=None):
    """The product door for an existing mission: probe its frozen snapshot plus ``files``, then a yes double."""
    return api.allow_execution(wf, standard["repository"], lambda lines: "Ada", reason="repair regression",
                               mission_id=mid, files=dict(files or {}))


def _key(standard):
    return {k: standard["task_signature"][k] for k in KEY}


# LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 2): a forged digest-only grant is refused with its stable
# code and records nothing.
def _forged_grant_is_refused(wf, standard, digest):
    with pytest.raises(ValueError, match="^G6_E_WORKFORCE_PROBE_CONTENT_CHANGED:"):
        _permit(wf, standard, digest)
    assert _evidence(wf) == []


def _active(wf, key=KEY):
    policy = PromotionPolicy(min_pairs=5, min_discordant=3, alpha=0.2)
    with cl.store(wf, promotion_policy=policy) as probes:
        theory = cl.propose(probes, key, {"module": "policy.py", "function": "accepts", "input": [3],
                                        "baseline_output": True, "candidate_output": False})
        variants = [cl.LabelledVariant({"policy.py": str(i)}, regression=i < 3,
                                       label_source={"kind": "hidden_evaluator", "run_id": str(i)})
                    for i in range(5)]

        def replay(probe, files):
            value = int(files["policy.py"])
            return {"executed": True, "value": value >= 3, "execution_id": f"replay-{value}"}

        decision = cl.validate(probes, theory.theory_id, variants, replay, policy=policy)
        assert decision.recommendation == "promote"
        cl.approve(probes, decision, lambda lines: "Ada")


def _patch(monkeypatch, wf):
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": {"policy.py": "def accepts(x):\n    return True\n"}},
        "artifact_id": "fixture-patch", "run_id": "fixture-run"})


# LEAD NOTE 2026-12-09 (wire-learn-fu ruling b): reading the snapshot to compute digests is allowed. The guarantee is
# that bytes the grant does not cover are never EXECUTED or MATERIALIZED: a refusal with the stable code, no run
# directory or file written, nothing executed, and the ledger unchanged apart from a refusal row if one is written.
def _never_materialized_or_executed(monkeypatch):
    def executed(*args, **kwargs):
        pytest.fail("bytes outside the grant were executed")

    def materialized(*args, **kwargs):
        pytest.fail("bytes outside the grant were materialized in a run directory")

    monkeypatch.setattr(cl.patch_checks, "_observe", executed)
    monkeypatch.setattr(cl.tempfile, "TemporaryDirectory", materialized)


def _files_outside_ledger(wf, root):
    return {p for p in root.rglob("*") if Path(wf.db_dir) not in p.parents and p != Path(wf.db_dir)}


def _evidence(wf):
    return [e["detail"] for e in wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED,
                                                            limit=100_000)]


def test_wrong_content_grant_refuses_before_snapshot_or_execution(world, monkeypatch, tmp_path):
    wf, _, standard = world
    _forged_grant_is_refused(wf, standard, "0" * 64)  # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 2)
    _never_materialized_or_executed(monkeypatch)
    files, grants = _files_outside_ledger(wf, tmp_path), _evidence(wf)
    got = cl._replay(wf, standard, PROBE, {"policy.py": "def accepts(x): return True"})
    assert got["executed"] is False
    assert got["reason"].startswith("G6_E_WORKFORCE_PROBE_EXECUTION_NOT_ALLOWED:")
    assert _files_outside_ledger(wf, tmp_path) == files
    assert _evidence(wf) == grants


def test_freeze_stand_ins_are_inactive_after_the_freeze():
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): the Rig stand-ins live only inside the freeze.
    real = (truth.run_suite, objective.preflight)
    with _freeze_suite_stood_in() as (run_suite, preflight):
        assert (truth.run_suite, objective.preflight) == (run_suite, preflight)
        assert run_suite()["ran"] is True and preflight() == {}
    assert (truth.run_suite, objective.preflight) == real
    with pytest.raises(AssertionError, match="called after the freeze"):
        run_suite()
    with pytest.raises(AssertionError, match="called after the freeze"):
        preflight()


def test_matching_content_grant_is_recognized(world):
    wf, mid, standard = world
    assert not cl._allowed(wf, standard)
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): no grant exists before the real path (above); the
    # real path grants the baseline to freeze, then the matching grant is made through the door for that mission.
    mid, standard = _frozen(wf, {"policy.py": b"def accepts(x):\n    return x >= 3\n"})
    assert _allow(wf, mid, standard)["digest"] == standard["baseline_digest"]
    assert cl._allowed(wf, standard)
    assert not cl._allowed(wf, {**standard, "baseline_digest": "0" * 64})


def test_close_never_replays_a_wrong_content_grant(world, monkeypatch, tmp_path):
    wf, mid, standard = world
    _active(wf)
    _forged_grant_is_refused(wf, standard, "0" * 64)  # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 2)
    _patch(monkeypatch, wf)
    _never_materialized_or_executed(monkeypatch)   # LEAD NOTE 2026-12-09 (wire-learn-fu ruling b)
    files, grants = _files_outside_ledger(wf, tmp_path), _evidence(wf)
    row = cl.at_close(wf, mid)
    assert _files_outside_ledger(wf, tmp_path) == files
    assert _evidence(wf) == grants
    assert row and "error" not in row
    [finding] = row["review"]["probes"]
    assert finding["status"] == cl.NOT_RUN
    assert finding["reason"].startswith("G6_E_WORKFORCE_PROBE_EXECUTION_NOT_ALLOWED:")


def test_concurrent_close_claims_before_learning_or_replay(world, monkeypatch):
    wf, mid, _ = world
    _active(wf)
    _patch(monkeypatch, wf)
    entered, release = threading.Event(), threading.Event()
    lock = threading.Lock()
    learned, replays = [], []
    real_learn = cl.learn

    def learn(bound, mission, probes):
        with lock:
            learned.append(mission)
            first = len(learned) == 1
        if first:
            entered.set()
            assert release.wait(10), "the first close was not released"
        return real_learn(bound, mission, probes)

    def replay(*args):
        replays.append(threading.get_ident())
        return {"executed": True, "value": True, "execution_id": "fixture-replay"}

    monkeypatch.setattr(cl, "learn", learn)
    monkeypatch.setattr(cl, "_replay", replay)

    def close():
        return cl.at_close(api.bind(db_dir=wf.db_dir), mid)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(close)
        try:
            assert entered.wait(10), "first close did not enter learning"
            second = pool.submit(close).result(timeout=10)
        finally:
            release.set()
        row = first.result(timeout=10)
    assert len(learned) == len(replays) == 1
    assert second is None and row and "error" not in row
    assert cl.at_close(api.bind(db_dir=wf.db_dir), mid) is None
    assert len([m for m in wf.missions.messages(mid, to="learning") if cl.CLOSE_REF in m["refs"]]) == 1


@pytest.mark.parametrize("home", ["\\".join(("C:", "Users", "repair-person", "private", "snapshot.py")),
                                  "/".join(("", "home", "repair-person", "private", "snapshot.py"))])
def test_close_redacts_exception_before_persisting_or_returning(world, monkeypatch, home):
    wf, mid, _ = world
    _active(wf)

    def broken(*args):
        raise ValueError(f"cannot read {home}")

    monkeypatch.setattr(cl, "learn", broken)
    row = cl.at_close(wf, mid)
    assert "repair-person" not in row["error"]
    assert row["error"].startswith("ValueError: cannot read ")
    assert cl.closed(wf, mid)["error"] == row["error"]
    assert "repair-person" not in str(wf.missions.messages(mid, to="learning"))
    assert cl.at_close(wf, mid) is None  # a failed first claim is not retried


def _mission(tmp_path, monkeypatch, attempts=3):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    return autonomous.DesignMission(
        repo=str(tmp_path / "repo"), files={"app/__init__.py": "", "app/logic.py": BASE}, package="app",
        source_root="", target_path="app/logic.py", tests=("tests/test_logic.py::test_double",),
        intent=FrozenIntent((Requirement("r1", "double(x) is 2x", "stated", "person"),),
                            (Obligation("o1", "r1", "double(2) == 4", "person", True),)),
        problem=DesignProblem(("sequence",), "membership"), environment_digest="env1",
        device=DeviceBudget(1_000_000, 100_000, 1_000_000), dimensions={"n": 50}, mode="swe",
        max_attempts=attempts)


class Runner:
    def __init__(self, mission, *, queue):
        self.mission = mission
        self.calls = []

    def baseline(self, **kwargs):
        return self._observation(BASE)

    def _observation(self, source):
        return autonomous.TestObservation("failed", True, True, "fixture", "env", "checker",
                                          autonomous._sha(source), ("tests/test_logic.py::test_double",))

    def run(self, source, **kwargs):
        self.calls.append(source)
        return self._observation(source)


@pytest.mark.parametrize("rewrite", [
    "def double(x):\n  total=x+x\n  return total+2  # unchanged\n",
    "def double(value):\n    answer = value + value\n    return answer + 2\n",
], ids=["formatting", "parameters_and_locals"])
def test_canonical_repeat_is_refused_before_another_run(tmp_path, monkeypatch, rewrite):
    mission = _mission(tmp_path, monkeypatch)
    runners = []

    def runner(*args, **kwargs):
        made = Runner(*args, **kwargs)
        runners.append(made)
        return made

    monkeypatch.setattr(step, "RUNNER", runner)
    candidate = autonomous.PatchProposal(mission.target_path, BAD, "swe_refactor")
    assert step.run(mission, candidate).code == codes.COUNTEREXAMPLE
    assert step.run(mission, replace(candidate, source=rewrite)).code == codes.CANDIDATE_REPEATED
    assert len(runners) == 1 and runners[0].calls == [BAD]


def test_started_attempt_is_durable_even_when_the_runner_loses_its_result(tmp_path, monkeypatch):
    mission = _mission(tmp_path, monkeypatch, attempts=1)
    calls = []
    candidate = autonomous.PatchProposal(mission.target_path, BAD, "swe_refactor")

    class LostResult(Runner):
        def run(self, source, **kwargs):
            book = autonomous._ledger(None)  # an independent reader sees the attempt before execution
            calls.append(step._ran_before(book, mission.fingerprint))
            found = {}
            exec(compile(source, "fixture.py", "exec"), found)  # fixture code only
            assert found["double"](2) == 6
            raise ValueError("protected repository content drifted during execution")

    monkeypatch.setattr(step, "RUNNER", LostResult)
    first = step.run(mission, candidate)
    assert first.body["reason"] == "candidate_runner_refused"
    assert calls == [[candidate.fingerprint]]
    assert first.body["stop"]["attempts_used"] == 1
    for source in (BAD, "def double(x): return x * 2"):
        assert step.run(mission, replace(candidate, source=source)).code == codes.REPAIR_LIMIT
    assert len(calls) == 1


def test_unparseable_candidates_fall_back_to_raw_source():
    candidate = autonomous.PatchProposal("app/logic.py", "def broken(", "swe_refactor")
    assert candidate.fingerprint == replace(candidate).fingerprint
    assert candidate.fingerprint != replace(candidate, source="def broken( ").fingerprint


@pytest.mark.parametrize("original,rewrite,equal", [
    ("def f(x):\n    def g(y): return x + y\n    return g(x)\n",
     "def f(a):\n    def inner(b): return a + b\n    return inner(a)\n", True),
    ("def f(x): return [x + y for y in x]\n", "def f(values): return [values + item for item in values]\n", True),
    ("def f(x): return external(x)\n", "def f(x): return different(x)\n", False),
    ("def f(x, y): return x - y\n", "def f(x, y): return y - x\n", False),
    ("def f(x):\n    global shared\n    return shared + x\n",
     "def f(x):\n    shared = x\n    return shared + x\n", False),
], ids=["closure", "comprehension", "global_callable", "parameter_order", "global_vs_local"])
def test_canonical_candidates_preserve_lexical_bindings(original, rewrite, equal):
    candidate = autonomous.PatchProposal("app/logic.py", original, "swe_refactor")
    assert (candidate.fingerprint == replace(candidate, source=rewrite).fingerprint) is equal


def test_observation_and_started_attempt_are_counted_once(tmp_path, monkeypatch):
    mission = _mission(tmp_path, monkeypatch, attempts=2)
    monkeypatch.setattr(step, "RUNNER", Runner)
    candidate = autonomous.PatchProposal(mission.target_path, BAD, "swe_refactor")
    first = step.run(mission, candidate)
    second = step.run(mission, replace(candidate, source=BAD.replace("+ 2", "+ 3")))
    assert (first.body["stop"]["attempts_used"], second.body["stop"]["attempts_used"]) == (1, 2)
    assert step.run(mission, replace(candidate, source=BAD.replace("+ 2", "+ 4"))).code == codes.REPAIR_LIMIT
