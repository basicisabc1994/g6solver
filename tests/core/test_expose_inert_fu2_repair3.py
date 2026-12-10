# SPDX-License-Identifier: Apache-2.0
"""Disk is the authority, including when publication and recovery both fault."""
import builtins
import json
import linecache
import os
import sys

import pytest

from tests.core.test_expose_inert_fu_repair2 import blocked, call, setup as _setup, state


@pytest.fixture
def setup(monkeypatch):
    return _setup.__wrapped__(monkeypatch)


def equal_disk(server, path):
    durable = json.loads(path.read_text(encoding="utf-8"))
    assert server._library.to_state(server._domains)["library"] == durable["library"]
    assert server._library._saved_generations[os.path.normcase(os.path.realpath(path))] == durable["generation"]


READ_CASES = [
    ("leaderboard", {"include_superseded": True}),
    ("describe_domain", {"name": "toy"}),
    ("find_counterexamples", {"budget": 20}),
    ("advise_pruning", {"candidates_json": '[{"x": 0.3}]'}),
]


def read_args(operation, args, entry_id):
    return {**args, **({"entry_id": entry_id}
                      if operation in {"find_counterexamples", "advise_pruning"} else {})}


def served_warning(reply, operation, entry_id):
    """R4: actual read data survives; a reload is a caveat, not a refusal."""
    assert isinstance(reply, dict), repr(reply)
    assert reply["completion_state"] == "qualified-draft", reply
    assert reply["reliability_status"] == "amber", reply
    assert reply["warning_card"]["code"] == "G6_E_ABSTRACTION_NOT_TIGHTENED", reply
    assert reply["warning_card"]["message"]
    assert reply["request_id"] and reply["run_id"]
    assert reply["generation_used"] is not None
    assert reply["verification_report"]["operation"] == operation
    assert reply["human_review_required"] is True
    assert reply["claims_ledger"] == {} and reply["grounding_quality"] == {}
    assert not reply["evidence"].get("oracle_strength")
    assert "error" not in reply
    if operation == "leaderboard":
        assert entry_id in {row["entry_id"] for row in reply["leaderboard"]}
        assert reply["promotable_kinds"] == []
    elif operation == "describe_domain":
        assert reply["name"] == "toy" and reply["n_records"] == 40
    elif operation == "find_counterexamples":
        assert reply["entry_id"] == entry_id
        assert isinstance(reply["soundness"], list) and isinstance(reply["precision"], list)
    elif operation == "advise_pruning":
        assert reply["entry_id"] == entry_id
        assert len(reply["candidates"]) == 1
        assert all(row["prune"] is False for row in reply["candidates"])
        assert any("not re-established" in note for note in reply["notes"])


def reloaded_reads_warn(monkeypatch, server, entry_id):
    assert entry_id in server._library.loaded_unverified
    for operation, args in READ_CASES:
        reply = call(monkeypatch, server, operation, read_args(operation, args, entry_id))
        served_warning(reply, operation, entry_id)
    assert server._library.promotable() == []


def retained_but_blocked(monkeypatch, server, prior):
    # LEAD NOTE 2026-12-09 (expose-fu2 repair 3 step 3, entries retained): when the
    # disk cannot confirm them, the prior entries stay visible but every reply that
    # touches them is blocked-escalated (existing code, warning_card), never current,
    # and none of them is promotable.
    assert prior
    assert prior <= set(server._library.entries), (prior, set(server._library.entries))
    assert server._library.promotable() == []
    for entry_id in sorted(prior):
        reply = call(monkeypatch, server, "find_counterexamples", {"entry_id": entry_id, "budget": 20})
        blocked(reply, "find_counterexamples")
        assert reply["warning_card"]["message"], reply
        assert reply["completion_state"] not in {"verified", "qualified-draft"}, reply
    assert prior <= set(server._library.entries)
    assert server._library.promotable() == []


