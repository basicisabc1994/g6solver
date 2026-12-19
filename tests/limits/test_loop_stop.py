"""Assigned loop-stop limits: durable stops, truthful holds, and conservative pacing."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from g6._allowance import store as allowance_store
from g6._allowance.readers import codex_reading
from g6._allowance.store import Store
from g6.core.llm import LLMError
from g6.mcp import improve
from g6.metaharness import coding, loop as loops, runner
from g6.operator.store import OperatorStore
from g6.self_maintenance import envelope, usage
from g6.self_maintenance.pacing import AccountReading, BudgetMeter, ProviderWindow
from g6.workforce import mutation_check, repo_tests
from tests.core.test_consent_binding import Rig

START = datetime(2026, 11, 1, tzinfo=UTC)
NOW, RESET = START + timedelta(days=6), START + timedelta(days=7)


def _started(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    assert rig.call("g6_improve_enrol")["code"] == runner.ENROLLED
    monkeypatch.setattr(improve, "_spawn", lambda *args: SimpleNamespace(poll=lambda: None))
    monkeypatch.setattr(improve, "_watch", lambda *args: improve._envelope(
        "qualified-draft", improve.STARTED, "fixture runner", running=True))
    assert rig.call("g6_improve_start")["code"] == improve.STARTED
    assert runner._gate(rig.root, rig.settings) == ("", "")
    return rig


@pytest.mark.parametrize("reason", ["ordinary stop", "\ud800", "\x00\udfff"])
def test_stop_reason_cannot_keep_an_approved_start_live(tmp_path, monkeypatch, reason):
    """review-cfufu2r1#1; the ordinary reason is the passing control."""
    rig = _started(tmp_path, monkeypatch)
    reply = improve.stop(str(rig.root), reason)
    assert reply["code"] == improve.STOP_ASKED
    assert reply["canonical_stop_id"] and reply["recorded"]["the stop"] is True
    assert runner._gate(rig.root, rig.settings)[0]
    assert envelope.stop_standing(rig.root)


def test_stop_survives_a_fresh_python_process(tmp_path, monkeypatch):
    """review-cfufu2r1#1; child admission must not depend on the parent's latches."""
    rig = _started(tmp_path, monkeypatch)
    assert improve.stop(str(rig.root), "\ud800")["code"] == improve.STOP_ASKED
    script = """
import json, sys
from pathlib import Path
from g6.metaharness import runner
root = Path(sys.argv[1])
settings = json.loads((root / 'settings.json').read_text(encoding='utf-8'))
code, reason = runner._gate(root, settings)
assert code and reason, (code, reason)
print('stopped after restart')
"""
    child = subprocess.run([sys.executable, "-X", "utf8", "-c", script, str(rig.root)],
                           capture_output=True, text=True, timeout=30)
    assert child.returncode == 0, child.stderr
    assert child.stdout.strip() == "stopped after restart"


def test_unreadable_canonical_stop_refuses_a_new_start(tmp_path, monkeypatch):
    """review-cfufu2r1#1; malformed on-disk bytes need no permission changes."""
    rig = _started(tmp_path, monkeypatch)
    reply = improve.stop(str(rig.root), "stop")
    assert reply["code"] == improve.STOP_ASKED
    canonical = rig.root / envelope.STOP_RECORDS / reply["canonical_stop_id"] / "stop.json"
    canonical.write_bytes(b"not json")
    assert runner._gate(rig.root, rig.settings)[0] == envelope.STOP_UNREADABLE
    launched = []
    monkeypatch.setattr(improve, "_spawn", lambda *args: launched.append(args))
    before = (rig.root / envelope.CYCLE_LOG).read_bytes()
    refused = improve.start(rig.root, "Ada")
    assert refused["code"] == envelope.STOP_UNREADABLE
    assert not launched and (rig.root / envelope.CYCLE_LOG).read_bytes() == before


