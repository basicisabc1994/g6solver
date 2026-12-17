"""Real database/child-process crash plus deterministic clock jump with a live owner."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import threading
import pytest
from g6.workforce import api, coding_learning as cl
from .helpers import world, r1, h


@pytest.mark.usefixtures("declared_mcp_grants")
def test_mcp_status_recovers_dead_close_owner_on_reopen(world, monkeypatch):
    wf, mid, _ = world
    r1._active(wf)
    child = subprocess.run([sys.executable, str(Path(__file__).with_name("close_worker.py")), str(wf.db_dir), mid],
                           capture_output=True, text=True, timeout=20)
    assert child.returncode == 73, (child.stdout, child.stderr)
    monkeypatch.setenv("G6_WORKFORCE_DB_DIR", str(wf.db_dir))
    got = h._call("g6_mission_status", mission_id=mid, detail="summary")
    assert got.get("mission_id") == mid, got
    rows = [m["refs"][cl.CLOSE_REF] for m in wf.missions.messages(mid, to="learning") if cl.CLOSE_REF in m["refs"]]
    assert len(rows) == 1, ("reopening through MCP left the crashed intent pending", got)
    assert rows[0].get("abandoned") is True, rows


def test_expired_live_owner_cannot_replay_after_abandonment(world, monkeypatch):
    wf, mid, _ = world
    r1._active(wf)
    r1._patch(monkeypatch, wf)
    entered, release = threading.Event(), threading.Event()
    replays = []
    real_learn = cl.learn
    def paused(*args):
        entered.set()
        assert release.wait(15)
        return real_learn(*args)
    def replay(*args):
        replays.append("replayed after abandonment")
        return {"executed": True, "value": True, "execution_id": "review-owned"}
    monkeypatch.setattr(cl, "learn", paused)
    monkeypatch.setattr(cl, "_replay", replay)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(lambda: cl.at_close(api.bind(db_dir=wf.db_dir), mid))
        try:
            assert entered.wait(10)
            if not hasattr(cl, "CLOSE_LEASE_S"):
                pytest.skip("base has no expiring close lease")
            claim = wf.missions.conn.execute("SELECT pid, expires FROM coding_learning_closes WHERE mission_id=?", (mid,)).fetchone()
            assert cl._owner_alive(claim["pid"])
            # Simulate a forward wall-clock correction; do not alter an actual ledger row.
            monkeypatch.setattr(cl.time, "time", lambda: claim["expires"] + 1)
            assert cl.at_close(api.bind(db_dir=wf.db_dir), mid) is None
            assert cl.closed(wf, mid)["abandoned"] is True
        finally:
            release.set()
        first.result(timeout=10)
    assert replays == [], "a fenced-out live owner still executed the probe after recovery abandoned it"


@pytest.mark.parametrize("expiry_offset", [301, 10**10], ids=["ordinary_expiry", "far_future"])
def test_dead_pid_is_recovered_even_with_future_expiry(world, monkeypatch, expiry_offset):
    wf, mid, _ = world
    r1._active(wf)
    if not hasattr(cl, "_close_claim"):
        pytest.skip("base has no journal claim")
    token = cl._close_claim(wf, mid)
    assert token
    # A fixture of the persisted state after owner death. Only the OS reading is stood in for.
    import time
    with wf.missions.conn:
        wf.missions.conn.execute("UPDATE coding_learning_closes SET expires=? WHERE mission_id=?", (time.time()+expiry_offset, mid))
    monkeypatch.setattr(cl, "_owner_alive", lambda pid: False)
    assert cl.at_close(api.bind(db_dir=wf.db_dir), mid) is None
    assert cl.closed(wf, mid)["abandoned"] is True
    assert not cl._close_finish(wf, mid, token, {"learned": [], "review": None})
