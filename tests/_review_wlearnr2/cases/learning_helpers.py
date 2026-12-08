from pathlib import Path
from g6.learning import PromotionPolicy
from g6.workforce import api, bench, coding, coding_learning as cl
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


def activate(wf):
    policy = PromotionPolicy(min_pairs=5, min_discordant=3, alpha=0.2)
    with cl.store(wf, promotion_policy=policy) as probes:
        theory = cl.propose(probes, KEY, {"module": "policy.py", "function": "accepts", "input": [3],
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