@pytest.mark.parametrize("failure", [None, OSError, RuntimeError])
def test_provider_limit_precedes_its_optional_note(failure):
    """review-frzfu4#3; the successful note is the control."""
    store = OperatorStore(":memory:", clock=lambda: NOW)
    try:
        meter = BudgetMeter((ProviderWindow("codex", 100, START, reserve_share=0),), store=store)
        assert meter.reserve("codex", NOW, 1).admitted
        written = []

        def note(provider, until, tick):
            assert not meter.reserve(provider, NOW, 1).admitted
            written.append((provider, until, tick))
            if failure:
                raise failure("note failed")

        loop = loops.ShadowLoop.__new__(loops.ShadowLoop)
        loop.meter, loop.log = meter, SimpleNamespace(limit=note)
        loop.requests = SimpleNamespace(closed=SimpleNamespace(tick="lane-tick"))
        loop._keep_limit("codex", RESET)
        held = meter.reserve("codex", NOW, 1)
        assert written == [("codex", RESET.isoformat(), "lane-tick")]
        assert not held.admitted and held.wait_until == RESET
    finally:
        store.close()


@pytest.mark.parametrize("unknown", [False, True], ids=["stated-refusal-control", "unknown-outcome"])
def test_unknown_outcome_has_its_own_latch_record_and_replay_words(tmp_path, unknown):
    """review-refufu2r4#2; exercise latch, persisted cycle, and repeat admission."""
    requests = loops._Requests(now=lambda: NOW)
    requests.open(10, RESET)
    said = (usage.HOST_UNKNOWN if unknown else usage.MODEL_REFUSED) + ": fixture outcome"
    with pytest.raises(loops._Refused):
        requests.at_a_refusal(LLMError(said), "fixture-request")
    requests.close()
    ended = requests.closed
    assert (ended.refusal is None) is unknown
    assert (ended.hold is not None) is unknown
    loop = loops.ShadowLoop.__new__(loops.ShadowLoop)
    loop._met = ([], ended.refusal, False, None, ended.hold)
    row = {"at": NOW.isoformat(), "outcome": "blocked", "code": loops.CYCLE, "reason": ""}
    statuses = loop._carried(row)
    expected = loops.HOST_UNKNOWN if unknown else loops.CLASSIFIER_STOP
    assert statuses[0]["code"] == expected
    log = envelope.CycleLog(tmp_path / envelope.CYCLE_LOG)
    log.cycle(row)
    saved = envelope.CycleLog(tmp_path / envelope.CYCLE_LOG).cycles()[-1]
    assert ("unknown_hold" in saved) is unknown
    assert ("classifier_stop" in saved) is not unknown
    with pytest.raises(LLMError) as replay:
        requests.admit(identity="fixture-request")
    assert ("was refused" in str(replay.value)) is not unknown


@pytest.mark.parametrize("reset", [RESET, None])
@pytest.mark.parametrize("backwards", [False, True])
def test_second_meter_does_not_absorb_a_later_charge(tmp_path, reset, backwards):
    """review-wksfu4#2; 60 read plus 30 later charged must refuse 20 more."""
    clock, held = [NOW], [None]
    one = OperatorStore(tmp_path / "operator.db", clock=lambda: clock[0])
    two = OperatorStore(tmp_path / "operator.db", clock=lambda: clock[0])
    window = (ProviderWindow("codex", 100, START, reserve_share=0),)
    try:
        first = BudgetMeter(window, store=one)
        second = BudgetMeter(window, store=two, read_account=lambda *_: held[0])
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted
        clock[0] += timedelta(minutes=2)
        taken = clock[0]
        held[0] = AccountReading(used=60, estimated=False, read_at=taken, resets_at=reset)
        if backwards:
            clock[0] -= timedelta(minutes=1)
        assert first.settle(spend, 30) == 30
        clock[0] = taken + timedelta(seconds=1)
        assert not second.reserve("codex", clock[0], 20).admitted
    finally:
        one.close()
        two.close()


