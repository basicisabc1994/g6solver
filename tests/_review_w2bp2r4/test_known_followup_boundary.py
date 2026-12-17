"""Requested stale-identity probe: same acknowledged-writer trust issue already assigned to follow-up.

Retained as coverage, expressly NOT an additional review-4 finding.
"""
from g6.harness.workflow import typed_writer
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401


def test_policy_ack_from_another_session_is_not_this_sessions_record(rig, monkeypatch):
    first = rig.invoke(bound=True)
    assert route(first)["router"] == "trained"
    old, = [e for e in rig.stored if e.kind == "routing_policy"]
    second_frame = rig.make_frame("review-b")
    assert old.data["session_id"] != second_frame.session_id
    original = rig.append
    def append(*args, **kwargs):
        if args[3] == "routing_policy" and kwargs["session_id"] == second_frame.session_id:
            # The id and sequence name an actual schema-valid stored event, in another session.
            return typed_writer.WriteResult("duplicate", event_id=old.event_id, seq=old.data["seq"])
        return original(*args, **kwargs)
    monkeypatch.setattr(typed_writer, "append_typed", append)
    second = rig.invoke(frame=second_frame, bound=True)
    assert route(second) == dict(router="cold_rule", mode="fast", reason="not_recorded")
