# SPDX-License-Identifier: Apache-2.0
"""Repair 2: content grants, recoverable close intents, compiler scopes and MCP refusals.

Execution adapters are synthetic. Crash and concurrency tests use real child processes
and SQLite connections; no model, host agent or git-writing fixture is used.
"""
from contextlib import contextmanager
from dataclasses import replace
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from g6.algorithm_design import autonomous, codes, step
from g6.workforce import api, bench, coding_learning as cl, repo_tests


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


r1 = _load("repair1_helpers", "test_wire_learn_repair1.py")
world = r1.world


@pytest.mark.parametrize("files", [
    {"policy.py": "def accepts(x): return False\n"},
    {"extra.py": "FLAG = 'unapproved'\n"},
])
def test_f1_actual_replay_bytes_need_their_own_grant(world, monkeypatch, files):
    wf, _, _ = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission, its baseline granted through
    # the door.
    mid, standard = r1._frozen(wf, {"policy.py": b"def accepts(x):\n    return x >= 3\n"})
    assert r1._allow(wf, mid, standard)["digest"] == standard["baseline_digest"]
    observed = []
    monkeypatch.setattr(cl.patch_checks, "_observe", lambda *a, **k: observed.append(a))
    result = cl._replay(wf, standard, r1.PROBE, files)
    assert not observed, "unapproved patched bytes reached the executor"
    assert result["executed"] is False and result["reason"].startswith("G6_E_")


def test_f1_captured_bytes_are_never_reopened(world, tmp_path, monkeypatch):
    wf, _, _ = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission, its baseline granted through
    # the door.
    mid, standard = r1._frozen(wf, {"policy.py": b"def accepts(x):\n    return x >= 3\n"})
    assert r1._allow(wf, mid, standard)["digest"] == standard["baseline_digest"]
    source = bench._repo(standard["snapshot"], wf.venture_id) / "policy.py"
    original = source.read_bytes()
    real_read = Path.read_bytes
    reads, observed = [], []

    def read(path):
        data = real_read(path)
        if path == source:
            reads.append(data)
            source.write_bytes(b"def accepts(x): return False\n")
        return data

    @contextmanager
    def scratch(**kwargs):
        folder = tmp_path / "capture"
        folder.mkdir()
        yield str(folder)

    def observe(copy, *args, **kwargs):
        observed.append((copy / "policy.py").read_bytes())
        return [True], {"execution_id": "fixture"}

    monkeypatch.setattr(Path, "read_bytes", read)
    monkeypatch.setattr(cl.tempfile, "TemporaryDirectory", scratch)
    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    result = cl._replay(wf, standard, r1.PROBE, {})
    assert reads == [original], "the checked source was read again"
    assert observed == [original] and result["executed"] is True


def test_f6_snapshot_drift_has_a_registered_stable_code(world, monkeypatch):
    from g6 import workforce

    wf, _, _ = world
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission, its baseline granted through
    # the door.
    mid, standard = r1._frozen(wf, {"policy.py": b"def accepts(x):\n    return x >= 3\n"})
    assert r1._allow(wf, mid, standard)["digest"] == standard["baseline_digest"]
    root = bench._repo(standard["snapshot"], wf.venture_id)
    (root / "policy.py").write_text("def accepts(x): return False\n", encoding="utf-8")
    observed = []
    monkeypatch.setattr(cl.patch_checks, "_observe", lambda *a, **k: observed.append(a))
    result = cl._replay(wf, standard, r1.PROBE, {})
    code = result["reason"].split(":", 1)[0]
    assert not observed and not result["executed"]
    assert code.startswith("G6_E_") and code in workforce.__g6_refusals__
    corpus = Path(workforce.__file__).parents[1] / "skills/corpus.json"
    assert code in corpus.read_text(encoding="utf-8")


def _wait_for(path, process):
    end = time.monotonic() + 20
    while not path.exists() and process.poll() is None and time.monotonic() < end:
        time.sleep(0.02)
    assert path.exists(), process.communicate(timeout=2)


def _worker(wf, mid, control, mode):
    return subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--worker", str(wf.db_dir), mid,
                             str(control), mode], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def _count(control, kind):
    file = control / (kind + ".log")
    return len(file.read_text().splitlines()) if file.exists() else 0


@pytest.mark.parametrize("point", ["before_learn", "after_replay", "before_row"])
def test_f2_killed_owner_is_recovered_by_a_fresh_process(world, tmp_path, point):
    wf, mid, _ = world
    r1._active(wf)
    child = _worker(wf, mid, tmp_path, point)
    try:
        _wait_for(tmp_path / "entered", child)
        # Kill only the child this test started, at a deterministic crash point.
        child.kill()
        child.communicate(timeout=10)
    finally:
        if child.poll() is None:
            child.kill()
            child.communicate(timeout=10)
    recovery = _worker(wf, mid, tmp_path, "normal")
    out, err = recovery.communicate(timeout=25)
    assert recovery.returncode == 0, (out, err)
    rows = [m["refs"][cl.CLOSE_REF] for m in wf.missions.messages(mid, to="learning") if cl.CLOSE_REF in m["refs"]]
    assert len(rows) == 1, "dead close owner left no recoverable outcome"
    assert rows[0].get("abandoned") is True
    assert _count(tmp_path, "learn") == 1 and _count(tmp_path, "replay") <= 1


