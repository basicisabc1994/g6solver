"""Reviewer helpers (review wlearn-fu 1). Real stores, real grants through the product door, real probe promotion.
Only the execution adapter (patch_checks._observe) and, where said, the latest-patch lookup are stood in for."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import subprocess

import pytest

from g6.learning import PromotionPolicy
from g6.workforce import api, bench, coding, coding_learning as cl, objective, truth
from g6.workforce.acceptance import AcceptanceContract

KEY = {"repository_identity": "r" * 64, "module": "policy.py", "function": "accepts"}
SIGNATURE = {"version": 1, "task_kind": "code_change", **KEY, "sha256": "s" * 64}
PROBE = {"module": "policy.py", "function": "accepts", "input": 3, "expected": True}
BASE = b"def accepts(x):\n    return x >= 3\n"
PATCH = b"def accepts(x):\n    return False\n"


def tree_digest(tree):
    """The digest of a {posix name: bytes} tree, written independently of production: names in str order."""
    h = hashlib.sha256()
    for name in sorted(tree):
        h.update(name.encode("utf-8") + b"\0" + tree[name] + b"\0")
    return h.hexdigest()


def git(repo, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               HOME=str(repo.parent), USERPROFILE=str(repo.parent))
    done = subprocess.run(["git", "-c", "user.name=Review", "-c", "user.email=review@example.invalid",
                           "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", "-c", "core.longpaths=true", "-C", str(repo), *args],
                          env=env, capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    return done.stdout.decode().strip()


def write_tree(root, files):
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def repository(wf, name, files):
    """A clean, committed git repository under the venture's repository folder; returns (root, HEAD)."""
    root = api.repository_dir(wf) / name
    root.mkdir(parents=True)
    write_tree(root, files)
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    return root, git(root, "rev-parse", "HEAD")


def allow(wf, name):
    """The product door a person uses (api.allow_execution: execution_terms + the approver's dialog)."""
    return api.allow_execution(wf, name, lambda lines: "Ada", reason="review: a person allows this repository")


# LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): the recorder now refuses a digest-only grant, so a node
# that needs a grant only as setup gets a REAL frozen mission: ``tree`` committed by ``repository``, allowed at HEAD
# through the product door (``allow``; coding.start requires it before it runs the suite), then frozen by
# api.create_coding_mission. Only tests/core/test_mcp_mission.py's Rig stand-ins (truth.run_suite,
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


def frozen(wf, tree, name="project"):
    """(mission id, frozen standard) of a real, closed coding mission over ``tree`` ({posix name: bytes})."""
    repository(wf, name, tree)
    allow(wf, name)
    real = (truth.run_suite, objective.preflight)
    with freeze_suite_stood_in() as stand_ins:
        mid = api.create_coding_mission(wf, "preserve accepts", name, module="policy.py",
                                        function="accepts")["mission_id"]
    assert (truth.run_suite, objective.preflight) == real, "a freeze stand-in outlived the freeze"
    for stood_in in stand_ins:
        with pytest.raises(AssertionError, match="called after the freeze"):
            stood_in()
    wf.missions.cancel(mid, reason="fixture closes without executing code", actor="code")
    return mid, coding.frozen(wf, mid)


def grant_through_door(wf, mid, standard, files=None):
    """The product door for an existing mission: probe its frozen snapshot plus ``files``, then a yes double."""
    return api.allow_execution(wf, standard["repository"], lambda lines: "Ada", reason="review",
                               mission_id=mid, files=dict(files or {}))


def frozen_copy(wf, source, name="frozen"):
    snapshot = api.repository_dir(wf) / name
    coding._snapshot(source, snapshot)  # the copy coding.start freezes (links and caches left out)
    return snapshot


def standard_for(wf, snapshot, revision, repository="project"):
    return {"repository": repository, "snapshot": snapshot.name, "baseline_revision": revision,
            "baseline_digest": bench._digest(snapshot), "task_signature": SIGNATURE,
            "intake": {}, "scope": {}, "derivation": {}}


def closed_mission(wf, standard):
    mid = wf.missions.create(wf.venture_id, objective="preserve accepts", risk_tier="R0", budget_cents=0, actor="code")
    wf.missions.accept(mid, AcceptanceContract((), (), "exploratory", "qualified-draft",
                                             metadata={"coding": standard}), actor="code")
    wf.missions.cancel(mid, reason="fixture closes without executing code", actor="code")
    return mid


def activate_probe(wf):
    """A person-approved probe for KEY, promoted through validate/approve with externally labelled variants."""
    policy = PromotionPolicy(min_pairs=5, min_discordant=3, alpha=0.2)
    with cl.store(wf, promotion_policy=policy) as probes:
        theory = cl.propose(probes, KEY, {"module": "policy.py", "function": "accepts", "input": [3],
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


def patch_lookup(monkeypatch, wf, files):
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *args: {
        "content": {"files": dict(files)}, "artifact_id": "review-patch", "run_id": "review-run"})


def executing(monkeypatch):
    """Stand in for patch_checks._observe: record the materialized tree as it is on disk, then run its module."""
    seen = []

    def observe(copy, module, function, inputs, scratch, **kwargs):
        seen.append({p.relative_to(copy).as_posix(): p.read_bytes() for p in Path(copy).rglob("*") if p.is_file()})
        scope = {}
        exec(compile((Path(copy) / module).read_bytes(), "review-" + module, "exec"), scope)
        return [scope[function](inputs[0])], {"execution_id": "review-execution"}

    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    return seen
