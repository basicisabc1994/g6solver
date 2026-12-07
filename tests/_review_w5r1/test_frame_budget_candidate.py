"""W5-5 candidate: a readings-only frame must not impose a second request cap.

note_model_call is instrumentation only; these tests send nothing to a model.
Run this file both with and without G6_DISABLE_LLM.
"""
from types import SimpleNamespace

from g6.core import model_calls
from g6.harness import patch_review, session_frame as sf
from g6.harness.workflow.typed_writer import WriteResult
from g6.mcp import review_reply


def instrument(monkeypatch):
    def work(*args, **kwargs):
        for _ in range(11):
            model_calls.note_model_call()
        return {"ok": True, "assessment": {"outcome": "insufficient_evidence"}}
    monkeypatch.setattr(patch_review, "review_patch", work)
    boundary = SimpleNamespace(task="a" * 64, write=lambda *a, **k: WriteResult("missing"))
    frame = SimpleNamespace(_events=lambda: [], boundary=boundary)
    frame.open_review = lambda trigger, checkpoint: sf.Review(boundary, trigger, checkpoint)
    return frame


def test_bound_mcp_review_matches_absent_frame_at_eleventh_note(monkeypatch):
    frame = instrument(monkeypatch)
    with sf.use(None):
        expected = review_reply.review("synthetic")
    with sf.use(frame):
        actual = review_reply.review("synthetic")
    assert actual == expected


def test_control_absent_frame_allows_all_eleven_notes(monkeypatch):
    instrument(monkeypatch)
    with sf.use(None), model_calls.counting() as count:
        result = review_reply.review("synthetic")
        assert count() == 11
    assert result["ok"] is True