def test_charge_before_the_reading_is_already_inside_it():
    """Control for review-wksfu4#2: an earlier charge must not be counted twice."""
    store = OperatorStore(":memory:", clock=lambda: NOW)
    try:
        held = [None]
        meter = BudgetMeter((ProviderWindow("codex", 100, START, reserve_share=0),),
                            store=store, read_account=lambda *_: held[0])
        spend = meter.reserve("codex", NOW, 30)
        assert spend.admitted and meter.settle(spend, 30) == 30
        later = NOW + timedelta(seconds=1)
        held[0] = AccountReading(used=60, estimated=False, read_at=later, resets_at=RESET)
        meter.tell("codex", later)
        assert meter.reserve("codex", later, 20).admitted
    finally:
        store.close()


@pytest.mark.parametrize("announced", [False, True], ids=["late-cache", "announced-when-taken-control"])
def test_a_delayed_reading_needs_its_order_announced_before_absorbing_charges(tmp_path, announced):
    """An unseen cached timestamp cannot establish order; a reader's timely tell can."""
    clock, held = [NOW], [None]
    path = tmp_path / "operator.db"
    one = OperatorStore(path, clock=lambda: clock[0])
    two = OperatorStore(path, clock=lambda: clock[0])
    try:
        window = (ProviderWindow("codex", 100, START, reserve_share=0),)
        first = BudgetMeter(window, store=one)
        second = BudgetMeter(window, store=two, read_account=lambda *_: held[0])
        spend = first.reserve("codex", clock[0], 30)
        clock[0] += timedelta(seconds=1)
        assert spend.admitted and first.settle(spend, 30) == 30
        clock[0] += timedelta(seconds=1)
        taken = clock[0]
        held[0] = AccountReading(used=60, estimated=False, read_at=taken, resets_at=RESET)
        if announced:
            second.tell("codex", taken)
        clock[0] += timedelta(seconds=1)
        # Repeated delivery must not turn a delayed timestamp into timing evidence.
        for _ in range(2):
            assert second.reading("codex", clock[0]).used == (60 if announced else 90)
        extra = second.reserve("codex", clock[0], 20)
        assert extra.admitted is announced
    finally:
        one.close()
        two.close()


def test_a_reading_received_when_taken_remains_usable_from_cache():
    """A capture announced before callback delivery can absorb an earlier charge on later looks too."""
    clock, held = [NOW], [None]
    store = OperatorStore(":memory:", clock=lambda: clock[0])
    try:
        meter = BudgetMeter((ProviderWindow("codex", 100, START, reserve_share=0),),
                            store=store, read_account=lambda *_: held[0])
        spend = meter.reserve("codex", clock[0], 30)
        assert spend.admitted and meter.settle(spend, 30) == 30
        clock[0] += timedelta(seconds=1)
        held[0] = AccountReading(used=60, estimated=False, read_at=clock[0], resets_at=RESET)
        meter.tell("codex", clock[0])
        assert meter.reading("codex", clock[0]).used == 60
        clock[0] += timedelta(seconds=1)
        assert meter.reserve("codex", clock[0], 20).admitted
    finally:
        store.close()


def test_a_cached_future_time_does_not_gain_order_when_the_clock_catches_up():
    """The same delayed snapshot cannot acquire timing evidence on a later look."""
    clock, held = [NOW], [None]
    store = OperatorStore(":memory:", clock=lambda: clock[0])
    try:
        meter = BudgetMeter((ProviderWindow("codex", 100, START, reserve_share=0),),
                            store=store, read_account=lambda *_: held[0])
        spend = meter.reserve("codex", clock[0], 30)
        assert spend.admitted and meter.settle(spend, 30) == 30
        future = NOW + timedelta(seconds=2)
        held[0] = AccountReading(used=60, estimated=False, read_at=future, resets_at=RESET)
        assert meter.reading("codex", clock[0]).used == 90
        clock[0] = future
        assert not meter.reserve("codex", clock[0], 20).admitted
    finally:
        store.close()


