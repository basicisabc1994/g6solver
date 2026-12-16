# SPDX-License-Identifier: Apache-2.0
"""Crash recovery outcomes through research's Python/MCP doors and doctor."""
from __future__ import annotations

import asyncio
import builtins
import json
import os
from pathlib import Path
import shutil
import stat
from types import SimpleNamespace

import pytest

ABORTS = [asyncio.CancelledError, KeyboardInterrupt, SystemExit, GeneratorExit]
DOORS = ["python", "mcp"]
COMPLETERS = ["python", "mcp", "doctor"]
LEDGER = '{"kind":"probe","body":{}}\n'


@pytest.fixture
def home(monkeypatch, tmp_path):
    from g6.core import llm, registry
    from g6.mcp import catalogue

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    result = tmp_path / "home"
    monkeypatch.setenv("G6_HOME", str(result))
    return result


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): allow an ill-typed ledger validation sweep without allocating a run.
def invoke(door, op="echa_verify_ledger", params=None):
    if params is None and op == "echa_verify_ledger":
        text = invoke(door, "echa_example")["result"]["ledger_jsonl"]
        params = {"ledger_jsonl": text}
    elif params is None:  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): preserve explicit validation parameters.
        params = {}
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def complete(completer, op="help"):
    if completer == "doctor":
        from g6.cli.doctor import _research_cleanup
        check = _research_cleanup()
        assert check.status != "fail"
    else:
        reply = invoke(completer, op)
        assert reply["ok"]
        assert reply["result"]["warning_card"]["code"] != "G6_E_RESEARCH_CLEANUP_FAILED"


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): ledger validation is the cleanup trigger; doctor keeps its existing path.
def complete_ledger(completer):
    if completer == "doctor":
        complete(completer)
    else:
        reply = invoke(completer, "echa_verify_ledger", {"ledger_jsonl": []})
        assert not reply["ok"]
        assert reply["result"]["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID"


def abandoned(home, name="4242-100-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"):
    run = home / "research" / "scratch" / name
    run.mkdir(parents=True)
    (run / "ledger.jsonl").write_text(LEDGER, encoding="utf-8")
    return run


@pytest.mark.parametrize("completer", COMPLETERS)
@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("abort_type", ABORTS)
def test_interrupted_run_swept_after_owner_dies(home, monkeypatch, completer, door, abort_type):
    """Removing the next-call sweep leaves a real interrupted run on disk."""
    from g6.research import component

    stop = abort_type("interrupted deletion")
    removed = []

    def interrupted(path, *args, **kwargs):
        removed.append(Path(path))
        raise stop

    with monkeypatch.context() as fault:
        fault.setattr(shutil, "rmtree", interrupted)
        with pytest.raises(abort_type) as caught:
            invoke(door)
    assert caught.value is stop
    assert len(removed) == 1 and removed[0].is_dir()
    run = removed[0]
    # Model the interrupted process exiting. Its fds die with it; the next
    # process can prove the old owner's death without retaining Python objects.
    monkeypatch.setattr(component, "_process_start", lambda pid: None)
    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): sweep through ledger validation without changing ownership outcomes.
    complete_ledger(completer)
    assert not run.exists()
    assert not list((home / "research" / "scratch").iterdir())
    assert not (home / "research" / "pending-cleanup").exists()


@pytest.mark.parametrize("completer", COMPLETERS)
@pytest.mark.parametrize("op", ["help", "echa_verify_ledger"])
def test_live_owner_untouched_and_never_blocks(home, monkeypatch, completer, op):
    """Deleting or refusing another live owner's run breaks availability."""
    from g6.research import component

    run = abandoned(home)
    original = (run / "ledger.jsonl").read_bytes()
    real_probe = component._process_start
    monkeypatch.setattr(component, "_process_start", lambda pid: 100 if pid == 4242 else real_probe(pid))
    complete(completer, op)
    assert (run / "ledger.jsonl").read_bytes() == original


@pytest.mark.parametrize("completer", COMPLETERS)
@pytest.mark.parametrize("identity", ["dead", "reused", "same", "unknown"])
def test_pid_and_start_time_decide_ownership(home, monkeypatch, completer, identity):
    """PID-only checks retain a reused PID or delete the current live owner."""
    from g6.research import component

    run = abandoned(home, f"{os.getpid()}-100-{'b' * 32}")

    def probe(pid):
        assert pid == os.getpid()
        if identity == "unknown":
            raise PermissionError("owner cannot be queried")
        return {"dead": None, "reused": 101, "same": 100}[identity]

    monkeypatch.setattr(component, "_process_start", probe)
    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): sweep through ledger validation without changing ownership outcomes.
    complete_ledger(completer)
    assert run.exists() is (identity in {"same", "unknown"})


