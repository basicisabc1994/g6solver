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
    monkeypatch.setattr(server.mcp, "run", lambda: replies.append(call(monkeypatch, server, "leaderboard", {})))
    server.main()
    assert replies
    blocked(replies[0], "leaderboard")
    assert path.read_bytes() == damaged
    assert not server._library.entries


@pytest.mark.parametrize("operation,args", [
    ("leaderboard", {}), ("describe_domain", {"name": "toy"}),
    ("find_counterexamples", {"budget": 20}),
    ("advise_pruning", {"candidates_json": '[{"x": 0.3}]'}),
])
def test_every_healed_reply_warns(monkeypatch, setup, tmp_path, operation, args):
    from g6.abstraction import Library
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    child = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})["new_entry"]
    monkeypatch.setattr(server, "_library", Library())
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    monkeypatch.setattr(server.mcp, "run", lambda: None)
    server.main()
    for _ in range(2):
        arguments = dict(args)
        if operation in {"find_counterexamples", "advise_pruning"}:
            arguments["entry_id"] = child["entry_id"]
        reply = call(monkeypatch, server, operation, arguments)
        blocked(reply, operation)
        assert reply["generation_used"] is not None
    equal_disk(server, path)


def test_loaded_entries_never_promote(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    # Two distinct domains with otherwise identical genuine checked evidence.
    entry = server._library.get(original["entry_id"])
    assert entry.status == "checked"
    from copy import deepcopy
    other = deepcopy(entry)
    other.entry_id, other.domain_name = "quotient-other", "other"
    server._library.entries[other.entry_id] = other
    assert server._library.promotable() == ["quotient"]
    path = state(monkeypatch, server, tmp_path)
    restored, domains = Library.load(str(path))
    monkeypatch.setattr(server, "_library", restored)
    monkeypatch.setattr(server, "_domains", domains)
    assert call(monkeypatch, server, "leaderboard", {})["promotable_kinds"] == []


@pytest.mark.parametrize("operation", ["leaderboard", "describe_domain", "revalidate", "record_evaluation", "save_state"])
def test_corrupt_running_state_has_full_envelope(monkeypatch, setup, tmp_path, operation):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    path.write_text('{"version":', encoding="utf-8")
    args = {"leaderboard": {}, "describe_domain": {"name": "toy"},
            "revalidate": {"entry_id": original["entry_id"], "budget": 20},
            "record_evaluation": {"domain": "toy", "config_json": '{"x": 0.3}', "objective": 0.},
            "save_state": {"path": str(tmp_path / "backup.json")}}[operation]
    blocked(call(monkeypatch, server, operation, args), operation)
    assert not server._library.entries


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


@pytest.mark.parametrize("fault", [RuntimeError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize("second", [False, True])
def test_every_save_and_recovery_line(monkeypatch, setup, tmp_path, fault, second):
    """Inject at every reached executable line, including recovery's own steps.

    Each sub-operation starts from the same durable snapshot. A trace fault
    disables tracing itself; a separate restore fault exercises nested recovery.
    """
    from g6.abstraction import Library
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    saved = path.read_bytes()
    methods = [Library.save, Library.load.__func__, Library._from_state.__func__, server._commit_locked]
    if hasattr(Library, "reconcile_from_disk"):
        methods.append(Library.reconcile_from_disk)
    codes = {fn.__code__ for fn in methods}
    reached = set()
    ordinary_restore = Library._from_state.__func__

    def collect(frame, event, arg):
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
    finally:
        sys.settrace(previous)


def test_unreadable_recovery_quarantines(monkeypatch, setup, tmp_path):
    from g6.abstraction import library
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    rename, opening = os.replace, builtins.open
    committed = []

    def interrupted(src, dst):
        rename(src, dst)
        committed.append(True)
        raise RuntimeError("post-rename fault")

    def unreadable(file, mode="r", *args, **kwargs):
        if committed and os.path.normcase(os.path.realpath(file)) == os.path.normcase(os.path.realpath(path)):
            raise OSError("disk unreadable")
        return opening(file, mode, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(library.os, "replace", interrupted)
        patch.setattr(builtins, "open", unreadable)
        reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
        blocked(reply, "tighten_abstraction")
        assert not server._library.entries
        blocked(call(monkeypatch, server, "leaderboard", {}), "leaderboard")
