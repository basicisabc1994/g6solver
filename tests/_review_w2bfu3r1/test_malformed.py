"""Malformed non-owner intent metadata must fail before refund or event replay."""
import json
import threading

import pytest

from g6.harness import question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests._review_w2bfu3r1.test_replay import OLD, REFUSED, cleanup, evidence, send, sink  # noqa: F401


@pytest.mark.parametrize("damage", ["partial_boundary", "version_bool", "version_float"])
def test_malformed_intent_is_refused_without_refund(tmp_path, sink, monkeypatch, damage):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
        fault.setattr(qt, "_recover_start", lambda path: None)
        assert send(sink[0], tmp_path).status == "unavailable"
    path = tmp_path / (qt.SLOTS + ".intent")
    intent = json.loads(path.read_bytes())
    if damage == "partial_boundary":
        intent["boundary"] = {}
    else:
        intent["version"] = True if damage == "version_bool" else 1.0
    path.write_text(json.dumps(intent), encoding="utf-8")
    qt._START_BOUNDARIES.pop(slot, None)  # Reopen from disk, as in a fresh process.
    before, rows = evidence(tmp_path), len(sink[1])
    try:
        reply = send(sink[0], tmp_path)
        actual = reply.result
    except Exception as exc:
        actual = f"{type(exc).__name__}: {exc}"
    after = evidence(tmp_path)
    assert actual == REFUSED and after == before and len(sink[1]) == rows, (
        f"malformed {damage} applied: result={actual!r}; "
        f"primary_changed={after.get(qt.SLOTS) != before[qt.SLOTS]}; "
        f"removed={sorted(before.keys() - after.keys())}; new_events={len(sink[1]) - rows}; "
        f"transport_calls={len(respondent.calls)}")
    assert not respondent.calls