@pytest.mark.parametrize("completer", COMPLETERS)
@pytest.mark.parametrize("name", ["unreadable-owner", "0-100-" + "c" * 32, "4242-0-" + "c" * 32])
def test_malformed_owner_is_left_without_blocking(home, monkeypatch, completer, name):
    from g6.research import component

    run = abandoned(home, name)

    def unexpected(pid):
        pytest.fail("malformed owner must not be probed")

    monkeypatch.setattr(component, "_process_start", unexpected)
    complete(completer)
    assert (run / "ledger.jsonl").read_text(encoding="utf-8") == LEDGER


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("ordinary_error", [False, True])
def test_finally_deletes_run_once(home, monkeypatch, door, ordinary_error):
    """Success and ordinary errors have exactly one directory deletion."""
    from g6.research import component

    remove = shutil.rmtree
    deleted = []

    def removing(path, *args, **kwargs):
        deleted.append(Path(path))
        return remove(path, *args, **kwargs)

    if ordinary_error:
        def refused(text):
            raise component._Refused(component.LEDGER_BROKEN, "ordinary input refusal")
        monkeypatch.setattr(component, "_validate_echa_records", refused)
    monkeypatch.setattr(shutil, "rmtree", removing)
    reply = invoke(door)
    assert reply["ok"] is (not ordinary_error)
    assert reply["result"]["completion_state"] == ("blocked-escalated" if ordinary_error else "qualified-draft")
    assert len(deleted) == 1 and not deleted[0].exists()
    assert deleted[0].parent == home / "research" / "scratch"
    pid, start, unique = deleted[0].name.split("-")
    assert int(pid) == os.getpid() and int(start) > 0 and len(unique) == 32


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("primary", ["stop", "ordinary"])
def test_first_stop_identity_and_cleanup_notes(home, monkeypatch, door, abort_type, primary):
    from g6.research import component

    stop = abort_type("first stop")
    initial = stop if primary == "stop" else component._Refused(component.LEDGER_BROKEN, "ordinary error")
    later = SystemExit("later stop") if primary == "stop" else stop
    deletions = []

    def refused(text):
        raise initial

    def interrupted(path, *args, **kwargs):
        deletions.append(Path(path))
        raise later

    monkeypatch.setattr(component, "_validate_echa_records", refused)
    monkeypatch.setattr(shutil, "rmtree", interrupted)
    with pytest.raises(abort_type) as caught:
        invoke(door)
    assert caught.value is stop
    assert len(deletions) == 1
    assert any(component.CLEANUP_FAILED in note for note in getattr(stop, "__notes__", []))


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("abort_type", [None, *ABORTS])
def test_no_fd_closed_by_number(home, monkeypatch, door, abort_type):
    """Object ownership never falls back to a reusable numeric descriptor."""
    from g6.research import component

    numeric_closes = []
    close = os.close

    def forbidden(fd):
        numeric_closes.append(fd)
        return close(fd)

    monkeypatch.setattr(os, "close", forbidden)
    if abort_type is not None:
        stop = abort_type("reader stop")

        def refused(text):
            raise stop

        monkeypatch.setattr(component, "_validate_echa_records", refused)
        with pytest.raises(abort_type) as caught:
            invoke(door)
        assert caught.value is stop
    else:
        assert invoke(door)["ok"]
    assert numeric_closes == []


def test_process_start_matches_current_process_and_missing_pid():
    from g6.research.component import _process_start

    first = _process_start(os.getpid())
    assert isinstance(first, int) and first > 0
    assert _process_start(os.getpid()) == first
    assert _process_start(2**32 - 4) is None


