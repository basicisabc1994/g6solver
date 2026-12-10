"""FU2 review 2: fault recovery and the actual MCP envelopes, without models."""
import json
import inspect
import linecache
import os
import subprocess
import sys

import pytest

from fu2r2_support import setup, call, blocked, persistence


@pytest.mark.parametrize("operation", ["leaderboard", "describe_domain", "find_counterexamples", "advise_pruning"])
def test_startup_healed_evidence_carries_warning_in_each_reply(monkeypatch, setup, tmp_path, caplog, operation):
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    child = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})["new_entry"]
    grandchild = call(monkeypatch, server, "revalidate", {"entry_id": child["entry_id"], "budget": 20})["new_entry"]
    saved = path.read_bytes()
    monkeypatch.setattr(server, "_library", Library())
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    replies = []
    arguments = {
        "leaderboard": {"include_superseded": True}, "describe_domain": {"name": "toy"},
        "find_counterexamples": {"entry_id": grandchild["entry_id"], "budget": 20},
        "advise_pruning": {"entry_id": grandchild["entry_id"], "candidates_json": '[{"x": 0.3}]'},
    }[operation]

    def transport():
        for _ in range(2):
            replies.append(call(monkeypatch, server, operation, arguments))

    monkeypatch.setattr(server.mcp, "run", transport)
    server.main()
    assert len(replies) == 2
    assert server._library.get(original["entry_id"]).superseded_by == child["entry_id"]
    assert server._library.get(child["entry_id"]).superseded_by == grandchild["entry_id"]
    assert set(server._library.entries) == server._library.loaded_unverified
    assert path.read_bytes() == saved
    # LEAD NOTE 2026-12-09 (expose-fu2 repair 3 completion, ruling R4 "warn, don't block"): readable healed and
    # loaded_unverified evidence is served at qualified-draft, never verified, with the healed-evidence warning; ids,
    # generation and tool data are kept; loaded_unverified is never promotable. Was: completion_state blocked-escalated.
    generation = json.loads(saved)["generation"]
    for reply in replies:
        assert reply.get("warning_card", {}).get("code") == "G6_E_ABSTRACTION_NOT_TIGHTENED", reply
        assert reply.get("completion_state") == "qualified-draft", reply
        assert "error" not in reply, reply
        assert reply.get("request_id") and reply.get("run_id"), reply
        assert reply.get("generation_used") is not None, reply
        assert reply["generation_used"] == generation, reply
        if operation == "leaderboard":
            assert grandchild["entry_id"] in {row["entry_id"] for row in reply["leaderboard"]}, reply
            assert reply["promotable_kinds"] == [], reply
        elif operation == "describe_domain":
            assert reply["name"] == "toy", reply
        elif operation == "find_counterexamples":
            assert reply["entry_id"] == grandchild["entry_id"], reply
            assert isinstance(reply["soundness"], list) and isinstance(reply["precision"], list), reply
        else:
            assert reply["entry_id"] == grandchild["entry_id"] and len(reply["candidates"]) == 1, reply
    assert server._library.promotable() == []


