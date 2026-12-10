"""A trace value the record_evaluation door accepts must not make the saved library unreadable."""
import json

import pytest

from support3 import call, envelope, persistence, records, restart, setup  # noqa: F401


@pytest.mark.timeout(120)
@pytest.mark.parametrize("objective", [float("inf"), float("-inf")])
def test_accepted_nonfinite_objective_does_not_quarantine_library(monkeypatch, setup, tmp_path, objective):
    server, original, _ = setup
    active = persistence(monkeypatch, server, tmp_path)
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x": 0.31}', "objective": objective})
    after = call(monkeypatch, server, "describe_domain", {"name": "toy"})
    if reply.get("n_records") == 41:
        # Accepted and committed: the durable state must stay readable through MCP.
        assert records(active) == 41
        assert after.get("completion_state") != "blocked-escalated", {
            "after_error": after.get("error"), "record": reply.get("n_records")}
        assert after.get("n_records") == 41, after
    else:
        # Refused: nothing written, the library unchanged and usable.
        envelope(reply, "record_evaluation")
        assert records(active) == 40
        assert after.get("n_records") == 40, {"after_error": after.get("error"), "record": reply.get("error")}


@pytest.mark.timeout(120)
def test_nonfinite_trace_value_survives_restart(monkeypatch, setup, tmp_path):
    """If the door commits a non-finite objective, a restarted server can still read the file."""
    server, original, _ = setup
    active = persistence(monkeypatch, server, tmp_path)
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x": 0.31}', "objective": float("inf")})
    committed = records(active) == 41
    restart(monkeypatch, server)
    after = call(monkeypatch, server, "describe_domain", {"name": "toy"})
    assert after.get("n_records") == (41 if committed else 40), {
        "committed": committed, "record_reply": reply.get("error") or reply.get("n_records"),
        "after_state": after.get("completion_state"), "after_error": after.get("error")}
