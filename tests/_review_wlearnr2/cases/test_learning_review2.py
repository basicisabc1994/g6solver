"""Durable close recovery, actual replay input binding and stored errors."""
from contextlib import contextmanager
from pathlib import Path
import json
import subprocess
import sys
import time
import pytest
from g6.workforce import api, bench, coding_learning as cl
from .learning_helpers import BASE, KEY, PATCH, PROBE, world, permit, activate, patch, frozen, grant_through_door


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    return world(tmp_path)


def ordinary_scratch(monkeypatch, tmp_path_factory):
    @contextmanager
    def scratch(**kwargs):
        yield str(tmp_path_factory.mktemp("replay"))
    monkeypatch.setattr(cl.tempfile, "TemporaryDirectory", scratch)


@pytest.mark.parametrize("where", ["changed_function", "second_file", "close"])
def test_replay_grant_covers_the_content_that_actually_runs(setup, monkeypatch, tmp_path_factory, where):
    wf, _, _, root = setup
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission over the same bytes, its
    # baseline granted through the door.
    mid, standard = frozen(wf, {"policy.py": root.joinpath("policy.py").read_bytes()})
    root = bench._repo(standard["snapshot"], wf.venture_id)
    assert grant_through_door(wf, mid, standard)["digest"] == standard["baseline_digest"]
    ordinary_scratch(monkeypatch, tmp_path_factory)
    files = {"policy.py": PATCH}
    if where == "second_file":
        files = {"policy.py": BASE, "extra.py": "FLAG = 'new unapproved bytes'\n"}
    observed = []
    def observe(copy, module, function, inputs, scratch, **kwargs):
        observed.append({"digest": bench._digest(copy), "files": {p.name: p.read_text() for p in copy.glob("*.py")}})
        # Safe reviewer-owned source only. No subprocess, network, model or host agent.
        ns = {}
        exec(compile((copy / module).read_text(), "fixture_policy.py", "exec"), ns)
        return [ns[function](inputs[0])], {"execution_id": "fixture-observed"}
    monkeypatch.setattr(cl.patch_checks, "_observe", observe)
    if where == "close":
        activate(wf, {k: standard["task_signature"][k] for k in KEY})  # LEAD NOTE 2026-12-09 (rule 1): its task key
        patch(wf, monkeypatch, files)
        row = cl.at_close(wf, mid)
        result = row["review"]["probes"][0]
        result = {"executed": result["status"] != cl.NOT_RUN, "reason": result["reason"]}
    else:
        result = cl._replay(wf, standard, PROBE, files)
    assert bench._digest(root) == standard["baseline_digest"]
    assert observed == [], ("unapproved content reached execution", standard["baseline_digest"], observed, result)
    assert result["executed"] is False and result["reason"].startswith("G6_E_"), result


def test_changed_snapshot_refuses_with_a_stable_code_and_runs_nothing(setup, monkeypatch):
    wf, _, _, root = setup
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 1): a real frozen mission over the same bytes, its
    # baseline granted through the door.
    mid, standard = frozen(wf, {"policy.py": root.joinpath("policy.py").read_bytes()})
    root = bench._repo(standard["snapshot"], wf.venture_id)
    assert grant_through_door(wf, mid, standard)["digest"] == standard["baseline_digest"]
    (root / "policy.py").write_text(PATCH, encoding="utf-8")
    observed = []
    monkeypatch.setattr(cl.patch_checks, "_observe", lambda *a, **k: observed.append(a))
    got = cl._replay(wf, standard, PROBE, {})
    assert observed == [] and got["executed"] is False
    assert got["reason"].startswith("G6_E_"), got


def test_changed_symlink_target_never_replays_under_the_original_grant(setup, tmp_path, monkeypatch):
    wf, _, standard, root = setup
    target = tmp_path / "review_owned_target.py"
    target.write_text(BASE, encoding="utf-8")
    link = root / "policy.py"
    link.unlink()
    try:
        link.symlink_to(target)
    except OSError as exc:
        pytest.skip("sandbox stopped reviewer-owned symlink setup: " + str(exc))
    assert bench._digest(root) == standard["baseline_digest"]
    permit(wf, standard)
    target.write_text(PATCH, encoding="utf-8")
    observed = []
    monkeypatch.setattr(cl.patch_checks, "_observe", lambda *a, **k: observed.append(a))
    got = cl._replay(wf, standard, PROBE, {})
    assert got["executed"] is False and observed == [], got