@pytest.mark.parametrize("damage", ["partial-json", "missing-library", "bad-generation"])
def test_damaged_startup_reaches_transport_with_complete_refusal(monkeypatch, setup, tmp_path, damage):
    from g6.abstraction import Library
    server, _, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    data = json.loads(path.read_text())
    if damage == "missing-library":
        del data["library"]
    elif damage == "bad-generation":
        data["generation"] = "2"
    path.write_text('{"version": 1,' if damage == "partial-json" else json.dumps(data))
    damaged = path.read_bytes()
    monkeypatch.setattr(server, "_library", Library())
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    reached, escaped = [], []

    def transport():
        reached.append(call(monkeypatch, server, "leaderboard", {}))

    monkeypatch.setattr(server.mcp, "run", transport)
    try:
        server.main()
    except Exception as exc:
        escaped.append(f"{type(exc).__name__}: {exc}")
    assert path.read_bytes() == damaged
    assert not escaped and reached, {"startup_exception": escaped, "transport_reached": bool(reached)}
    if damage == "missing-library":
        # LEAD NOTE 2026-12-10 (expose-fu3): at startup a missing library is an empty, normal library; the leaderboard is ok and empty
        from g6.invariants import check_envelope
        reply = reached[0]
        assert "escaped" not in reply, reply
        assert check_envelope(reply) == [], reply
        assert all(field in reply for field in ("completion_state", "warning_card", "evidence", "request_id", "run_id"))
        assert reply["request_id"] and reply["run_id"]
        assert reply["completion_state"] not in {"blocked-escalated", "verified"}, reply
        assert "error" not in reply, reply
        assert reply["warning_card"]["code"] != "G6_E_LIBRARY_CORRUPT", reply
        assert reply["leaderboard"] == [] and reply["promotable_kinds"] == [], reply
        assert reply["verification_report"]["operation"] == "leaderboard"
        assert not server._library.entries and server._library._disk_error is None
    else:
        blocked(reached[0], "leaderboard")


@pytest.mark.parametrize("fault", [RuntimeError, KeyboardInterrupt, SystemExit])
def test_second_fault_in_facade_recovery_still_finishes_publication(monkeypatch, setup, tmp_path, fault):
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    live = server._library
    ordinary = Library.__setattr__
    fired = []

    def fail_two_swaps(self, name, value):
        if (self is live and name == "_publication" and len(fired) < 2
                and json.loads(path.read_text())["generation"] == 2):
            fired.append(len(fired) + 1)
            raise fault("finite fault in live swap/recovery")
        return ordinary(self, name, value)

    monkeypatch.setattr(Library, "__setattr__", fail_two_swaps)
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    expected = [1, 2] if "library._publication = candidate._publication" in inspect.getsource(server._commit_locked) else [1]
    if len(expected) == 2:
        assert fired == expected, {"fired": fired, "reply": reply}
    else:
        assert 1 <= len(fired) <= 2, {"fired": fired, "reply": reply}
    if fault is not SystemExit:
        blocked(reply, "tighten_abstraction")
    durable = json.loads(path.read_text())
    assert len(durable["library"]["entries"]) == 2
    assert live.to_state(server._domains)["library"] == durable["library"], {
        "fired": fired, "reply": reply, "live_entries": list(live.entries),
        "durable_entries": [e["entry_id"] for e in durable["library"]["entries"]]}


@pytest.mark.parametrize("fault", [RuntimeError, KeyboardInterrupt, SystemExit])
def test_second_fault_in_durable_receipt_still_finishes_publication(monkeypatch, setup, tmp_path, fault):
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    ordinary = Library.save
    fired = []

    class Receipt(dict):
        def __setitem__(self, key, value):
            if len(fired) < 2 and json.loads(path.read_text())["generation"] == 2:
                fired.append("setitem")
                raise fault("finite receipt assignment fault")
            return super().__setitem__(key, value)

        def update(self, *args, **kwargs):
            if len(fired) < 2 and json.loads(path.read_text())["generation"] == 2:
                fired.append("update")
                raise fault("finite receipt recovery fault")
            return super().update(*args, **kwargs)

    def instrument_receipt(self, *args, **kwargs):
        self._saved_generations = Receipt(self._saved_generations)
        return ordinary(self, *args, **kwargs)

    monkeypatch.setattr(Library, "save", instrument_receipt)
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    expected = 2 if "self._saved_generations.update" in inspect.getsource(ordinary) else 1
    assert len(fired) == expected, {"fired": fired, "reply": reply}
    if fault is not SystemExit:
        blocked(reply, "tighten_abstraction")
    durable = json.loads(path.read_text())
    assert len(durable["library"]["entries"]) == 2
    assert server._library.to_state(server._domains)["library"] == durable["library"], {
        "fired": fired, "reply": reply, "live_entries": list(server._library.entries),
        "durable_entries": [e["entry_id"] for e in durable["library"]["entries"]]}


