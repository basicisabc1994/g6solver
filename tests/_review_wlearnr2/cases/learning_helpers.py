from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import pytest
from g6.learning import PromotionPolicy
from g6.workforce import api, bench, coding, coding_learning as cl, objective, truth
from g6.workforce.acceptance import AcceptanceContract
from g6.workforce.decisions import principal

KEY = {"repository_identity": "r" * 64, "module": "policy.py", "function": "accepts"}
SIGNATURE = {"version": 1, "task_kind": "code_change", **KEY, "sha256": "s" * 64}
PROBE = {"module": "policy.py", "function": "accepts", "input": 3, "expected": True}
BASE = "def accepts(x):\n    return x >= 3\n"
PATCH = "def accepts(x):\n    return x > 3\n"


def world(tmp_path):
    assert Path(cl.__file__).resolve().is_relative_to(Path.cwd() / "src")
    wf = api.bind(db_dir=tmp_path / "workforce")
    root = api.repository_dir(wf) / "frozen"
    root.mkdir(parents=True)
    (root / "policy.py").write_text(BASE, encoding="utf-8")
    standard = {"repository": "project", "snapshot": "frozen", "baseline_revision": "a" * 40,
                "baseline_digest": bench._digest(root), "task_signature": SIGNATURE,
                "intake": {}, "scope": {}, "derivation": {}}
    mid = wf.missions.create(wf.venture_id, objective="preserve accepts", risk_tier="R0", budget_cents=0, actor="code")
    wf.missions.accept(mid, AcceptanceContract((), (), "exploratory", "qualified-draft", metadata={"coding": standard}), actor="code")
    wf.missions.cancel(mid, reason="review fixture; no repository runner", actor="code")
    return wf, mid, standard, root


def permit(wf, standard):
    coding.allow_execution(wf, {"repository": standard["repository"], "revision": standard["baseline_revision"],
                                "digest": standard["baseline_digest"], "lines": ["fixture permission"]},
                           reason="review", decided_by="approver:Ada", principal=principal("approver:Ada", channel="approver"))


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


def activate(wf, key=KEY):
    policy = PromotionPolicy(min_pairs=5, min_discordant=3, alpha=0.2)
    with cl.store(wf, promotion_policy=policy) as probes:
        theory = cl.propose(probes, key, {"module": "policy.py", "function": "accepts", "input": [3],
                                        "baseline_output": True, "candidate_output": False})
        variants = [cl.LabelledVariant({"policy.py": str(i)}, regression=i < 3,
                                      label_source={"kind": "hidden_evaluator", "run_id": str(i)}) for i in range(5)]
        decision = cl.validate(probes, theory.theory_id, variants, lambda p, f: {
            "executed": True, "value": int(f["policy.py"]) >= 3, "execution_id": "fixture-" + f["policy.py"]}, policy=policy)
        assert decision.recommendation == "promote"
        cl.approve(probes, decision, lambda lines: "Ada")


def patch(wf, monkeypatch, files=None):
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": files or {"policy.py": PATCH}}, "artifact_id": "fixture-patch", "run_id": "fixture-run"})
