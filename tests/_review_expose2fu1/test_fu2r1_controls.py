"""MCP controls: meaningful cache changes, corrupt successors and finite faults."""
import json

import pytest

from fu3_support import setup, call, persistence, blocked


def not_served_as_current(reply, operation):
    # LEAD NOTE 2026-12-09 (expose-fu2 repair 3, item B): a read of an entry whose
    # disk authority is unreadable or corrupt is never served as current.
    assert "escaped" not in reply, reply
    assert reply["completion_state"] == "blocked-escalated", reply
    assert str(reply["warning_card"]["code"]).startswith("G6_E_"), reply
    assert reply["warning_card"].get("message"), reply
    assert reply["request_id"] and reply["run_id"]
    assert reply["verification_report"]["operation"] == operation


@pytest.mark.parametrize("change", ["trace", "selection-pressure"])
def test_cache_invalidates_after_mcp_input_change(monkeypatch, setup, change):
    server, original, _ = setup
    if change == "trace":
        reply = call(monkeypatch, server, "record_evaluation", {
            "domain": "toy", "config_json": '{"x": 0.3}', "objective": 0.})
        assert reply["n_records"] == 41, reply
    else:
        spec = {**original["spec"], "radius": .2}
        reply = call(monkeypatch, server, "evaluate_abstraction", {
            "domain": "toy", "spec_json": json.dumps(spec), "budget": 20})
        assert reply["entry_id"] != original["entry_id"], reply
    reply = call(monkeypatch, server, "evaluate_abstraction", {
        "domain": "toy", "spec_json": json.dumps(original["spec"]), "budget": 20})
    assert reply["entry_id"] != original["entry_id"], reply
    if change == "trace":
        assert reply["trace_len"] == 41, reply
    else:
        assert reply["robust"]["n_candidates_tried"] == 3, reply
    assert reply["completion_state"] != "verified"


@pytest.mark.parametrize("damage", ["bad-json", "bad-generation", "missing-library", "invalid-spec"])
def test_corrupt_durable_successor_tighten_is_complete_refusal(monkeypatch, setup, tmp_path, damage):
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    before = list(server._library.entries)
    data = json.loads(path.read_text())
    data["generation"] = 2
    if damage == "bad-generation":
        data["generation"] = "2"
    elif damage == "missing-library":
        del data["library"]
    elif damage == "invalid-spec":
        data["library"]["entries"][0]["spec"] = {"kind": "not-a-combinator"}
    path.write_text("{broken" if damage == "bad-json" else json.dumps(data))
    damaged = path.read_bytes()
    live_generation = server._library._generation
    for _ in range(2):
        reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
        # LEAD NOTE 2026-12-10 (expose-fu3 R2-4): the scenario names its corrupt cause; the helper no longer reads the reply text.
        blocked(reply, "tighten_abstraction", cause={
            "bad-generation": "invalid saved library generation", "missing-library": "Saved library missing"}.get(damage))
        assert reply["new_entry"] is None
        assert path.read_bytes() == damaged
        # LEAD NOTE 2026-12-09 (expose-fu2 repair 3, item B): entries never silently
        # vanish. On an unreadable or corrupt disk they stay visible (same ids), the
        # live generation is not lowered, and a following read of the entry through
        # the MCP tool path is served blocked-escalated, coded, with a warning_card
        # (never as current). invalid-spec keeps its existing assertions only.
        assert list(server._library.entries) == before
        assert server._library._generation >= live_generation
        if damage != "invalid-spec":
            read = call(monkeypatch, server, "find_counterexamples", {"entry_id": original["entry_id"], "budget": 20})
            not_served_as_current(read, "find_counterexamples")
            assert path.read_bytes() == damaged
            assert list(server._library.entries) == before
            assert server._library._generation >= live_generation


def test_save_wrapper_exception_after_completed_save_still_publishes(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    ordinary = Library.save
    fired = []

    def save_then_raise(self, *args, **kwargs):
        ordinary(self, *args, **kwargs)
        fired.append(True)
        raise RuntimeError("wrapper failed after complete save")

    monkeypatch.setattr(Library, "save", save_then_raise)
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    blocked(reply, "tighten_abstraction")
    assert fired
    assert server._library.to_state(server._domains)["library"] == json.loads(path.read_text())["library"]
