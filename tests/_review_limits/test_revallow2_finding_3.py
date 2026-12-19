"""Review 2, finding 3: one fact, two rules, when the clock has been set back.

The reader's rule: a reading dated after now is unusable ("future observation"). The writers' rule: that same
reading outranks every observation made now, and a refresh lease dated after now holds every refresh. So after the
clock is set back (a time sync after a wrong start, a resume), each new observation is dropped for as long as the
step was, and when the clock reaches the old reading's date that reading is shown as available, with a small age,
although newer figures were handed over and thrown away.

No clock is compared with a bound here: "the clock was an hour ahead" is a date one hour after the real present,
handed in the way the wrapper hands its own (``--observed-at``, ``now``).
"""
import io
import json
import sys
from datetime import UTC, datetime, timedelta

import pytest

from g6._allowance import statusline
from g6._allowance.store import Store, refresh_codex
from g6.allowance import report

RESET = 4000000000


def _claude(percent):
    return json.dumps({"rate_limits": {"five_hour": {"used_percentage": percent, "resets_at": RESET}}}).encode()


def _codex(percent):
    return {"ordinaryUsageAllowed": True,
            "rateLimits": {"primary": {"usedPercent": percent, "windowDurationMins": 300, "resetsAt": RESET}}}


def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path))
    root = tmp_path / "allowances"
    root.mkdir()
    (root / "settings.json").write_text(json.dumps({"profiles": {"claude": "p", "codex": "p"}}), encoding="utf-8")
    report(refresh=False)  # binds both profiles
    return root


def _observe(monkeypatch, provider, root, percent, at):
    """One observation, through the observer's own entry point (Claude) or the refresh worker (Codex)."""
    if provider == "claude":
        raw = _claude(percent)
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(raw)))
        # The generation is handed over, so no timed lookup can drop the observation on a busy machine.
        statusline.main(["--observe", "--profile=p", "--version=2.1.319", f"--length={len(raw)}",
                         "--observed-at=" + at.isoformat(), f"--generation={Store(root).generation('claude', 'p')}"])
    else:
        from g6.self_maintenance import usage

        monkeypatch.setattr(usage, "codex_limits", lambda: _codex(percent))
        refresh_codex(Store(root), "p", now=lambda: at)


def _share(root, provider):
    identity = "five_hour" if provider == "claude" else "default.primary"
    return next(w for w in Store(root).load(provider, "p").windows if w.identity == identity).used_share


def _row(reply, provider):
    identity = "five_hour" if provider == "claude" else "default.primary"
    return next(w for w in reply["providers"][provider]["windows"] if w["identity"] == identity)


@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_an_observation_made_after_the_clock_was_set_back_is_kept(tmp_path, monkeypatch, provider):
    root = _home(tmp_path, monkeypatch)
    now = datetime.now(UTC)
    ahead = now + timedelta(hours=1)
    _observe(monkeypatch, provider, root, 50, ahead)  # read while the clock was an hour ahead
    assert _share(root, provider) == .5
    _observe(monkeypatch, provider, root, 99, now)  # the clock is right again; the window has filled
    assert _share(root, provider) == .99, "the figures handed over last were dropped for a reading dated after now"


@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_the_reading_from_the_clock_that_was_ahead_is_never_shown_as_available_later(tmp_path, monkeypatch, provider):
    root = _home(tmp_path, monkeypatch)
    now = datetime.now(UTC)
    ahead = now + timedelta(hours=1)
    _observe(monkeypatch, provider, root, 50, ahead)
    _observe(monkeypatch, provider, root, 99, now)
    # An hour on, the clock reaches the old reading's date. Nothing has been observed since the 99%.
    row = _row(report(now=ahead + timedelta(seconds=10), refresh=False), provider)
    assert (row["availability"], row["headroom_share"]) != ("available", .5), (
        "an hour-old reading is shown as available, ten seconds old, after newer figures were thrown away")


def test_a_refresh_lease_dated_after_now_does_not_hold_the_refreshes_of_the_present(tmp_path):
    store = Store(tmp_path)
    store.bind("codex", "p")
    now = datetime.now(UTC)
    assert store.claim_refresh("codex", "p", now + timedelta(hours=1), 60)  # claimed while the clock was ahead
    assert store.claim_refresh("codex", "p", now, 60), "no refresh can start until the clock passes the old lease"


@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_control_an_older_observation_that_arrives_late_is_still_dropped(tmp_path, monkeypatch, provider):
    """Observers end in any order; without a clock step the later date wins, whatever a repair of the above does."""
    root = _home(tmp_path, monkeypatch)
    now = datetime.now(UTC)
    _observe(monkeypatch, provider, root, 70, now - timedelta(seconds=5))
    _observe(monkeypatch, provider, root, 50, now - timedelta(seconds=10))
    assert _share(root, provider) == .7


@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_control_a_reading_is_available_inside_its_age_and_stale_past_it(tmp_path, monkeypatch, provider):
    root = _home(tmp_path, monkeypatch)
    at = datetime.now(UTC) - timedelta(seconds=5)
    _observe(monkeypatch, provider, root, 50, at)
    assert _row(report(now=at + timedelta(seconds=10), refresh=False), provider)["availability"] == "available"
    late = _row(report(now=at + timedelta(seconds=121), refresh=False), provider)
    assert (late["availability"], late["headroom_share"]) == ("stale", None)


def test_control_equal_dates_with_different_figures_are_unknown_and_keep_the_stronger_constraint(tmp_path, monkeypatch):
    root = _home(tmp_path, monkeypatch)
    at = datetime.now(UTC) - timedelta(seconds=5)
    for first, second in ((50, 99), (99, 50)):
        _observe(monkeypatch, "claude", root, first, at)
        _observe(monkeypatch, "claude", root, second, at)
        row = _row(report(now=at + timedelta(seconds=10), refresh=False), "claude")
        assert row["used_share"] == .99 and row["availability"] != "available"
        at += timedelta(seconds=1)