def test_binding_a_reader_with_a_cached_reading_does_not_establish_its_order():
    """A snapshot read before binding has not announced its time to this store."""
    clock = [NOW]
    store = OperatorStore(":memory:", clock=lambda: clock[0])
    window = (ProviderWindow("codex", 100, START, reserve_share=0),)
    try:
        first = BudgetMeter(window, store=store)
        spend = first.reserve("codex", clock[0], 30)
        taken = NOW + timedelta(minutes=2)
        reader = usage.AccountReader(window, ask={"codex": lambda: {
            "ordinaryUsageAllowed": True, "rateLimits": {"primary": {
                "usedPercent": 60, "windowDurationMins": 10080, "resetsAt": RESET.timestamp()}}}})
        reader.read_now(taken)
        clock[0] = taken - timedelta(minutes=1)
        assert spend.admitted and first.settle(spend, 30) == 30
        second = BudgetMeter(window, store=store, read_account=reader)
        clock[0] = taken + timedelta(seconds=1)
        assert not second.reserve("codex", clock[0], 20).admitted
        # A new snapshot announced after binding can include the earlier charge.
        reader.read_now(clock[0])
        assert second.reserve("codex", clock[0], 20).admitted
    finally:
        store.close()


@pytest.mark.parametrize("restart", [False, True], ids=["same-meter", "reopened-store"])
@pytest.mark.parametrize("delivery", ["catchup", "late", "announced"])
def test_first_cached_delivery_keeps_charges_additive(tmp_path, delivery, restart):
    """PR-2: wall-clock equality is not capture evidence; announcing capture is the control."""
    clock, cached = [NOW], [None]
    path = tmp_path / "operator.db"
    one = OperatorStore(path, clock=lambda: clock[0])
    two = OperatorStore(path, clock=lambda: clock[0])
    window = (ProviderWindow("codex", 100, START, reserve_share=0),)
    try:
        first = BudgetMeter(window, store=one)
        second = BudgetMeter(window, store=two, read_account=lambda *_: cached[0])
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted
        taken = NOW + timedelta(minutes=2)
        clock[0] = taken
        cached[0] = AccountReading(used=60, estimated=False, read_at=taken, resets_at=RESET)
        if delivery == "announced":
            second.tell("codex", taken)
        clock[0] -= timedelta(minutes=1)
        assert first.settle(spend, 30) == 30
        if restart:
            two.close()
            two = OperatorStore(path, clock=lambda: clock[0])
            second = BudgetMeter(window, store=two, read_account=lambda *_: cached[0])
        clock[0] = taken + (timedelta(seconds=1) if delivery == "late" else timedelta())
        extra = second.reserve("codex", clock[0], 20)
        assert extra.used == 90 and not extra.admitted
    finally:
        one.close()
        two.close()


@pytest.mark.parametrize("restart", [False, True], ids=["same-meter", "reopened-store"])
@pytest.mark.parametrize("announced", [False, True], ids=["future-delivery", "capture-control"])
def test_capture_provenance_survives_reopening(tmp_path, announced, restart):
    """PR-1: reopening neither orders a future delivery nor loses included charges."""
    clock, cached = [NOW], [None]
    path = tmp_path / "operator.db"
    store = OperatorStore(path, clock=lambda: clock[0])
    window = (ProviderWindow("codex", 100, START, reserve_share=0),)
    try:
        meter = BudgetMeter(window, store=store, read_account=lambda *_: cached[0])
        spend = meter.reserve("codex", clock[0], 30)
        assert spend.admitted and meter.settle(spend, 30) == 30
        taken = NOW + timedelta(seconds=2)
        cached[0] = AccountReading(used=60, estimated=False, read_at=taken, resets_at=RESET)
        if announced:
            clock[0] = taken
            meter.tell("codex", taken)
        assert meter.reading("codex", clock[0]).used == (60 if announced else 90)
        if restart:
            store.close()
            store = OperatorStore(path, clock=lambda: clock[0])
            meter = BudgetMeter(window, store=store, read_account=lambda *_: cached[0])
        clock[0] = taken + (timedelta(seconds=1) if announced else timedelta())
        extra = meter.reserve("codex", clock[0], 20)
        assert extra.used == (60 if announced else 90)
        assert extra.admitted is announced
    finally:
        store.close()


