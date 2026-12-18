"""(c): the three corrupt causes reach LIBRARY_CORRUPT through every registered state handler.

The lane covers leaderboard, describe_domain, find_counterexamples,
advise_pruning, tighten_abstraction and load_state. These are the others.
"""
import json

import pytest

from support_r2 import CORRUPT, NOT_TIGHTENED, call, envelope, persistence, setup  # noqa: F401

SPEC = json.dumps({"kind": "quotient", "radius": .2, "lipschitz": 3})
HANDLERS = [
    ("evaluate_abstraction", {"spec_json": SPEC, "domain": "toy", "budget": 20}),
    ("propose_abstraction", {"spec_json": SPEC, "domain": "toy"}),
    ("refine_abstraction", {"max_iterations": 1, "budget": 20}),
    ("revalidate", {"budget": 20}),
    ("lift_abstraction", {}),
    ("record_evaluation", {"domain": "toy", "config_json": '{"x":0.4}', "objective": -0.1}),
    ("load_dataset", {"path": "rows.json", "objective": "score", "name": "toy2"}),
    ("self_debug", {"max_rounds": 1, "budget": 20}),
    ("diagnose", {}),
    ("save_state", {"path": "backup.json"}),
]
CAUSES = {
    "missing": "Saved library missing",
    "same-generation": "Saved library content changed without a new generation",
    "invalid-generation": "invalid saved library generation",
}


def damage(path, cause):
    data = json.loads(path.read_bytes())
    if cause == "missing":
        del data["library"]
    elif cause == "same-generation":
        data["library"]["entries"][0]["notes"] = "changed at the confirmed generation"
    else:
        data["generation"] = -1
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("cause", list(CAUSES))
@pytest.mark.parametrize("operation,args", HANDLERS)
def test_corrupt_cause_code_on_every_handler(monkeypatch, setup, tmp_path, operation, args, cause):
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    rows = [{"x": k / 19, "score": -(k / 19 - .5) ** 2} for k in range(20)]
    (tmp_path / "rows.json").write_text(json.dumps(rows), encoding="utf-8")
    damage(path, cause)
    damaged = path.read_bytes()
    arguments = dict(args)
    if operation in {"refine_abstraction", "revalidate", "lift_abstraction"}:
        arguments["entry_id"] = original["entry_id"]
    for _ in range(2):
        reply = call(monkeypatch, server, operation, arguments)
        envelope(reply, operation, codes=(CORRUPT,))
        assert CAUSES[cause] in reply.get("error", ""), reply
        assert path.read_bytes() == damaged
        assert not (tmp_path / "backup.json").exists()


@pytest.mark.parametrize("operation,args", [
    ("revalidate", {"entry_id": "nope-999", "budget": 20}),
    ("evaluate_abstraction", {"spec_json": '{"kind":"nope"}', "domain": "toy"}),
    ("record_evaluation", {"domain": "absent", "config_json": '{"x":0.4}', "objective": -0.1}),
    ("save_state", {"path": "corrupt_target.json"}),
])
def test_ordinary_failures_keep_not_tightened(monkeypatch, setup, tmp_path, operation, args):
    server, _, _ = setup
    persistence(monkeypatch, server, tmp_path)
    (tmp_path / "corrupt_target.json").write_text("{", encoding="utf-8")
    reply = call(monkeypatch, server, operation, args)
    envelope(reply, operation, codes=(NOT_TIGHTENED,))