def checked_pair(monkeypatch, server, original):
    """Positive promotion control, before both domains' evidence is reloaded."""
    from copy import deepcopy
    other = deepcopy(server._library.domains["toy"])
    other.name = "other"
    server._domains["other"] = other
    reply = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps(original["spec"]), "domain": "other", "budget": 20})
    assert original["status"] == reply["status"] == "checked"
    assert server._library.promotable() == ["quotient"]


def test_missing_temp_is_not_a_commit(monkeypatch, setup, tmp_path):
    from g6.abstraction import library
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    before = server._library._publication
    rename = library.os.replace

    def lose_temp(src, dst):
        os.unlink(src)
        return rename(src, dst)

    monkeypatch.setattr(library.os, "replace", lose_temp)
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    blocked(reply, "tighten_abstraction")
    equal_disk(server, path)
    assert server._library._publication is before


@pytest.mark.parametrize("fault", [RuntimeError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize("where", ["receipt", "facade"])
def test_two_publication_faults_reconcile_disk(monkeypatch, setup, tmp_path, fault, where):
    from g6.abstraction import Library
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    live = server._library
    setter, save = Library.__setattr__, Library.save
    fired = []

    def fail():
        if len(fired) < 2 and json.loads(path.read_text())["generation"] == 2:
            fired.append(True)
            raise fault("finite publication/recovery fault")

    class Receipt(dict):
        def __setitem__(self, key, value):
            fail()
            super().__setitem__(key, value)

        def update(self, *args, **kwargs):
            fail()
            super().update(*args, **kwargs)

    def saving(self, *args, **kwargs):
        self._saved_generations = Receipt(self._saved_generations)
        return save(self, *args, **kwargs)

    def setting(self, name, value):
        if self is live and name == "_publication":
            fail()
        return setter(self, name, value)

    monkeypatch.setattr(Library, "save", saving if where == "receipt" else save)
    monkeypatch.setattr(Library, "__setattr__", setting)
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    assert fired
    if fault is not SystemExit:
        blocked(reply, "tighten_abstraction")
    equal_disk(server, path)


@pytest.mark.parametrize("fault", [RuntimeError, KeyboardInterrupt, SystemExit])
def test_faults_entering_both_inner_recoveries_use_disk(monkeypatch, setup, tmp_path, fault):
    """A recovery can fail before its own retry loop has been entered."""
    from g6.abstraction import Library
    server, original, _ = setup
    checked_pair(monkeypatch, server, original)
    path = state(monkeypatch, server, tmp_path)
    live = server._library
    setter = Library.__setattr__
    reconcile = live.reconcile_from_disk
    swaps, recoveries = [], []

    def setting(self, name, value):
        if (self is live and name == "_publication" and len(swaps) < 2
                and json.loads(path.read_text())["generation"] == 2):
            swaps.append(True)
            raise fault("publication interrupted")
        return setter(self, name, value)

    def recovering(source):
        if len(recoveries) < 2:
            recoveries.append(True)
            raise fault("interrupted before inner recovery")
        return reconcile(source)

    monkeypatch.setattr(Library, "__setattr__", setting)
    monkeypatch.setattr(live, "reconcile_from_disk", recovering)
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    assert len(swaps) == len(recoveries) == 2
    if fault is not SystemExit:
        blocked(reply, "tighten_abstraction")
    equal_disk(server, path)
    reloaded_reads_warn(monkeypatch, server, original["entry_id"])
    equal_disk(server, path)


# LEAD NOTE 2026-12-10 (expose-fu3): at startup a missing saved library is an empty, normal library, not a refusal
def empty_normal_startup(reply, operation):
    from g6.invariants import check_envelope
    assert isinstance(reply, dict), repr(reply)
    assert check_envelope(reply) == [], reply
    assert all(field in reply for field in ("completion_state", "warning_card", "evidence", "request_id", "run_id"))
    assert reply["request_id"] and reply["run_id"]
    assert reply["verification_report"]["operation"] == operation
    assert reply["warning_card"]["code"] != "G6_E_LIBRARY_CORRUPT", reply
    assert "Saved library missing" not in json.dumps(reply), reply
    if operation in {"leaderboard", "describe_domain"}:
        assert reply["completion_state"] not in {"blocked-escalated", "verified"}, reply
        assert "error" not in reply, reply
        if operation == "leaderboard":
            assert reply["leaderboard"] == [] and reply["promotable_kinds"] == [], reply
        else:
            assert reply["name"] == "toy" and reply["n_records"] == 40, reply
    else:
        # An empty library has no such entry: the ordinary absent-entry refusal, never LIBRARY_CORRUPT.
        blocked(reply, operation)
        assert "no library entry" in reply["error"], reply


@pytest.mark.parametrize("damage", ["partial-json", "missing-library", "bad-generation", "bad-entry", "bad-domain"])
def test_damaged_startup_serves_complete_refusal(monkeypatch, setup, tmp_path, damage):
    from g6.abstraction import Library
    server, _, _ = setup
    path = state(monkeypatch, server, tmp_path)
    data = json.loads(path.read_text())
    if damage == "missing-library":
        del data["library"]
    elif damage == "bad-generation":
        data["generation"] = "bad"
    elif damage == "bad-entry":
        data["library"]["entries"] = [None]
    elif damage == "bad-domain":
        data["domains"] = {"toy": None}
    path.write_text('{"version":' if damage == "partial-json" else json.dumps(data), encoding="utf-8")
    damaged = path.read_bytes()
    monkeypatch.setattr(server, "_library", Library())
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    replies = []
    def transport():
        for operation, args in READ_CASES:
            reply = call(monkeypatch, server, operation, read_args(operation, args, "quarantined-entry"))
            if damage == "missing-library":  # LEAD NOTE 2026-12-10 (expose-fu3): startup missing library is empty and normal
                empty_normal_startup(reply, operation)
            else:
                blocked(reply, operation, cause="invalid saved library generation" if damage == "bad-generation" else None)
            replies.append(reply)

    monkeypatch.setattr(server.mcp, "run", transport)
    server.main()
    assert replies
    if damage == "missing-library":  # LEAD NOTE 2026-12-10 (expose-fu3): the startup leaderboard is ok and empty
        empty_normal_startup(replies[0], "leaderboard")
        assert server._library._disk_error is None
    else:
        blocked(replies[0], "leaderboard", cause="invalid saved library generation" if damage == "bad-generation" else None)
    assert path.read_bytes() == damaged
    assert not server._library.entries


@pytest.mark.parametrize("source", ["startup-healed", "disk-healed", "load_state"])
@pytest.mark.parametrize("operation,args", READ_CASES)
def test_every_reloaded_reply_serves_with_warning(monkeypatch, setup, tmp_path, operation, args, source):
    from g6.abstraction import Library
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    outdated = server._library.snapshot()
    child = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})["new_entry"]
    saved = path.read_bytes()
    if source == "load_state":
        loaded = call(monkeypatch, server, "load_state", {"path": str(path)})
        assert loaded["loaded"] == str(path)
        assert loaded["completion_state"] == "qualified-draft", loaded
        assert loaded["warning_card"]["code"] == "G6_E_ABSTRACTION_NOT_TIGHTENED"
    else:
        monkeypatch.setattr(server, "_library", Library() if source == "startup-healed" else outdated)
        monkeypatch.setattr(server, "_domains", server._LiveDomains())
        if source == "startup-healed":
            monkeypatch.setattr(server.mcp, "run", lambda: None)
            server.main()
    for _ in range(2):
        reply = call(monkeypatch, server, operation, read_args(operation, args, child["entry_id"]))
        served_warning(reply, operation, child["entry_id"])
        assert child["entry_id"] in server._library.loaded_unverified
        assert server._library.promotable() == []
    assert path.read_bytes() == saved
    equal_disk(server, path)