@pytest.mark.parametrize("legacy", [False, True], ids=["known-capture-control", "legacy-no-provenance"])
def test_legacy_reading_floor_cannot_supply_capture_provenance(tmp_path, legacy):
    """PR-3: opening an older folder must not infer order from its reading floor."""
    clock, cached = [NOW], [None]
    path = tmp_path / "operator.db"
    store = OperatorStore(path, clock=lambda: clock[0])
    window = (ProviderWindow("codex", 100, START, reserve_share=0),)
    try:
        meter = BudgetMeter(window, store=store, read_account=lambda *_: cached[0])
        spend = meter.reserve("codex", clock[0], 30)
        assert spend.admitted and meter.settle(spend, 30) == 30
        clock[0] += timedelta(seconds=1)
        cached[0] = AccountReading(used=60, estimated=False, read_at=clock[0], resets_at=RESET)
        meter.tell("codex", clock[0])
        if legacy:
            store.script("DROP TABLE IF EXISTS week_reading_provenance")
        store.close()
        store = OperatorStore(path, clock=lambda: clock[0])
        meter = BudgetMeter(window, store=store, read_account=lambda *_: cached[0])
        extra = meter.reserve("codex", clock[0], 20)
        assert extra.used == (90 if legacy else 60)
        assert extra.admitted is not legacy
    finally:
        store.close()


@pytest.mark.parametrize("rollback", [False, True], ids=["committed-control", "rolled-back-capture"])
def test_reading_and_capture_provenance_commit_together(rollback):
    """PR-1: a failed reading transaction must not leave process-local ordering evidence."""
    clock, cached = [NOW], [None]
    store = OperatorStore(":memory:", clock=lambda: clock[0])
    try:
        meter = BudgetMeter((ProviderWindow("codex", 100, START, reserve_share=0),),
                            store=store, read_account=lambda *_: cached[0])
        spend = meter.reserve("codex", clock[0], 30)
        assert spend.admitted and meter.settle(spend, 30) == 30
        taken = NOW + timedelta(seconds=1)
        clock[0] = taken
        cached[0] = AccountReading(used=60, estimated=False, read_at=taken, resets_at=RESET)
        if rollback:
            with pytest.raises(RuntimeError, match="abort capture"):
                with meter.scope.immediate():
                    meter.tell("codex", taken)
                    raise RuntimeError("abort capture")
        else:
            meter.tell("codex", taken)
        clock[0] += timedelta(seconds=1)
        extra = meter.reserve("codex", clock[0], 20)
        assert extra.used == (90 if rollback else 60)
        assert extra.admitted is not rollback
    finally:
        store.close()


def _week_reply(percent):
    return {"ordinaryUsageAllowed": True, "rateLimits": {"primary": {
        "usedPercent": percent, "windowDurationMins": 10080, "resetsAt": RESET.timestamp()}}}


@pytest.mark.parametrize("restart", [False, True], ids=["same-process", "reopened"])
@pytest.mark.parametrize("snapshot", ["distinct-time-control", "shared-time", "identical-values"])
def test_capture_belongs_to_one_snapshot(tmp_path, snapshot, restart):
    """PR2-C1: another reader's capture never orders a cached snapshot, even with identical values."""
    clock = [NOW]
    path = tmp_path / "operator.db"
    one = OperatorStore(path, clock=lambda: clock[0])
    two = OperatorStore(path, clock=lambda: clock[0])
    windows = (ProviderWindow("codex", 100, START, reserve_share=0),)
    try:
        first = BudgetMeter(windows, store=one)
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted
        taken = NOW + timedelta(minutes=2)
        clock[0] = taken
        cached = usage.AccountReader(windows, ask={"codex": lambda: _week_reply(60)})
        cached.refresh(taken)
        clock[0] -= timedelta(minutes=1)
        assert first.settle(spend, 30) == 30
        clock[0] = taken + (timedelta(seconds=1) if snapshot == "distinct-time-control" else timedelta())
        percent = 60 if snapshot == "identical-values" else 90
        live = usage.AccountReader(windows, ask={"codex": lambda: _week_reply(percent)})
        live_meter = BudgetMeter(windows, store=two, read_account=live)
        live.refresh(clock[0])
        assert live_meter.reading("codex", clock[0]).used == percent
        if restart:
            two.close()
            two = OperatorStore(path, clock=lambda: clock[0])
        replay = BudgetMeter(windows, store=two, read_account=cached)
        extra = replay.reserve("codex", clock[0], 20)
        assert extra.used == 90 and not extra.admitted
    finally:
        one.close()
        two.close()