def test_f2_two_live_processes_learn_and_replay_once(world, tmp_path):
    wf, mid, _ = world
    r1._active(wf)
    first = _worker(wf, mid, tmp_path, "hold")
    try:
        _wait_for(tmp_path / "entered", first)
        claim = wf.missions.conn.execute("SELECT token, state FROM coding_learning_closes WHERE mission_id=?",
                                         (mid,)).fetchone()
        intents = [m["refs"][cl.CLOSE_INTENT_REF] for m in wf.missions.messages(mid, to="learning")
                   if cl.CLOSE_INTENT_REF in m["refs"]]
        assert claim["state"] == "intent" and [i["token"] for i in intents] == [claim["token"]]
        second = _worker(wf, mid, tmp_path, "normal")
        second_out, second_err = second.communicate(timeout=25)
        assert second.returncode == 0, (second_out, second_err)
        assert json.loads(second_out) is None
    finally:
        (tmp_path / "release").write_text("go", encoding="utf-8")
        out, err = first.communicate(timeout=25)
    assert first.returncode == 0, (out, err)
    assert "error" not in json.loads(out)
    assert _count(tmp_path, "learn") == _count(tmp_path, "replay") == 1
    assert len([m for m in wf.missions.messages(mid, to="learning") if cl.CLOSE_REF in m["refs"]]) == 1


def test_f2_failed_intent_transaction_leaves_no_claim(world, monkeypatch):
    wf, mid, _ = world
    r1._active(wf)
    real_append = type(wf.missions).append_event

    def broken(self, *args, **kwargs):
        if cl.CLOSE_INTENT_REF in args[3].get("refs", {}):
            raise RuntimeError("intent could not be written")
        return real_append(self, *args, **kwargs)

    monkeypatch.setattr(type(wf.missions), "append_event", broken)
    with pytest.raises(RuntimeError, match="intent could not be written"):
        cl.at_close(wf, mid)
    exists = wf.missions.conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='coding_learning_closes'").fetchone()
    if exists:
        assert not wf.missions.conn.execute("SELECT 1 FROM coding_learning_closes WHERE mission_id=?", (mid,)).fetchone()
    assert not wf.missions.messages(mid, to="learning")


def test_f2_legacy_unowned_claim_is_abandoned_without_repeating_work(world, monkeypatch):
    wf, mid, _ = world
    r1._active(wf)
    legacy = Path(wf.db_dir) / f"coding_learning-{hashlib.sha256(mid.encode('utf-8')).hexdigest()}.claim"
    legacy.write_bytes(b"")

    def forbidden(*args):
        pytest.fail("a legacy close may already have performed its effects")

    monkeypatch.setattr(cl, "learn", forbidden)
    assert cl.at_close(wf, mid) is None
    assert cl.closed(wf, mid)["abandoned"] is True


def test_f3_nested_keyword_parameter_and_call_are_alpha_equivalent(tmp_path, monkeypatch):
    mission = r1._mission(tmp_path, monkeypatch)
    monkeypatch.setattr(step, "RUNNER", r1.Runner)
    source = "def double(x):\n    def inner(*, amount): return amount+2\n    return inner(amount=x+x)\n"
    renamed = source.replace("amount", "total").replace("(x)", "(value)").replace("x+x", "value+value")
    candidate = autonomous.PatchProposal(mission.target_path, source, "swe_refactor")
    assert step.run(mission, candidate).code == codes.COUNTEREXAMPLE
    assert step.run(mission, replace(candidate, source=renamed)).code == codes.CANDIDATE_REPEATED


def test_f4_compiler_scopes_keep_globals_out_of_lambda_walrus(tmp_path, monkeypatch):
    # LEAD NOTE 2026-12-09 (wire-learn r2, rulings F1/F4): an unresolvable construct fingerprints as "unknown", which
    # counts as a distinct attempt and never as a repeat; so check behaviour, not that two fingerprints differ.
    mission = r1._mission(tmp_path, monkeypatch)
    monkeypatch.setattr(step, "RUNNER", r1.Runner)
    source = "def double(x):\n    callbacks = [(lambda: (max := 0)) for item in [x]]\n    return max([x, 3])+2\n"
    candidate = autonomous.PatchProposal(mission.target_path, source, "swe_refactor")
    assert step.run(mission, candidate).code != codes.CANDIDATE_REPEATED
    assert step.run(mission, replace(candidate, source=source.replace("max", "min"))).code != codes.CANDIDATE_REPEATED
    plain = "def double(x):\n    return max([x, 3])+2\n"
    assert autonomous._candidate_sha(plain) != "unknown"
    assert autonomous._candidate_sha(plain) != autonomous._candidate_sha(plain.replace("max", "min"))