def test_loaded_entries_never_promote(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    checked_pair(monkeypatch, server, original)
    path = state(monkeypatch, server, tmp_path)
    restored, domains = Library.load(str(path))
    monkeypatch.setattr(server, "_library", restored)
    monkeypatch.setattr(server, "_domains", domains)
    assert set(restored.entries) == restored.loaded_unverified
    reloaded_reads_warn(monkeypatch, server, original["entry_id"])


def test_loaded_warning_preserves_superseded_refusal(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    restored, domains = Library.load(str(path))
    monkeypatch.setattr(server, "_library", restored)
    monkeypatch.setattr(server, "_domains", domains)
    reply = json.loads(server._superseded_reply("revalidate", restored._generation - 1, original["entry_id"]))
    blocked(reply, "revalidate")
    assert reply["superseded"] is True


@pytest.mark.parametrize("operation", ["leaderboard", "describe_domain", "find_counterexamples", "advise_pruning",
                                       "revalidate", "record_evaluation", "save_state"])
def test_corrupt_running_state_has_full_envelope(monkeypatch, setup, tmp_path, operation):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    prior = set(server._library.entries)
    path.write_text('{"version":', encoding="utf-8")
    args = {"leaderboard": {}, "describe_domain": {"name": "toy"},
            "find_counterexamples": {"entry_id": original["entry_id"], "budget": 20},
            "advise_pruning": {"entry_id": original["entry_id"], "candidates_json": '[{"x": 0.3}]'},
            "revalidate": {"entry_id": original["entry_id"], "budget": 20},
            "record_evaluation": {"domain": "toy", "config_json": '{"x": 0.3}', "objective": 0.},
            "save_state": {"path": str(tmp_path / "backup.json")}}[operation]
    blocked(call(monkeypatch, server, operation, args), operation)
    # LEAD NOTE 2026-12-09 (expose-fu2 repair 3 step 3, entries retained): replaces
    # `assert not server._library.entries`. Entries never silently vanish: the prior
    # ids stay present, replies touching them are blocked and not current, and none
    # of them is promotable. The full-envelope assertion above is unchanged.
    retained_but_blocked(monkeypatch, server, prior)


@pytest.mark.parametrize("fault", [RuntimeError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize("step", ["create", "encode", "rename-before", "rename-after", "cleanup"])
def test_save_io_faults_use_disk(monkeypatch, setup, tmp_path, fault, step):
    from g6.abstraction import library
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    opening, encoding, rename, unlink = builtins.open, json.dump, os.replace, os.unlink
    fired = []

    def trip():
        fired.append(True)
        raise fault("finite I/O fault")

    def open_file(file, mode="r", *args, **kwargs):
        if step == "create" and mode == "x" and not fired:
            trip()
        return opening(file, mode, *args, **kwargs)

    def encode(*args, **kwargs):
        if step == "encode" and not fired:
            trip()
        return encoding(*args, **kwargs)

    def replace(src, dst):
        if step == "rename-before" and not fired:
            trip()
        rename(src, dst)
        if step == "rename-after" and not fired:
            trip()

    def remove(file):
        if step == "cleanup" and not fired:
            trip()
        return unlink(file)

    if step == "cleanup":
        def replace(src, dst):
            raise RuntimeError("leave temporary file for cleanup")

    with monkeypatch.context() as patch:
        patch.setattr(builtins, "open", open_file)
        patch.setattr(library.json, "dump", encode)
        patch.setattr(library.os, "replace", replace)
        patch.setattr(library.os, "unlink", remove)
        call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    assert fired
    equal_disk(server, path)


def every_save_and_recovery_line(monkeypatch, setup, tmp_path, fault, second):
    """Inject at every reached executable line, including recovery's own steps.

    Each node lives in its own file to bound the per-file runtime. Each
    sub-operation starts from the same durable snapshot. A trace fault
    disables tracing itself; a separate restore fault exercises nested recovery.
    """
    from g6.abstraction import Library
    server, original, _ = setup
    checked_pair(monkeypatch, server, original)
    path = state(monkeypatch, server, tmp_path)
    saved = path.read_bytes()
    methods = [Library.save, Library.load.__func__, Library._from_state.__func__,
               server._commit_locked, server._commit]
    if hasattr(Library, "reconcile_from_disk"):
        methods.append(Library.reconcile_from_disk)
    codes = {fn.__code__ for fn in methods}
    reached = set()
    ordinary_restore = Library._from_state.__func__

    def collect(frame, event, arg):
        if frame.f_code not in codes:
            return None
        if event == "line" and frame.f_code in codes:
            reached.add((frame.f_code, frame.f_lineno))
        return collect

    def invoke():
        return call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})

    previous = sys.gettrace()
    try:
        # Include both success and a post-rename recovery trace.
        sys.settrace(collect)
        invoke()
        sys.settrace(previous)
        success_lines = set(reached)
        for recovering in (False, True):
            path.write_bytes(saved)
            server._library, domains = Library.load(str(path))
            server._domains = domains
            rename = os.replace

            def interrupted(src, dst):
                rename(src, dst)
                raise RuntimeError("enter recovery")

            with monkeypatch.context() as patch:
                if recovering:
                    patch.setattr(os, "replace", interrupted)
                sys.settrace(collect)
                invoke()
                sys.settrace(previous)
        assert reached
        for code, lineno in sorted(reached, key=lambda item: (item[0].co_name, item[1])):
            path.write_bytes(saved)
            server._library, domains = Library.load(str(path))
            server._domains = domains
            fired, restored = [], []

            def restoring(cls, data, source):
                if fired and second and not restored:
                    restored.append(True)
                    raise fault("second fault inside recovery")
                return ordinary_restore(cls, data, source)

            def trace(frame, event, arg):
                if frame.f_code is not code:
                    return None
                if event == "line" and frame.f_code is code and frame.f_lineno == lineno and not fired:
                    fired.append(linecache.getline(code.co_filename, lineno).strip())
                    raise fault("first fault at save/recovery step")
                return trace

            with monkeypatch.context() as patch:
                patch.setattr(Library, "_from_state", classmethod(restoring))
                if (code, lineno) not in success_lines:
                    patch.setattr(os, "replace", interrupted)
                sys.settrace(trace)
                invoke()
                sys.settrace(previous)
            assert fired, (code.co_name, lineno)
            equal_disk(server, path)
            reloaded_reads_warn(monkeypatch, server, original["entry_id"])
            equal_disk(server, path)
    finally:
        sys.settrace(previous)


@pytest.mark.parametrize("fault", [RuntimeError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize("damage", ["unreadable", "corrupt"])
def test_unreadable_recovery_quarantines(monkeypatch, setup, tmp_path, fault, damage):
    from g6.abstraction import library
    server, original, _ = setup
    checked_pair(monkeypatch, server, original)
    path = state(monkeypatch, server, tmp_path)
    prior = set(server._library.entries)
    rename, opening = os.replace, builtins.open
    committed = []

    def interrupted(src, dst):
        rename(src, dst)
        committed.append(path.read_bytes())
        if damage == "corrupt":
            path.write_text('{"version":', encoding="utf-8")
        raise fault("post-rename fault")

    def unreadable(file, mode="r", *args, **kwargs):
        if (damage == "unreadable" and committed
                and os.path.normcase(os.path.realpath(file)) == os.path.normcase(os.path.realpath(path))):
            raise OSError("disk unreadable")
        return opening(file, mode, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(library.os, "replace", interrupted)
        patch.setattr(builtins, "open", unreadable)
        reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
        if isinstance(reply, SystemExit):
            assert fault is SystemExit
        else:
            blocked(reply, "tighten_abstraction")
        # LEAD NOTE 2026-12-09 (expose-fu2 repair 3 step 3, entries retained): replaces
        # `assert not server._library.entries`. The prior ids (including the checked
        # promotion pair) stay present, replies touching them are blocked and not
        # current, and none of them is promotable. Heal and refusal checks unchanged.
        retained_but_blocked(monkeypatch, server, prior)
        assert server._library._disk_error is not None
        for operation, args in READ_CASES:
            blocked(call(monkeypatch, server, operation, read_args(operation, args, original["entry_id"])), operation)
    # Restore readable authority, then contrast the refusals with served warnings.
    if damage == "corrupt":
        path.write_bytes(committed[0])
    server._library.reconcile_from_disk(str(path))
    reloaded_reads_warn(monkeypatch, server, original["entry_id"])
    equal_disk(server, path)