@pytest.mark.parametrize("restart", [False, True], ids=["same-process", "reopened"])
@pytest.mark.parametrize("settlement", ["before-fetch-control", "during-fetch-equal-clock", "during-fetch-rollback"])
def test_capture_requires_an_unchanged_settlement_position(tmp_path, settlement, restart):
    """PR2-C2: a settlement during the fetch stays additive despite clock rollback; earlier ones are included."""
    clock = [NOW]
    path = tmp_path / "operator.db"
    one = OperatorStore(path, clock=lambda: clock[0])
    two = OperatorStore(path, clock=lambda: clock[0])
    windows = (ProviderWindow("codex", 100, START, reserve_share=0),)
    try:
        first = BudgetMeter(windows, store=one)
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted
        before = settlement == "before-fetch-control"
        if before:
            assert first.settle(spend, 30) == 30
        taken = NOW + timedelta(minutes=2)
        clock[0] = taken

        def ask():
            answer = _week_reply(60)
            if not before:
                if settlement == "during-fetch-rollback":
                    clock[0] -= timedelta(minutes=1)
                assert first.settle(spend, 30) == 30
            return answer

        reader = usage.AccountReader(windows, ask={"codex": ask})
        meter = BudgetMeter(windows, store=two, read_account=reader)
        reader.refresh(taken)
        cached = reader.readings["codex"]
        assert not cached.unread and cached.read_at == taken
        if restart:
            two.close()
            two = OperatorStore(path, clock=lambda: clock[0])
            meter = BudgetMeter(windows, store=two, read_account=lambda *_: cached)
        clock[0] = taken + timedelta(seconds=1)
        extra = meter.reserve("codex", clock[0], 20)
        assert extra.used == (60 if before else 90)
        assert extra.admitted is before
    finally:
        one.close()
        two.close()


@pytest.mark.parametrize("restart", [False, True], ids=["same-process", "reopened"])
@pytest.mark.parametrize("next_reply", ["failed-fetch-control", "no-week"])
def test_a_retained_exact_figure_keeps_its_capture(tmp_path, next_reply, restart):
    """Review 3 C1: a reply with no week keeps the exact figure it held, and that figure still includes the 30 settled
    before it was captured; only its limit moved, so it is the same snapshot, not a new unannounced one."""
    clock = [NOW]
    path = tmp_path / "operator.db"
    store = OperatorStore(path, clock=lambda: clock[0])
    windows = (ProviderWindow("codex", 100, START, reserve_share=0),)
    try:
        first = BudgetMeter(windows, store=store)
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted and first.settle(spend, 30) == 30
        answers = [_week_reply(60)]
        reader = usage.AccountReader(windows, ask={"codex": lambda: answers[0]})
        meter = BudgetMeter(windows, store=store, read_account=reader)
        clock[0] += timedelta(seconds=1)
        reader.read_now(clock[0])
        captured = reader.readings["codex"]
        answers[0] = {} if next_reply == "failed-fetch-control" else {"ordinaryUsageAllowed": True, "rateLimits": {
            "primary": {"usedPercent": 10, "windowDurationMins": 300, "resetsAt": RESET.timestamp()}}}
        clock[0] += timedelta(minutes=16)
        reader.refresh(clock[0])
        kept = reader.readings["codex"]
        assert kept.used == 60 and not kept.estimated and kept.read_at == captured.read_at
        if restart:
            store.close()
            store = OperatorStore(path, clock=lambda: clock[0])
            meter = BudgetMeter(windows, store=store, read_account=lambda *_: kept)
        extra = meter.reserve("codex", clock[0], 20)
        assert (extra.used, extra.admitted) == (60, True)
    finally:
        store.close()