def test_f3_unresolved_scope_is_unknown_and_never_a_repeat(tmp_path, monkeypatch):
    mission = r1._mission(tmp_path, monkeypatch)
    monkeypatch.setattr(step, "RUNNER", r1.Runner)
    # A dynamic keyword dispatch cannot be bound to one nested function safely.
    source = "def double(x):\n    def f(*, amount): return amount\n    target = f\n    return target(amount=x)\n"
    assert autonomous._candidate_sha(source) == "unknown"
    candidate = autonomous.PatchProposal(mission.target_path, source, "swe_refactor")
    assert step.run(mission, candidate).code == codes.COUNTEREXAMPLE
    assert step.run(mission, candidate).code == codes.COUNTEREXAMPLE


def test_f5_prelaunch_refusal_records_reason_without_spending_attempt(tmp_path, monkeypatch):
    mission = r1._mission(tmp_path, monkeypatch, attempts=1)

    class Refused(r1.Runner):
        def run(self, *args, **kwargs):
            raise repo_tests.RepoRefused("G6_E_ISOLATION_UNAVAILABLE", "boundary unavailable")

    monkeypatch.setattr(step, "RUNNER", Refused)
    candidate = autonomous.PatchProposal(mission.target_path, r1.BAD, "swe_refactor")
    result = step.run(mission, candidate)
    assert result.body["stop"]["attempts_used"] == 0
    entries = autonomous._ledger(None).entries()
    assert any(e["kind"] == "refusal" and e["body"].get("started") is False
               and e["body"].get("code") == "G6_E_ISOLATION_UNAVAILABLE" for e in entries)
    monkeypatch.setattr(step, "RUNNER", r1.Runner)
    assert step.run(mission, candidate).code == codes.COUNTEREXAMPLE


@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("path,withheld", [
    ("\\".join(("C:", "Users", "repair-private", "project")), False),
    ("/".join(("", "home", "repair-private", "project")), False),
    (r"D:\private-place\project", True),
    ("/opt/private-place/project", True),
    ("D%3A%5Cprivate-place%5Cproject", True),
    ("%252Fopt%252Fprivate-place%252Fproject", True),
])
def test_f7_mcp_masks_then_withholds_remaining_rooted_paths(tmp_path, monkeypatch, path, withheld):
    h = _load("wire_door_helpers", "test_wire_learn_2.py")
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", h.ALLOW)

    class Refused(r1.Runner):
        unconfined = ""

        def run(self, *args, **kwargs):
            def fail():
                raise repo_tests.RepoRefused("G6_E_ISOLATION_UNAVAILABLE", "boundary cannot read " + path)
            return step.ConfinedRunner._noted(self, fail)

    monkeypatch.setattr(step, "RUNNER", Refused)
    got = h._invoke("algorithm_design", "autonomous_step", h._step(tmp_path / "repo", r1.BAD))
    shown = json.dumps(got)
    assert got["warning_card"]["code"] == "G6_E_ISOLATION_UNAVAILABLE"
    assert "repair-private" not in shown and "private-place" not in shown
    if withheld:
        assert "boundary cannot read" not in shown


def _child():
    db, mid, control, mode = sys.argv[2:]
    control = Path(control)
    wf = api.bind(db_dir=db)
    real_learn = cl.learn
    real_record = type(wf.missions).record_event
    type(wf.ledger).last_artifact = lambda self, *args: {
        "content": {"files": {"policy.py": "def accepts(x): return True\n"}},
        "artifact_id": "fixture-patch", "run_id": "fixture-run"}

    def mark(kind):
        with (control / (kind + ".log")).open("a", encoding="utf-8") as stream:
            stream.write(str(os.getpid()) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def pause():
        (control / "entered").write_text("ready", encoding="utf-8")
        end = time.monotonic() + 20
        while not (control / "release").exists():
            if time.monotonic() > end:
                raise RuntimeError("parent did not release child")
            time.sleep(0.02)

    def learn(*args):
        mark("learn")
        if mode in ("before_learn", "hold"):
            pause()
        return real_learn(*args)

    def replay(*args):
        mark("replay")
        if mode == "after_replay":
            pause()
        return {"executed": True, "value": True, "execution_id": "fixture"}

    def record(self, *args, **kwargs):
        if mode == "before_row" and cl.CLOSE_REF in kwargs.get("detail", {}).get("refs", {}):
            pause()
        return real_record(self, *args, **kwargs)

    cl.learn, cl._replay = learn, replay
    type(wf.missions).record_event = record
    print(json.dumps(cl.at_close(wf, mid)))


if __name__ == "__main__":
    _child()
