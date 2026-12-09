"""Freshness and recovery after an already-generated primary; no identities forged."""
import itertools
import json
import threading

import pytest

from g6.harness import question_transport as qt
from tests._review_w2bfu3r2.test_stop_paths import H, REFUSED, cleanup, evidence, send  # noqa: F401
from tests._review_w2bfu3r2.test_schema import real_sink  # noqa: F401
from tests.harness.test_stop_ask import Respondent

OLD = (b'{ "used": 0, "pending": {"answer_event": "' + b"9" * 64
       + b'", "pre": "' + b"8" * 64 + b'"}, "extra": [7] }\n')
SUFFIXES = (".state", ".restore", ".restore.state", ".intent")
SUBSETS = [parts for length in range(1, 5) for parts in itertools.combinations(SUFFIXES, length)]


class Crash(BaseException):
    pass


@pytest.mark.parametrize("parts", SUBSETS, ids=["+".join(parts) for parts in SUBSETS])
def test_any_subset_of_older_authentic_sidecars_is_inert(tmp_path, real_sink, monkeypatch, parts):
    boundary, rows = real_sink
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(*[qt.Reply("not_stated") for _ in range(4)])
    qt.mount(respondent)
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
        fault.setattr(qt, "_recover_start", lambda path: None)
        assert send(boundary, tmp_path).status == "unavailable"
    captured = evidence(tmp_path)
    assert qt.used(tmp_path) == 0
    assert send(boundary, tmp_path).status == "sent"
    current = slot.read_bytes()
    for suffix in parts:
        name = qt.SLOTS + suffix
        (tmp_path / name).write_bytes(captured[name])
    before, count, calls = evidence(tmp_path), len(rows()), len(respondent.calls)
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    result = send(boundary, tmp_path)
    assert result.result == REFUSED
    assert qt.checkpoint(boundary, tmp_path, H) == REFUSED
    assert evidence(tmp_path) == before and slot.read_bytes() == current
    assert len(rows()) == count and len(respondent.calls) == calls


@pytest.mark.parametrize("cut", ["intent", "reserved", "publishing", "published", "starting", "started"])
def test_new_intent_cuts_after_generations_and_rollbacks_recover(tmp_path, real_sink, monkeypatch, cut):
    boundary, rows = real_sink
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(*[qt.Reply("not_stated") for _ in range(4)])
    qt.mount(respondent)
    assert send(boundary, tmp_path).status == "sent"
    # Advance sidecar generations through two ordinary cancellations. The primary
    # must retain its exact generation and byte image across these rollbacks.
    prior = slot.read_bytes()
    for _ in range(2):
        with monkeypatch.context() as fault:
            fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
            assert send(boundary, tmp_path).status == "unavailable"
        assert slot.read_bytes() == prior
    publish, recover, starting = qt._write_start, qt._recover_start, threading.Thread.start
    fired = False
    workers = []

    def write(path, intent, step):
        nonlocal fired
        publish(path, intent, step)
        if step == cut:
            fired = True
            raise Crash(step)

    def start(worker):
        workers.append(worker)
        return starting(worker)

    with monkeypatch.context() as fault:
        fault.setattr(qt, "_write_start", write)
        fault.setattr(qt, "_recover_start", lambda path: None if fired else recover(path))
        fault.setattr(threading.Thread, "start", start)
        with pytest.raises(Crash):
            send(boundary, tmp_path)
    for worker in workers:
        worker.join(3)
        assert not worker.is_alive()
    qt._START_BOUNDARIES.pop(slot, None)
    expected = 2 if cut == "started" else 1
    assert [qt.used(tmp_path) for _ in range(3)] == [expected] * 3
    if cut != "started":
        assert slot.read_bytes() == prior
    assert qt.checkpoint(boundary, tmp_path, H) != REFUSED
    assert send(boundary, tmp_path).status == "sent"