@pytest.mark.parametrize("door", DOORS)
def test_stream_close_once_even_when_write_stops(home, monkeypatch, door):
    """A failing write still closes its owned stream once before deletion."""
    real_open = builtins.open
    streams, closes = [], []
    stop = asyncio.CancelledError("write stop")

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def write(self, text):
            raise stop

        def flush(self):
            self.raw.flush()

        def close(self):
            closes.append(True)
            self.raw.close()

    def opened(path, *args, **kwargs):
        raw = real_open(path, *args, **kwargs)
        if Path(path).name == "ledger.jsonl" and args and args[0] == "x":
            stream = Stream(raw)
            streams.append(stream)
            return stream
        return raw

    monkeypatch.setattr(builtins, "open", opened)
    with pytest.raises(asyncio.CancelledError) as caught:
        invoke(door)
    assert caught.value is stop
    assert closes == [True] and streams[0].raw.closed
    assert not list((home / "research" / "scratch").iterdir())


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("note_fault", [False, True])
def test_cleanup_failure_preserves_refusal_and_warning(home, monkeypatch, door, note_fault):
    """A secondary cleanup error never replaces the original ledger refusal."""
    from g6.research import component

    original = component._Refused(component.LEDGER_BROKEN, "original ledger refusal")

    def refused(text):
        raise original

    def denied(*args, **kwargs):
        raise PermissionError("deletion denied")

    def bad_note(note):
        raise MemoryError("note unavailable")

    if note_fault:
        original.add_note = bad_note
    monkeypatch.setattr(component, "_validate_echa_records", refused)
    monkeypatch.setattr(shutil, "rmtree", denied)
    reply = invoke(door)
    assert not reply["ok"]
    for part in (reply, reply["result"]):
        assert part["warning_card"]["code"] == component.LEDGER_BROKEN
        assert part["warning_card"]["cleanup_warning"]["code"] == component.CLEANUP_FAILED
    assert str(original) == "original ledger refusal"


@pytest.mark.parametrize("door", DOORS)
def test_cleanup_failure_alone_is_storage_refusal(home, monkeypatch, door):
    from g6.research import component

    unrelated = RuntimeError("previously handled")

    def denied(*args, **kwargs):
        raise PermissionError("deletion denied")

    monkeypatch.setattr(shutil, "rmtree", denied)
    try:
        raise unrelated
    except RuntimeError:
        reply = invoke(door)
    assert not reply["ok"]
    assert reply["result"]["warning_card"]["code"] == component.INPUT_INVALID
    assert reply["result"]["warning_card"]["cleanup_warning"]["code"] == component.CLEANUP_FAILED
    assert not getattr(unrelated, "__notes__", [])