def worker(wf, mid, mode, control, asynchronous=False):
    args = [sys.executable, str(Path(__file__).with_name("close_worker.py")), str(wf.db_dir), mid, mode, str(control)]
    if asynchronous:
        return subprocess.Popen(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return subprocess.run(args, text=True, capture_output=True, timeout=30)


def count(control, name):
    path = control / (name + ".log")
    return len(path.read_text().splitlines()) if path.exists() else 0


@pytest.mark.parametrize("crash_at", ["before_learn", "after_replay", "before_row"])
def test_crashed_close_does_not_leave_learning_permanently_invisible(setup, tmp_path, crash_at):
    wf, mid, _, _ = setup
    activate(wf)
    killed = worker(wf, mid, crash_at, tmp_path)
    assert killed.returncode == 73, (killed.stdout, killed.stderr)
    # LEAD NOTE 2026-12-09 (wire-learn r3, ruling d-3 and e: reopen runs crash recovery first). After a crash and a
    # reopen, closed() returns the recovered record marked abandoned, no claim survives and no row is lost.
    recovered = cl.closed(api.bind(db_dir=wf.db_dir), mid)
    assert recovered is not None and recovered.get("abandoned") is True, recovered
    states = [r[0] for r in wf.missions.conn.execute(
        "SELECT state FROM coding_learning_closes WHERE mission_id=?", (mid,)).fetchall()]
    assert "intent" not in states, states
    retried = worker(wf, mid, "normal", tmp_path)
    assert retried.returncode == 0, (retried.stdout, retried.stderr)
    rows = [m for m in wf.missions.messages(mid, to="learning") if cl.CLOSE_REF in m["refs"]]
    assert len(rows) == 1, ("close is permanently claimed with no outcome", retried.stdout,
                            "learn calls", count(tmp_path, "learn"), "replays", count(tmp_path, "replay"))
    assert count(tmp_path, "replay") <= 1, "recovering close replayed a probe twice"


def test_two_process_closes_do_learning_and_replay_once(setup, tmp_path):
    wf, mid, _, _ = setup
    activate(wf)
    first = worker(wf, mid, "hold", tmp_path, asynchronous=True)
    try:
        end = time.monotonic() + 20
        while not (tmp_path / "entered").exists() and first.poll() is None and time.monotonic() < end:
            time.sleep(0.02)
        assert (tmp_path / "entered").exists(), first.communicate(timeout=2)
        second = worker(wf, mid, "normal", tmp_path)
        assert second.returncode == 0, (second.stdout, second.stderr)
    finally:
        (tmp_path / "release").write_text("go")
        out, err = first.communicate(timeout=25)
    assert first.returncode == 0, (out, err)
    outcomes = [json.loads(out), json.loads(second.stdout)]
    assert sum(r is not None for r in outcomes) == 1, outcomes
    assert all(r is None or "error" not in r for r in outcomes), outcomes
    assert count(tmp_path, "learn") == count(tmp_path, "replay") == 1
    assert len([m for m in wf.missions.messages(mid, to="learning") if cl.CLOSE_REF in m["refs"]]) == 1


@pytest.mark.parametrize("home", ["\\".join(("C:", "Users", "review-private", "repo", "a.py")), "/".join(("", "home", "review-private", "repo", "a.py")), "/".join(("", "Users", "review-private", "repo", "a.py"))])
def test_stored_close_error_uses_existing_path_redaction(setup, monkeypatch, home):
    wf, mid, _, _ = setup
    activate(wf)
    def broken(*args):
        raise ValueError("cannot load " + home)
    monkeypatch.setattr(cl, "learn", broken)
    row = cl.at_close(wf, mid)
    assert "review-private" not in row["error"], row
    assert cl.closed(wf, mid)["error"] == row["error"]
    assert "review-private" not in str(wf.missions.messages(mid, to="learning"))


def test_real_isolation_backend():
    from g6.core import confine
    name, why = confine.backend(sys.executable)
    if name is None:
        pytest.skip("real isolation unavailable: " + why)
    assert name
