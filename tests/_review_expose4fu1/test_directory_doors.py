"""(d): a directory at the configured state path, through every registered MCP handler.

Ruling 5: refused with G6_E_ABSTRACTION_PATH_REFUSED and "The state path is a
directory". A handler that never touches state may answer normally, but never
with another refusal code, an escape, or a write.
"""
import json

import pytest

from support_x4 import allow_files, call, setup  # noqa: F401

PATH_REFUSED = "G6_E_ABSTRACTION_PATH_REFUSED"
SPEC = json.dumps({"kind": "quotient", "radius": .1, "lipschitz": 2})


def arguments(name, entry_id):
    return {
        "load_dataset": {"path": "data.json", "objective": "score"},
        "describe_domain": {"name": "toy"},
        "list_combinators": {},
        "propose_abstraction": {"spec_json": SPEC, "domain": "toy"},
        "evaluate_abstraction": {"spec_json": SPEC, "domain": "toy", "budget": 10},
        "find_counterexamples": {"entry_id": entry_id, "budget": 5},
        "refine_abstraction": {"entry_id": entry_id, "max_iterations": 1},
        "leaderboard": {},
        "advise_pruning": {"entry_id": entry_id, "candidates_json": '[{"x":0.5}]'},
        "record_evaluation": {"domain": "toy", "config_json": '{"x":0.31}', "objective": -0.0001},
        "revalidate": {"entry_id": entry_id, "budget": 5},
        "lift_abstraction": {"entry_id": entry_id},
        "tighten_abstraction": {"entry_id": entry_id, "budget": 5},
        "self_debug": {"max_rounds": 1, "budget": 5},
        "diagnose": {},
        "save_state": {"path": "other.json"},
        "load_state": {"path": "state.json"},
    }[name]


TOOLS = ["load_dataset", "describe_domain", "list_combinators", "propose_abstraction",
         "evaluate_abstraction", "find_counterexamples", "refine_abstraction", "leaderboard",
         "advise_pruning", "record_evaluation", "revalidate", "lift_abstraction",
         "tighten_abstraction", "self_debug", "diagnose", "save_state", "load_state"]


@pytest.mark.parametrize("when", ["startup", "mid-session"])
@pytest.mark.parametrize("tool", TOOLS)
def test_directory_state_path_every_handler(monkeypatch, setup, tmp_path, tool, when):
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    (tmp_path / "data.json").write_text(json.dumps(
        [{"x": k / 10, "score": -(k / 10 - .3) ** 2} for k in range(10)]), encoding="utf-8")
    target = tmp_path / "state.json"
    if when == "startup":
        target.mkdir()
        monkeypatch.setenv(server.STATE_ENV, str(target))
        monkeypatch.setattr(server.mcp, "run", lambda: None)
        server.main()
    else:
        monkeypatch.setenv(server.STATE_ENV, str(target))
        reply = call(monkeypatch, server, "record_evaluation", {
            "domain": "toy", "config_json": '{"x":0.71}', "objective": -0.2})
        assert reply.get("n_records") == 41, reply
        target.unlink()
        for leftover in tmp_path.glob("state.json.lock"):
            leftover.unlink()
        target.mkdir()
    before = sorted(p.name for p in tmp_path.iterdir())
    reply = call(monkeypatch, server, tool, arguments(tool, original["entry_id"]))
    assert "escaped" not in reply, reply
    if tool != "list_combinators":  # a static catalogue, never an envelope
        assert reply.get("request_id") and reply.get("run_id"), reply
    if reply.get("completion_state") == "blocked-escalated":
        assert reply["warning_card"]["code"] == PATH_REFUSED, {
            "code": reply["warning_card"]["code"], "error": reply.get("error")}
        assert "state path is a directory" in str(reply.get("error", "")).lower(), reply.get("error")
    else:
        assert tool in {"list_combinators", "propose_abstraction"}, {
            "tool": tool, "state": reply.get("completion_state"), "error": reply.get("error")}
    assert sorted(p.name for p in tmp_path.iterdir()) == before
    assert list(target.iterdir()) == []