@pytest.mark.parametrize("operation", ["leaderboard", "describe_domain", "revalidate", "record_evaluation", "save_state", "tighten_abstraction"])
def test_corrupt_running_state_failure_has_complete_mcp_envelope(monkeypatch, setup, tmp_path, operation):
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    path.write_text('{"version": 1,')
    damaged = path.read_bytes()
    arguments = {
        "leaderboard": {}, "describe_domain": {"name": "toy"},
        "revalidate": {"entry_id": original["entry_id"], "budget": 20},
        "record_evaluation": {"domain": "toy", "config_json": '{"x": 0.3}', "objective": 0.},
        "save_state": {"path": str(tmp_path / "backup.json")},
        "tighten_abstraction": {"entry_id": original["entry_id"], "budget": 20},
    }[operation]
    reply = call(monkeypatch, server, operation, arguments)
    assert path.read_bytes() == damaged
    assert reply.get("completion_state") == "blocked-escalated", reply
    blocked(reply, operation)


def test_missing_temp_before_rename_cannot_publish_unsaved_candidate(monkeypatch, setup, tmp_path):
    """A real failed rename is not a successful durable CAS receipt."""
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    saved = path.read_bytes()
    fired = []

    def trace(frame, event, arg):
        if (frame.f_code is Library.save.__code__ and event == "line" and not fired
                and linecache.getline(frame.f_code.co_filename, frame.f_lineno).strip() == "os.replace(tmp, path)"):
            temporary = frame.f_locals["tmp"]
            # Model a temp-file cleanup race with actual filesystem operations
            # in a separate process. Do not alter the real rename or its result.
            run = subprocess.run([sys.executable, "-c", "import os,sys; os.unlink(sys.argv[1])", temporary],
                                 capture_output=True, text=True, timeout=15)
            assert run.returncode == 0, run.stdout + run.stderr
            fired.append(temporary)
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    finally:
        sys.settrace(previous)
    assert len(fired) == 1
    blocked(reply, "tighten_abstraction")
    assert "FileNotFoundError" in reply.get("error", ""), reply
    assert path.read_bytes() == saved
    durable = json.loads(saved)
    assert durable["generation"] == 1
    assert server._library.to_state(server._domains)["library"] == durable["library"], {
        "reply": reply, "durable_generation": durable["generation"],
        "live_entries": list(server._library.entries),
        "live_token": server._library._saved_generations.get(os.path.normcase(os.path.realpath(path)))}


@pytest.mark.parametrize("surface", ["startup", "load_state"])
def test_startup_loaded_entries_cannot_promote_combinator_kind(monkeypatch, setup, tmp_path, surface):
    from g6.abstraction import Library
    server, original, domain = setup
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    dataset = tmp_path / "second-domain.json"
    dataset.write_text(json.dumps([{**r.config, "score": r.objective} for r in domain.records]))
    loaded = call(monkeypatch, server, "load_dataset", {
        "path": str(dataset), "objective": "score", "name": "toy2"})
    assert loaded.get("loaded") == "toy2", loaded
    second = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps(original["spec"]), "domain": "toy2", "budget": 20})
    assert original["status"] == second["status"] == "checked", (original, second)
    path = persistence(monkeypatch, server, tmp_path)
    saved = path.read_bytes()
    monkeypatch.setattr(server, "_library", Library())
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    replies = []
    if surface == "startup":
        monkeypatch.setattr(server.mcp, "run", lambda: replies.append(call(monkeypatch, server, "leaderboard", {})))
        server.main()
    else:
        # The first call may heal and refuse the stale operation. A second call
        # must use the healed snapshot, as the lead's self-heal ruling requires.
        for _ in range(2):
            restored = call(monkeypatch, server, "load_state", {"path": str(path)})
            if restored.get("loaded") == str(path):
                break
        assert restored.get("loaded") == str(path), restored
        replies.append(call(monkeypatch, server, "leaderboard", {}))
    assert set(server._library.entries) == server._library.loaded_unverified
    assert path.read_bytes() == saved
    assert replies[0].get("promotable_kinds") == [], replies[0]