@pytest.mark.parametrize("restart", [False, True], ids=["same-process", "reopened"])
@pytest.mark.parametrize("overlap", [False, True], ids=["single-fetch-control", "overlapping-fetch"])
def test_each_fetch_announces_with_its_own_settlement_position(tmp_path, overlap, restart):
    """Review 3 C2: a second fetch that starts while the first is still waiting on the account takes its own position;
    the first, which began before the 30 settled, must not borrow it, so its 60 stays additive."""
    clock = [NOW]
    path = tmp_path / "operator.db"
    one = OperatorStore(path, clock=lambda: clock[0])
    two = OperatorStore(path, clock=lambda: clock[0])
    windows = (ProviderWindow("codex", 100, START, reserve_share=0),)
    try:
        first = BudgetMeter(windows, store=one)
        spend = first.reserve("codex", clock[0], 30)
        assert spend.admitted
        taken = NOW + timedelta(minutes=2)
        clock[0] = taken
        asked = []

        def ask():
            asked.append(len(asked))
            if len(asked) > 1:
                return _week_reply(90)              # the overlapping fetch, after the 30 settled
            snapshot = _week_reply(60)              # taken before the 30 settled
            clock[0] = taken - timedelta(minutes=1)
            assert first.settle(spend, 30) == 30
            if overlap:
                reader.read_now(clock[0])           # another fetch on the same reader while this one is out
                assert reader.readings["codex"].used == 90
            return snapshot

        reader = usage.AccountReader(windows, ask={"codex": ask})
        meter = BudgetMeter(windows, store=two, read_account=reader)
        reader.refresh(taken)
        cached = reader.readings["codex"]
        assert cached.used == 60 and cached.read_at == taken
        if restart:
            two.close()
            two = OperatorStore(path, clock=lambda: clock[0])
            meter = BudgetMeter(windows, store=two, read_account=lambda *_: cached)
        clock[0] = taken + timedelta(seconds=1)
        extra = meter.reserve("codex", clock[0], 20)
        assert (extra.used, extra.admitted) == (90, False)
    finally:
        one.close()
        two.close()


@pytest.mark.parametrize("concurrent", [False, True], ids=["sequential-control", "concurrent-open"])
def test_two_openers_of_an_old_provenance_table_both_migrate(tmp_path, monkeypatch, concurrent):
    """Review 3 C3, on a folder G6 made (WAL, as ``open_db`` leaves every one): both openers read the old columns before
    either adds ``reading_key``; both must open, and the old row keeps no snapshot key."""
    import sqlite3
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from g6.operator import store as stores

    path = tmp_path / "operator.db"
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE week_reading_provenance (owner TEXT NOT NULL, provider TEXT NOT NULL,"
               " read_us INTEGER NOT NULL, captured INTEGER NOT NULL, PRIMARY KEY (owner, provider, read_us))")
    db.execute("INSERT INTO week_reading_provenance VALUES ('g6-loop', 'codex', 1, 1)")
    db.commit()
    db.close()
    OperatorStore(path).close()                     # the rest of the schema, as an earlier version left it
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE old AS SELECT owner, provider, read_us, captured FROM week_reading_provenance")
    db.execute("DROP TABLE week_reading_provenance")
    db.execute("ALTER TABLE old RENAME TO week_reading_provenance")
    db.commit()
    db.close()
    both_read, original = Barrier(2), stores.open_db

    class Scheduled:
        def __init__(self, connection):
            self.connection = connection

        def __getattr__(self, name):
            return getattr(self.connection, name)

        def execute(self, sql, *args):
            cursor = self.connection.execute(sql, *args)
            if concurrent and sql == "PRAGMA table_info(week_reading_provenance)":
                rows = cursor.fetchall()
                if not any(row["name"] == "reading_key" for row in rows):
                    both_read.wait(timeout=10)      # both see the old table before either adds the column
                return rows
            return cursor

    monkeypatch.setattr(stores, "open_db", lambda *a, **k: Scheduled(original(*a, **k)))

    def open_one(_):
        try:
            stores.OperatorStore(path).close()
            return ""
        except Exception as exc:  # noqa: BLE001 - the test reports how an opener failed
            return f"{type(exc).__name__}: {exc}"

    if concurrent:
        with ThreadPoolExecutor(max_workers=2) as pool:
            errors = list(pool.map(open_one, range(2)))
    else:
        errors = [open_one(0), open_one(1)]
    assert errors == ["", ""]
    db = sqlite3.connect(path)
    try:
        assert db.execute("SELECT captured, reading_key FROM week_reading_provenance").fetchall() == [(1, "")]
    finally:
        db.close()


