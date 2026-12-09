"""Reviewer helpers (review wlearn-fu 2). Real stores, real grants, real frozen acceptance; only the execution adapter
(patch_checks._observe) is stood in for, and records the tree that was materialized as it is on disk."""
import hashlib
import inspect
import os
from pathlib import Path
import subprocess

import pytest

from g6.workforce import api, bench, coding, coding_learning as cl
from g6.workforce.acceptance import AcceptanceContract
from g6.workforce.decisions import principal

SIGNATURE = {"version": 1, "task_kind": "code_change", "repository_identity": "r" * 64, "module": "policy.py",
             "function": "accepts", "sha256": "s" * 64}
BASE = b"def accepts(x):\n    return x >= 3\n"
PATCH = b"def accepts(x):\n    return False\n"
CHANGED = "G6_E_WORKFORCE_PROBE_CONTENT_CHANGED:"
REVISION = "a" * 40


def tree_digest(tree):
    """The digest of a {posix name: bytes} tree, written independently of production: names in str order."""
    h = hashlib.sha256()
    for name in sorted(tree):
        h.update(name.encode("utf-8") + b"\0" + tree[name] + b"\0")
    return h.hexdigest()


def door_takes_a_patch():
    return "mission_id" in inspect.signature(api.allow_execution).parameters


def git(repo, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               HOME=str(repo.parent), USERPROFILE=str(repo.parent))
    done = subprocess.run(["git", "-c", "user.name=Review", "-c", "user.email=review@example.invalid",
                           "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", "-c", "core.longpaths=true",
                           "-C", str(repo), *args], env=env, capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    return done.stdout.decode().strip()


def write_tree(root, files):
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def bind(tmp_path, monkeypatch, venture=None):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    return api.bind(db_dir=tmp_path / "workforce") if venture is None else api.bind(venture=venture,
                                                                                    db_dir=tmp_path / "workforce")


def frozen_world(wf, files, *, permitted, snapshot="frozen", repository="project"):
    """A frozen snapshot holding ``files`` and a closed mission whose standard names it (with ``permitted`` files)."""
    root = api.repository_dir(wf) / snapshot
    root.mkdir(parents=True)
    write_tree(root, files)
    standard = {"repository": repository, "snapshot": snapshot, "baseline_revision": REVISION,
                "baseline_digest": tree_digest(files), "task_signature": SIGNATURE,
                "intake": {}, "scope": {}, "derivation": {}, "permissions": {"files": list(permitted)}}
    mid = wf.missions.create(wf.venture_id, objective="preserve accepts", risk_tier="R0", budget_cents=0, actor="code")
    wf.missions.accept(mid, AcceptanceContract((), (), "exploratory", "qualified-draft",
                                             metadata={"coding": standard}), actor="code")
    wf.missions.cancel(mid, reason="fixture closes without executing code", actor="code")
    return mid, standard, root


def permit(wf, standard, digest):
    """A grant recorded as the product records one (coding.allow_execution), for an exact digest."""
    coding.allow_execution(wf, {"repository": standard["repository"], "revision": standard["baseline_revision"],
                                "digest": digest, "lines": ["review permission"]}, reason="review",
                           decided_by="approver:Ada", principal=principal("approver:Ada", channel="approver"))


def executing(monkeypatch):
    """Stand in for patch_checks._observe: record the materialized tree as it is on disk, then run its module."""
    seen = []

    def observe(copy, module, function, inputs, scratch, **kwargs):
        tree = {p.relative_to(copy).as_posix(): p.read_bytes() for p in Path(copy).rglob("*") if p.is_file()}
        seen.append(tree)
        scope = {}
        exec(compile((Path(copy) / module).read_bytes(), "review-" + module, "exec"), scope)
        return [scope[function](inputs[0])], {"execution_id": "review-execution"}

    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    return seen


def never_materialized(monkeypatch):
    def executed(*args, **kwargs):
        pytest.fail("bytes outside the grant were executed")

    def materialized(*args, **kwargs):
        pytest.fail("bytes outside the grant were materialized in a run directory")

    monkeypatch.setattr(cl.patch_checks, "_observe", executed)
    monkeypatch.setattr(cl.tempfile, "TemporaryDirectory", materialized)


def short_names_here() -> bool:
    """Whether the folder replays materialize in (tempfile's, i.e. TEMP) generates NTFS 8.3 short names."""
    probe = Path(os.environ["TEMP"]) / ("sn" + os.urandom(4).hex())
    probe.mkdir()
    (probe / "policymodule.py").write_bytes(b"")
    try:
        return (probe / "POLICY~1.PY").exists()
    finally:
        (probe / "policymodule.py").unlink()
        probe.rmdir()
