"""Learning-hook races and replay grants. No repository code or model is run."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import threading

import pytest

from g6.learning import PromotionPolicy
from g6.workforce import api, bench, coding, coding_learning as cl, objective, truth
from g6.workforce.acceptance import AcceptanceContract
from g6.workforce.decisions import principal

KEY = {"repository_identity": "r" * 64, "module": "policy.py", "function": "accepts"}
SIGNATURE = {"version": 1, "task_kind": "code_change", **KEY, "sha256": "s" * 64}
PROBE = {"module": "policy.py", "function": "accepts", "input": 3, "expected": True}


@pytest.fixture
def world(tmp_path, monkeypatch):
    assert Path(cl.__file__).resolve().is_relative_to(Path.cwd() / "src")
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
    contract = AcceptanceContract((), (), "exploratory", "qualified-draft", metadata={"coding": standard})
    wf.missions.accept(mid, contract, actor="code")
    wf.missions.cancel(mid, reason="review fixture closes without executing code", actor="code")
    return wf, mid, standard, root


def permit(wf, standard, digest):
    terms = {"repository": standard["repository"], "revision": standard["baseline_revision"],
             "digest": digest, "lines": ["synthetic repository permission"]}
    coding.allow_execution(wf, terms, reason="review fixture", decided_by="approver:Ada",
                           principal=principal("approver:Ada", channel="approver"))


# LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): the recorder now refuses a digest-only grant (permit), so
# a node that needs a grant only as setup gets a REAL frozen mission: ``tree`` committed to a real git repository
# ``project``, allowed at HEAD through api.allow_execution (coding.start requires it before it runs the suite), then
# frozen by api.create_coding_mission. Only tests/core/test_mcp_mission.py's Rig stand-ins (truth.run_suite,
# objective.preflight) are live, and only around that freeze call: ``frozen`` asserts they are gone, and refuse if
# called, before any probe, consent or grant. The grant is then made through the door with a yes double.
FROZEN_NODE = "policy.py::TestStoodIn::test_accepts"  # the suite stand-in's one countable node; no test file is added


@contextmanager
def freeze_suite_stood_in():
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


def frozen(wf, tree, repo="project"):
    """(mission id, frozen standard) of a real, closed coding mission over ``tree`` ({posix name: bytes})."""
    root = api.repository_dir(wf) / repo
    for name, data in tree.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    for args in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "fixture")):
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test", "-c",
                        "commit.gpgsign=false", "-c", "core.autocrlf=false", "-c", "core.longpaths=true", "-C", str(root),
                        *args],
                       env=env, check=True, capture_output=True, timeout=60)
    api.allow_execution(wf, repo, lambda lines: "Ada", reason="review fixture")
    real = (truth.run_suite, objective.preflight)
    with freeze_suite_stood_in() as stand_ins:
        mid = api.create_coding_mission(wf, "preserve accepts", repo, module="policy.py",
                                        function="accepts")["mission_id"]
    assert (truth.run_suite, objective.preflight) == real, "a freeze stand-in outlived the freeze"
    for stood_in in stand_ins:
        with pytest.raises(AssertionError, match="called after the freeze"):
            stood_in()
    wf.missions.cancel(mid, reason="review fixture closes without executing code", actor="code")
    return mid, coding.frozen(wf, mid)


def grant_through_door(wf, mid, standard, files=None):
    """The product door for an existing mission: probe its frozen snapshot plus ``files``, then a yes double."""
    return api.allow_execution(wf, standard["repository"], lambda lines: "Ada", reason="review fixture",
                               mission_id=mid, files=dict(files or {}))


# LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 2): a forged digest-only grant is refused with its stable
# code and records nothing.
def forged_grant_is_refused(wf, standard, digest):
    with pytest.raises(ValueError, match="^G6_E_WORKFORCE_PROBE_CONTENT_CHANGED:"):
        permit(wf, standard, digest)
    assert list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)) == []


def activate(wf, key=KEY):
    policy = PromotionPolicy(min_pairs=5, min_discordant=3, alpha=0.2)
    with cl.store(wf, promotion_policy=policy) as probes:
        theory = cl.propose(probes, key, {"module": "policy.py", "function": "accepts", "input": [3],
                                        "baseline_output": True, "candidate_output": False})
        variants = [cl.LabelledVariant({"policy.py": f"def accepts(x):\n    return {i}\n"},
                                       regression=i < 3, label_source={"kind": "hidden_evaluator", "run_id": str(i)})
                    for i in range(5)]
        # Independent fixture labels and replay observations. Three caught regressions, two preserved values.
        def replay(probe, files):
            i = int(files["policy.py"].split("return ")[1])
            return {"executed": True, "value": i >= 3, "execution_id": "replay-" + str(i)}
        decision = cl.validate(probes, theory.theory_id, variants, replay, policy=policy)
        assert decision.recommendation == "promote", decision
        cl.approve(probes, decision, lambda lines: "Ada")


@pytest.mark.parametrize("grant", ["none", "wrong_digest", "matching_digest", "baseline_only"])
@pytest.mark.parametrize("scratch", ["native", "ordinary_permissions"])
def test_replay_requires_the_exact_content_a_person_allowed(world, monkeypatch, grant, scratch, tmp_path_factory):
    wf, mid, standard, root = world
    files = {"policy.py": "def accepts(x):\n    return True\n"}
    if grant in ("matching_digest", "baseline_only"):
        # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission over the same bytes.
        mid, standard = frozen(wf, {"policy.py": root.joinpath("policy.py").read_bytes()})
    if grant == "matching_digest":
        # LEAD NOTE 2026-12-09 (wire-learn r2, rulings F1/F4): a grant covers exactly the bytes that run, so the
        # matching grant is for the digest of the variant that actually runs; "baseline_only" is the inverse.
        variant = tmp_path_factory.mktemp("variant")
        (variant / "policy.py").write_bytes(files["policy.py"].encode("utf-8"))
        standard = {**standard, "baseline_digest": bench._digest(variant)}
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): rule 2 for the forged wrong digest; for the matching
    # and baseline-only grants, the door over the real frozen mission above (their digests are unchanged).
    if grant == "wrong_digest":
        forged_grant_is_refused(wf, standard, "0" * 64)
    elif grant != "none":
        granted = grant_through_door(wf, mid, standard, files if grant == "matching_digest" else None)
        assert granted["digest"] == standard["baseline_digest"], (granted, standard)
    calls = []
    def observe(copy, module, function, inputs, scratch, **kwargs):
        calls.append((copy / module).read_text(encoding="utf-8"))
        return [True], {"execution_id": "synthetic-observation"}
    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    if scratch == "ordinary_permissions":
        @contextmanager
        def directory(**kwargs):
            yield str(tmp_path_factory.mktemp("probe-scratch"))
        # Same files and copy/replay path, avoiding only sandbox tempfile mode=0700 ACLs.
        monkeypatch.setattr(cl.tempfile, "TemporaryDirectory", directory)
    # The copy is real; only executing its code is stood in for.
    try:
        # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-2): the matching patch grant replays with mission_id.
        replayed = {**standard, "mission_id": mid} if grant == "matching_digest" else standard
        result = cl._replay(wf, replayed, PROBE, files)
    except PermissionError as exc:
        if scratch == "native" and getattr(exc, "winerror", None) == 5:
            pytest.skip("sandbox stopped native replay scratch: " + str(exc))
        raise
    assert bool(calls) == (grant == "matching_digest"), (grant, calls, result)
    assert result["executed"] == (grant == "matching_digest")
    if grant == "baseline_only":  # LEAD NOTE 2026-12-09 (wire-learn r2, rulings F1/F4)
        assert result["reason"].startswith("G6_E_WORKFORCE_PROBE_CONTENT_CHANGED"), result


def test_concurrent_close_replays_once_and_records_one_row(world, monkeypatch):
    if not hasattr(cl, "at_close"):
        pytest.skip("at_close introduced after base")
    wf, _, _, root = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission (the probe is approved for its
    # task key), its baseline granted through the door.
    mid, standard = frozen(wf, {"policy.py": root.joinpath("policy.py").read_bytes()})
    activate(wf, {k: standard["task_signature"][k] for k in KEY})
    assert grant_through_door(wf, mid, standard)["digest"] == standard["baseline_digest"]
    gate = threading.Barrier(2)
    learned, replays = [], []
    real_learn = cl.learn
    def learn(bound, mission, probes):
        learned.append(mission)
        # LEAD NOTE 2026-12-09 (wire-learn r1, ruling 2: the second close does no learning and returns None)
        # The losing close claims nothing and never calls learn(), so the winner must not wait for it.
        try:
            gate.wait(timeout=10)
        except threading.BrokenBarrierError:
            pass
        return real_learn(bound, mission, probes)
    monkeypatch.setattr(cl, "learn", learn)
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *a: {
        "content": {"files": {"policy.py": "def accepts(x):\n    return True\n"}},
        "artifact_id": "fixture-patch", "run_id": "fixture-run"})
    def replay(*args):
        replays.append(threading.get_ident())
        return {"executed": True, "value": True, "execution_id": str(threading.get_ident())}
    monkeypatch.setattr(cl, "_replay", replay)
    def close():
        # Each MCP request binds its own SQLite connection. Share persisted state, not connections.
        bound = api.bind(db_dir=wf.db_dir)
        return cl.at_close(bound, mid)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: close(), range(2)))
    rows = [m for m in wf.missions.messages(mid, to="learning") if cl.CLOSE_REF in m["refs"]]
    assert len(rows) == 1, rows
    # LEAD NOTE 2026-12-09 (wire-learn r1, ruling 2: the second close does no learning and returns None)
    # Was: assert all(outcome and "error" not in outcome for outcome in outcomes), outcomes
    assert sum(outcome is not None for outcome in outcomes) == 1, outcomes
    assert all(outcome is None or "error" not in outcome for outcome in outcomes), outcomes
    assert len(replays) == 1, f"at_close learned {len(learned)} times and replayed {len(replays)} times for one mission"


def test_close_does_not_replay_another_content_grant(world, monkeypatch, tmp_path_factory):
    if not hasattr(cl, "at_close"):
        pytest.skip("at_close introduced after base")
    wf, mid, standard, root = world
    activate(wf)
    forged_grant_is_refused(wf, standard, "0" * 64)  # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 2)
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *a: {
        "content": {"files": {"policy.py": "def accepts(x):\n    return True\n"}},
        "artifact_id": "fixture-patch", "run_id": "fixture-run"})
    @contextmanager
    def directory(**kwargs):
        yield str(tmp_path_factory.mktemp("close-probe-scratch"))
    monkeypatch.setattr(cl.tempfile, "TemporaryDirectory", directory)
    observed = []
    def observe(copy, *args, **kwargs):
        observed.append(copy)
        return [True], {"execution_id": "synthetic-observation"}
    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    row = cl.at_close(wf, mid)
    assert row and "error" not in row, row
    assert observed == [], "close reached repository-code execution using a grant for a different content digest"


def test_summary_and_full_status_are_additive_and_activation_reads_only(world, monkeypatch):
    if not hasattr(cl, "at_close"):
        pytest.skip("new learning and activation fields introduced after base")
    from g6.workforce.missions import MissionStore
    wf, mid, standard, root = world
    with cl.store(wf) as probes:
        theory = cl.propose(probes, KEY, {"module": "policy.py", "function": "accepts", "input": [3],
                                        "baseline_output": True, "candidate_output": False})
    wf.missions.record_event(mid, "message", actor="code", detail={
        "from": "code", "to": "learning", "text": cl.AT_CLOSE,
        "refs": {cl.CLOSE_REF: {"learned": [{"theory_id": theory.theory_id, "probe": PROBE}], "review": None}}},
        idem_key="fixture-learning")
    events = wf.missions.events(mid)
    def write_forbidden(*args, **kwargs):
        pytest.fail("status attempted a mission write")
    monkeypatch.setattr(MissionStore, "record_event", write_forbidden)
    summary = api.status(wf, mid)
    assert summary["learning"]["learned"][0]["status"] == "candidate"
    assert "activation" not in summary
    full = api.status(wf, mid, "full")
    assert full["learning"] == summary["learning"]
    assert full["activation"]["missions"]["finished"] == 1
    assert wf.missions.events(mid) == events
    # Aggregate report contains no repository source, absolute snapshot path, or raw call arguments.
    import json
    serialized = json.dumps(full["activation"])
    for hidden in ("def accepts", str(root), '"arguments"', '"params"'):
        assert hidden not in serialized

