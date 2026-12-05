"""Candidate: optional frame observations keep starting after the active allowance.

Only local accounting seams are exercised. No model, process, network or sleep.
Run with G6_DISABLE_LLM=1 and also with the variable absent.
"""
from types import SimpleNamespace

from g6.core import component_process
from g6.harness import patch_review, session_frame as sf
from g6.harness.workflow.typed_writer import WriteResult
from g6.mcp import review_reply


def exercise(monkeypatch, *, bound):
    now, starts = [0.0], []
    monkeypatch.setattr(component_process.time, "monotonic", lambda: now[0])

    def append(boundary, kind, data, **kwargs):
        starts.append((kind, now[0]))
        # Model one already-started append finishing after the window. The
        # assertion concerns later distinct appends, not preemption of this IO.
        if len(starts) == 1:
            now[0] = 2.0
        return WriteResult("written", event_id="a" * 64)

    monkeypatch.setattr(sf, "write", append)
    boundary = SimpleNamespace(task="b" * 64)
    boundary.write = lambda kind, data: sf.write(boundary, kind, data)
    frame = SimpleNamespace(boundary=boundary, _events=lambda: [])
    frame.open_review = lambda trigger, checkpoint: sf.Review(boundary, trigger, checkpoint)
    expected = {"ok": True, "assessment": {"outcome": "insufficient_evidence"}}
    monkeypatch.setattr(patch_review, "review_patch", lambda *a, **kw: expected)
    with component_process.window(1.0), sf.use(frame if bound else None):
        actual = review_reply.review("synthetic")
    assert actual == expected  # observations must stay passive
    return starts


def test_frame_stops_starting_observations_after_enclosing_allowance(monkeypatch):
    starts = exercise(monkeypatch, bound=True)
    assert starts and all(start < 1.0 for _, start in starts), starts


def test_control_absent_frame_starts_no_optional_observations(monkeypatch):
    assert exercise(monkeypatch, bound=False) == []
