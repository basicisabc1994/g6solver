"""Independent race and deadline checks, with real workers, files and Stop locking."""
import json
import threading
import time
from types import SimpleNamespace

import pytest
from g6.harness import completion_loop as loop, control, question_transport as qt
from tests._review_w2br3.test_review import pending, selected, sink
from tests.harness.test_stop_ask import Respondent


@pytest.mark.parametrize("change", ["withdraw", "remount"])
def test_mount_change_during_checkpoint_is_seen_before_reservation(tmp_path, sink, monkeypatch, change):
    original = Respondent(qt.Reply("answered", b"old"))
    replacement = Respondent(qt.Reply("answered", b"new"))
    qt.mount(original)
    with pending(tmp_path, sink, monkeypatch):
        def checkpoint(*args):
            qt.mount(None if change == "withdraw" else replacement)
            return "c" * 64
        monkeypatch.setattr(loop, "_patch_now", checkpoint)
        with loop._held(tmp_path):
            step = control.stop_or_ask(tmp_path, loop.Step(loop.STOP, "report"))
    assert step.action == loop.CONTINUE and not original.calls
    actions = [r.data["action"] for r in sink[1] if r.kind == "control_decision"]
    assert actions == (["defer"] if change == "withdraw" else ["ask"])
    assert qt.used(tmp_path) == len(replacement.calls) == int(change == "remount")
    sent = [r for r in sink[1] if r.kind == "question_dispatched"]
    assert len(sent) == int(change == "remount")
    if sent:
        assert sent[0].data["pre_checkpoint_sha256"] == "c" * 64


def test_mount_waits_for_locked_decision_and_slot_reservation(tmp_path, sink, monkeypatch):
    """A competing withdrawal cannot finish between selection and slot reservation."""
    boundary, rows = sink
    writing, release, withdrawing, withdrawn, finished = (threading.Event() for _ in range(5))
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    original = boundary.write
    failures = []
    def write(kind, data, **kwargs):
        if kind == "control_decision":
            writing.set()
            assert release.wait(2)
        return original(kind, data, **kwargs)
    monkeypatch.setattr(boundary, "write", write)
    def stop():
        try:
            with pending(tmp_path, sink, monkeypatch), loop._held(tmp_path):
                control.stop_or_ask(tmp_path, loop.Step(loop.STOP, "report"))
        except BaseException as exc:
            failures.append(exc)
        finally:
            finished.set()
    def withdraw():
        withdrawing.set()
        qt.mount(None)
        withdrawn.set()
    thread = threading.Thread(target=stop)
    thread.start()
    custodian = threading.Thread(target=withdraw)
    try:
        assert writing.wait(2)
        custodian.start()
        assert withdrawing.wait(1)
        assert not withdrawn.wait(0.05), "mount changed while final decision was being recorded"
        release.set()
        assert withdrawn.wait(2) and finished.wait(2)
        assert not failures, failures
        assert len(respondent.calls) == qt.used(tmp_path) == 1
    finally:
        release.set()
        thread.join(3)
        if custodian.ident is not None:
            custodian.join(3)


@pytest.mark.parametrize("offset,expected", [(49_000_000, "answered"), (51_000_000, "error")])
def test_reply_deadline_has_one_publication_decision(tmp_path, sink, monkeypatch, offset, expected):
    # Ordinary inherited ACLs avoid Windows sandbox denial on production's mkdir(mode=0o700).
    (tmp_path / qt.ANSWERS).mkdir()
    ticks = []
    def clock():
        ticks.append(1_000_000_000 if not ticks else 1_000_000_000 + offset)
        return ticks[-1]
    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    monkeypatch.setattr(qt, "time", SimpleNamespace(perf_counter_ns=clock, monotonic=time.monotonic))
    qt.mount(Respondent(qt.Reply("answered", b"A")))
    reply = selected(tmp_path, sink)
    assert reply.result == expected
    assert len(ticks) == 2
    received = [r for r in sink[1] if r.kind == "question_received"]
    assert len(received) == 1 and received[0].data["seconds"] == offset / 1e9
    assert bool(list((tmp_path / qt.ANSWERS).glob("*.bin"))) == (expected == "answered")


def test_timeout_seconds_use_full_high_resolution_deadline_and_late_reply_is_inert(tmp_path, sink, monkeypatch):
    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    entered, release, returned = (threading.Event() for _ in range(3))
    class Hang:
        def ask(self, *args):
            entered.set()
            release.wait(2)
            returned.set()
            return qt.Reply("answered", b"late")
    qt.mount(Hang())
    began = time.perf_counter_ns()
    try:
        reply = selected(tmp_path, sink)
        elapsed = (time.perf_counter_ns() - began) / 1e9
        assert entered.is_set() and reply.result == "error"
        assert elapsed >= qt.MAX_SECONDS
        received = [r for r in sink[1] if r.kind == "question_received"]
        assert len(received) == 1 and received[0].data["seconds"] >= qt.MAX_SECONDS
        before = (tmp_path / qt.SLOTS).read_bytes(), list(sink[1])
    finally:
        release.set()
        assert returned.wait(2)
    time.sleep(0.03)
    assert not (tmp_path / qt.ANSWERS).exists()
    assert before == ((tmp_path / qt.SLOTS).read_bytes(), sink[1])


def test_worker_exception_is_one_error_result_with_one_used_slot(tmp_path, sink):
    class Broken:
        def ask(self, *args):
            raise RuntimeError("scripted transport error")
    qt.mount(Broken())
    reply = selected(tmp_path, sink)
    assert reply.result == "error" and qt.used(tmp_path) == 1
    assert [r.data["result"] for r in sink[1] if r.kind == "question_received"] == ["error"]
    assert not (tmp_path / qt.ANSWERS).exists()


@pytest.mark.parametrize("late", [False, True], ids=["timely-delayed-waiter", "late-racing-waiter"])
def test_reply_racing_waiter_uses_arrival_once(tmp_path, sink, monkeypatch, late):
    original_thread = threading.Thread
    release = threading.Event()
    ticks = []
    def clock():
        ticks.append(1_000_000_000 if not ticks else 1_051_000_000 if late else 1_049_000_000)
        return ticks[-1]
    class ScheduledWaiter(original_thread):
        def join(self, timeout=None):
            super().join(timeout)
            if late and self.is_alive():
                release.set()
                super().join(1)
            elif not late:
                time.sleep(0.08)
    class Respondent:
        def ask(self, *args):
            if late:
                assert release.wait(2)
            return qt.Reply("answered", b"A")
    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    monkeypatch.setattr(qt, "time", SimpleNamespace(perf_counter_ns=clock, monotonic=time.monotonic))
    monkeypatch.setattr(qt.threading, "Thread", ScheduledWaiter)
    (tmp_path / qt.ANSWERS).mkdir()
    qt.mount(Respondent())
    try:
        reply = selected(tmp_path, sink)
        assert reply.result == ("error" if late else "answered")
        assert len(ticks) == 2
        assert bool(list((tmp_path / qt.ANSWERS).glob("*.bin"))) == (not late)
        assert len([r for r in sink[1] if r.kind == "question_received"]) == 1
    finally:
        release.set()
