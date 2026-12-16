"""Clock-bound publication, malicious reply conversion and waiter races."""
from types import SimpleNamespace
import threading
import time

import pytest

from g6.harness import completion_loop as loop, question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests._review_w2bfur1.test_persistence import stop  # noqa: F401


@pytest.mark.parametrize("offset,expected", [(49_999_999, "answered"), (50_000_000, "answered"),
                                              (50_000_001, "error")])
def test_deadline_boundary_is_checked_once(stop, monkeypatch, offset, expected):
    readings = []

    def clock():
        readings.append(1_000_000_000 if not readings else 1_000_000_000 + offset)
        return readings[-1]

    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    monkeypatch.setattr(qt, "time", SimpleNamespace(perf_counter_ns=clock))
    (stop.folder / qt.ANSWERS).mkdir()
    qt.mount(Respondent(qt.Reply("answered", b"accepted")))
    assert stop.advance().action == loop.CONTINUE
    received = [r for r in stop.rows if r.kind == "question_received"]
    assert len(received) == 1 and received[0].data["result"] == expected
    assert received[0].data["seconds"] == offset / 1e9
    assert readings == [1_000_000_000, 1_000_000_000 + offset]
    assert bool(list((stop.folder / qt.ANSWERS).glob("*.bin"))) == (expected == "answered")


@pytest.mark.parametrize("kind", ["bytes-block", "bytes-raise", "len-block", "type-block", "oversize-copy"])
def test_caller_reply_code_never_holds_publication_lock(stop, monkeypatch, kind):
    entered, release, finished = (threading.Event() for _ in range(3))
    failures = []
    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    (stop.folder / qt.ANSWERS).mkdir()

    def block():
        entered.set()
        release.wait(3)

    class Answer(bytes):
        def __bytes__(self):
            if kind == "bytes-block":
                block()
            if kind == "bytes-raise":
                raise ValueError("conversion failed")
            if kind == "oversize-copy":
                return b"x" * (qt.MAX_ANSWER_BYTES + 1)
            return memoryview(self).tobytes()

        def __len__(self):
            if kind == "len-block":
                block()
            return super().__len__()

    class TypeTrap:
        @property
        def __class__(self):
            block()
            return qt.Reply

    class Transport:
        def ask(self, *args):
            return TypeTrap() if kind == "type-block" else qt.Reply("answered", Answer(b"answer"))

    qt.mount(Transport())
    steps = []

    def run():
        try:
            steps.append(stop.advance())
        except BaseException as exc:
            failures.append(exc)
        finally:
            finished.set()

    thread = threading.Thread(target=run)
    thread.start()
    try:
        if kind in ("bytes-block", "type-block"):
            assert entered.wait(2), "hostile conversion was not reached"
        assert finished.wait(0.5), "reply validation blocked the Stop beyond its deadline"
        assert not failures and steps[0].action == loop.CONTINUE
        # A plain copy bypasses a hostile __len__; that answer should be accepted.
        expected = "answered" if kind == "len-block" else "error"
        received = [r for r in stop.rows if r.kind == "question_received"]
        assert len(received) == 1 and received[0].data["result"] == expected
        with loop._held(stop.folder):
            pass
        before = list(stop.rows), (stop.folder / qt.SLOTS).read_bytes()
    finally:
        release.set()
        thread.join(4)
    time.sleep(0.03)
    assert before == (stop.rows, (stop.folder / qt.SLOTS).read_bytes())


@pytest.mark.parametrize("late", [False, True])
def test_reply_racing_delayed_waiter_keeps_single_arrival_decision(stop, monkeypatch, late):
    ordinary = threading.Thread
    release = threading.Event()
    readings = []

    def clock():
        readings.append(1_000_000_000 if not readings else 1_051_000_000 if late else 1_049_000_000)
        return readings[-1]

    class Waiter(ordinary):
        def join(self, timeout=None):
            super().join(timeout)
            if late and self.is_alive():
                release.set()
                super().join(1)
            elif not late:
                time.sleep(0.08)

    class Transport:
        def ask(self, *args):
            if late:
                assert release.wait(2)
            return qt.Reply("answered", b"arrival")

    monkeypatch.setattr(qt, "MAX_SECONDS", 0.05)
    monkeypatch.setattr(qt, "time", SimpleNamespace(perf_counter_ns=clock))
    monkeypatch.setattr(qt.threading, "Thread", Waiter)
    (stop.folder / qt.ANSWERS).mkdir()
    qt.mount(Transport())
    try:
        assert stop.advance().action == loop.CONTINUE
        received = [r for r in stop.rows if r.kind == "question_received"]
        assert len(received) == 1 and received[0].data["result"] == ("error" if late else "answered")
        assert len(readings) == 2
    finally:
        release.set()