@pytest.mark.parametrize("initial", [0, 90], ids=["changing-reader", "full-account-control"])
def test_one_reservation_decides_on_the_reading_it_records(initial):
    """review-wksfu4#5; an effectful reader may not change after the decision."""
    store = OperatorStore(":memory:", clock=lambda: NOW)
    try:
        said = []

        def live(*_):
            said.append(initial if not said else 90)
            return AccountReading(used=said[-1], estimated=False, read_at=NOW, resets_at=RESET)

        meter = BudgetMeter((ProviderWindow("codex", 100, START, reserve_share=0),),
                            store=store, read_account=live)
        spend = meter.reserve("codex", NOW, 50)
        assert said == [initial]
        assert spend.admitted is (initial == 0)
        assert spend.used == initial
    finally:
        store.close()


@pytest.mark.skipif(os.name != "nt", reason="Win32 trailing-dot name rewriting")
@pytest.mark.parametrize("folder", ["dir", "dir."], ids=["exact-name-control", "rewritten-name"])
def test_mutation_check_reads_only_the_listed_file(tmp_path, monkeypatch, folder):
    """review-maskfu2r1#4; no git writes or trailing-dot directories are needed."""
    (tmp_path / "dir").mkdir()
    text = "def add(a, b):\n    return a + b\n"
    (tmp_path / "dir" / "x.py").write_text(text, encoding="utf-8")
    rel = repo_tests.GitName((folder + "/x.py").encode())
    monkeypatch.setattr(repo_tests, "change", lambda repo: SimpleNamespace(files=(rel,)))
    seen = []

    def check(source, run, **kwargs):
        seen.append(source)
        return {"tried": 1, "survived": 0, "stopped": 0}

    monkeypatch.setattr(mutation_check, "check", check)
    result = coding._mutants_killed(tmp_path, ["tests/test_x.py"], timeout_s=60, run=lambda *a, **k: {})
    assert result is (folder == "dir")
    assert seen == ([text] if folder == "dir" else [])


def _reading(percent, at):
    return codex_reading({"ordinaryUsageAllowed": True, "rateLimits": {
        "primary": {"usedPercent": percent, "windowDurationMins": 300, "resetsAt": 4000000000}}}, "p", at)


@pytest.mark.parametrize("clock_step", [False, True], ids=["late-arrival-control", "clock-set-back"])
def test_future_allowance_does_not_outrank_a_current_observation(tmp_path, monkeypatch, clock_step):
    """review-allow2#3; late arrival still loses when neither reading is future."""
    clock = [NOW + timedelta(hours=1) if clock_step else NOW]
    monkeypatch.setattr(allowance_store, "utc_now", lambda: clock[0])
    store = Store(tmp_path)
    store.bind("codex", "p")
    first_at = clock[0]
    store.save(_reading(50, first_at))
    assert store.load("codex", "p").windows[0].used_share == .5
    clock[0] = NOW
    store.save(_reading(99, NOW - timedelta(seconds=5)))
    held = store.load("codex", "p").windows[0]
    assert held.used_share == (.99 if clock_step else .5)
    assert held.observed_at == (NOW - timedelta(seconds=5) if clock_step else first_at)


def test_future_refresh_lease_does_not_block_current_refresh(tmp_path, monkeypatch):
    """review-allow2#3; a current lease still enforces the refresh interval."""
    clock = [NOW + timedelta(hours=1)]
    monkeypatch.setattr(allowance_store, "utc_now", lambda: clock[0])
    store = Store(tmp_path)
    store.bind("codex", "p")
    assert store.claim_refresh("codex", "p", clock[0], 60)
    clock[0] = NOW
    assert store.claim_refresh("codex", "p", NOW, 60)
    assert not store.claim_refresh("codex", "p", NOW + timedelta(seconds=1), 60)