@pytest.mark.parametrize("completer", COMPLETERS)
def test_concurrent_sweep_absence_is_success(home, monkeypatch, completer):
    from g6.research import component

    run = abandoned(home)
    monkeypatch.setattr(component, "_process_start", lambda pid: None)
    remove = shutil.rmtree
    raced = []

    def other_sweeper_first(path, *args, **kwargs):
        remove(path, *args, **kwargs)
        raced.append(True)
        raise FileNotFoundError("already removed")

    monkeypatch.setattr(shutil, "rmtree", other_sweeper_first)
    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): sweep through ledger validation without changing ownership outcomes.
    complete_ledger(completer)
    assert raced == [True] and not run.exists()


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("child", [False, True])
@pytest.mark.parametrize("stem", [
    "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
    *[f"COM{i}" for i in range(10)], *[f"LPT{i}" for i in range(10)],
    "COM\u00b9", "COM\u00b2", "COM\u00b3", "LPT\u00b9", "LPT\u00b2", "LPT\u00b3",
])
def test_reserved_home_refused_before_io(home, monkeypatch, door, extended, child, stem):
    """The new allocation method must retain every lexical device stem gate."""
    from g6.core import storage
    from g6.research import component

    raw = str(home / (stem.swapcase() + " .txt")) + ("\\child" if child else "")
    if extended:
        raw = "\\\\?\\" + raw
    monkeypatch.setenv("G6_HOME", raw)
    seen = []

    def forbidden(*args, **kwargs):
        seen.append(True)
        raise AssertionError("reserved home reached filesystem")

    with monkeypatch.context() as fault:
        fault.setattr(storage, "g6_home", forbidden)
        fault.setattr(storage, "contained", forbidden)
        for name in ("resolve", "expanduser", "mkdir", "open"):
            fault.setattr(Path, name, forbidden)
        for name in ("stat", "lstat", "open", "mkdir"):
            fault.setattr(os, name, forbidden)
        with pytest.raises(component.PathRefused):
            component._scratch_folder()
    assert seen == []
    reply = invoke(door)
    assert reply["result"]["warning_card"]["code"] == component.INPUT_INVALID
    assert not home.exists()


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("name", ["CONSOLE", "COM10", "LPT", "NULL.txt", "con1"])
def test_near_device_home_allocates_one_run(home, monkeypatch, door, name):
    selected = home / name
    monkeypatch.setenv("G6_HOME", str(selected))
    remove = shutil.rmtree
    deleted = []

    def removing(path, *args, **kwargs):
        deleted.append(Path(path))
        return remove(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", removing)
    reply = invoke(door)
    assert reply["ok"] and reply["result"]["completion_state"] == "qualified-draft"
    assert len(deleted) == 1 and deleted[0].parent == selected / "research" / "scratch"
    assert not deleted[0].exists()


@pytest.mark.parametrize("completer", COMPLETERS)
def test_unreadable_run_is_left_without_blocking(home, monkeypatch, completer):
    run = abandoned(home)
    real_stat = Path.lstat

    def unreadable(path, *args, **kwargs):
        if path == run:
            raise PermissionError("run is unreadable")
        return real_stat(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "lstat", unreadable)
        complete(completer)
    assert (run / "ledger.jsonl").read_text(encoding="utf-8") == LEDGER


@pytest.mark.parametrize("first_type,later_type", [
    (RuntimeError, ValueError), (OSError, OSError),
    (asyncio.CancelledError, OSError), (OSError, asyncio.CancelledError),
])
def test_first_exception_in_winning_rank_keeps_identity(home, monkeypatch, first_type, later_type):
    from g6.research import component

    first, later = first_type("body failure"), later_type("deletion failure")
    winner = later if isinstance(first, Exception) and not isinstance(later, Exception) else first

    def denied(*args, **kwargs):
        raise later

    monkeypatch.setattr(shutil, "rmtree", denied)
    with pytest.raises(type(winner)) as caught:
        with component._ledger_file(LEDGER):
            raise first
    assert caught.value is winner
    assert any(component.CLEANUP_FAILED in note for note in getattr(winner, "__notes__", []))


@pytest.mark.parametrize("door", DOORS)
def test_close_stop_still_attempts_directory_deletion_once(home, monkeypatch, door):
    real_open, remove = builtins.open, shutil.rmtree
    stop = asyncio.CancelledError("close stop")
    closed, removed = [], []

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def write(self, text):
            return self.raw.write(text)

        def flush(self):
            self.raw.flush()

        def close(self):
            closed.append(True)
            self.raw.close()
            raise stop

    def opened(path, *args, **kwargs):
        raw = real_open(path, *args, **kwargs)
        return Stream(raw) if Path(path).name == "ledger.jsonl" and args and args[0] == "x" else raw

    def removing(path, *args, **kwargs):
        removed.append(Path(path))
        return remove(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", opened)
    monkeypatch.setattr(shutil, "rmtree", removing)
    with pytest.raises(asyncio.CancelledError) as caught:
        invoke(door)
    assert caught.value is stop
    assert closed == [True] and len(removed) == 1 and not removed[0].exists()


@pytest.mark.parametrize("door", DOORS)
def test_one_checked_home_owns_allocation(home, monkeypatch, door):
    from g6.core import storage

    lookups = []

    def checked_home():
        lookups.append(True)
        assert len(lookups) == 1, "allocation resolved home twice"
        return home

    monkeypatch.setattr(storage, "g6_home", checked_home)
    assert invoke(door)["ok"]
    assert lookups == [True]
    assert (home / "research" / "scratch").is_dir()
    assert not list((home / "research" / "scratch").iterdir())


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("extended", [False, True])
def test_extended_local_home_stays_local(home, monkeypatch, door, extended):
    monkeypatch.setenv("G6_HOME", "\\\\?\\" + str(home) if extended else str(home))
    assert invoke(door)["ok"]
    assert (home / "research" / "scratch").is_dir()
    assert not list((home / "research" / "scratch").iterdir())


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("raw", ["relative-state", "~", "//server/share/state", "\\\\.\\pipe\\state"])
def test_nonlocal_home_refused_before_io(home, monkeypatch, door, raw):
    from g6.core import storage
    from g6.research import component

    monkeypatch.setenv("G6_HOME", raw)
    seen = []

    def forbidden(*args, **kwargs):
        seen.append(True)
        raise AssertionError("nonlocal home reached filesystem")

    with monkeypatch.context() as fault:
        fault.setattr(storage, "g6_home", forbidden)
        fault.setattr(storage, "contained", forbidden)
        fault.setattr(Path, "resolve", forbidden)
        fault.setattr(os, "lstat", forbidden)
        with pytest.raises(component.PathRefused):
            component._scratch_folder()
    assert seen == []
    reply = invoke(door)
    assert reply["result"]["warning_card"]["code"] == component.INPUT_INVALID


@pytest.mark.parametrize("door", DOORS)
def test_reparse_preflight_before_resolution(home, monkeypatch, door):
    """Model a remote reparse without creating or following a real link."""
    from g6.research import component

    home.mkdir()
    real_stat, real_readlink = os.lstat, os.readlink
    readlinks, remote_reads = [], []

    def linked(path, *args, **kwargs):
        if str(path).startswith("\\\\"):
            remote_reads.append(True)
            raise AssertionError("remote target inspected")
        if Path(path) == home:
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return real_stat(path, *args, **kwargs)

    def target(path, *args, **kwargs):
        if Path(path) == home:
            readlinks.append(True)
            return "\\\\server\\share\\state"
        return real_readlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", linked)
    monkeypatch.setattr(os, "readlink", target)
    reply = invoke(door)
    assert reply["result"]["warning_card"]["code"] == component.INPUT_INVALID
    assert readlinks and remote_reads == []


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("op", ["help", "ops", "echa_verify_ledger"])
def test_invalid_input_still_sweeps_dead_owner(home, monkeypatch, door, op):
    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): observe lookup and sweep only for the ledger validation rows.
    from g6.core import storage
    from g6.research import component

    run = abandoned(home)
    monkeypatch.setattr(component, "_process_start", lambda pid: None)
    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): record storage entry while preserving the real sweep.
    lookups, sweeps = [], []
    lookup, sweep = storage.g6_home, component._sweep_research_scratch

    def checked_home():
        lookups.append(True)
        return lookup()

    def swept(folder):
        sweeps.append(folder)
        return sweep(folder)

    monkeypatch.setattr(storage, "g6_home", checked_home)
    monkeypatch.setattr(component, "_sweep_research_scratch", swept)
    if door == "mcp":
        from g6.mcp import invoke_reply
        reply = invoke_reply("research", op, '{"ledger_jsonl": []}')
    else:
        import g6
        reply = g6.invoke("research", op, {"ledger_jsonl": []})
    assert not reply["ok"]
    if op == "echa_verify_ledger":
        assert reply["result"]["warning_card"]["code"] == component.INPUT_INVALID
        # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): invalid non-ledger calls leave abandoned runs and never enter storage.
        assert not run.exists()
    else:
        assert run.exists()
        assert lookups == sweeps == []


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("stage", ["mkdir", "open", "write", "flush", "read", "close", "delete"])
def test_scratch_oserrors_keep_storage_envelope(home, monkeypatch, door, stage):
    """The new stream/directory boundaries still translate storage faults."""
    from g6.research import component
    from g6.research.echa import Ledger

    real_open, real_mkdir = builtins.open, Path.mkdir
    streams = []

    def denied(*args, **kwargs):
        raise PermissionError("scratch operation denied")

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def write(self, text):
            return denied() if stage == "write" else self.raw.write(text)

        def flush(self):
            return denied() if stage == "flush" else self.raw.flush()

        def close(self):
            self.raw.close()
            if stage == "close":
                denied()

    def opened(path, *args, **kwargs):
        if Path(path).name == "ledger.jsonl" and args and args[0] == "x":
            if stage == "open":
                denied()
            stream = Stream(real_open(path, *args, **kwargs))
            streams.append(stream)
            return stream
        return real_open(path, *args, **kwargs)

    def mkdir(path, *args, **kwargs):
        if path.parent == home / "research" / "scratch":
            denied()
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", opened)
    if stage == "mkdir":
        monkeypatch.setattr(Path, "mkdir", mkdir)
    if stage == "read":
        monkeypatch.setattr(Ledger, "audit", classmethod(denied))
    if stage == "delete":
        monkeypatch.setattr(shutil, "rmtree", denied)
    reply = invoke(door)
    assert not reply["ok"]
    assert reply["result"]["warning_card"]["code"] == component.INPUT_INVALID
    assert all(stream.raw.closed for stream in streams)
