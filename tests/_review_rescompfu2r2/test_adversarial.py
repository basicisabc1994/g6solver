"""fu2 review 2: offline independent probes against named production revisions."""
from __future__ import annotations

import asyncio
import errno
import inspect
import json
import os
from pathlib import Path
import sys
import threading

import pytest

CLEANUP = "G6_E_RESEARCH_CLEANUP_FAILED"
OPS = ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"]
ABORTS = [asyncio.CancelledError, KeyboardInterrupt, SystemExit, GeneratorExit]
PARAMS = {"ledger_jsonl": '{"kind":"probe","body":{}}\n',
          "certificate": {}, "artifact_sha256": "a" * 64}


@pytest.fixture(autouse=True)
def safety(monkeypatch, tmp_path):
    import g6
    from g6.core import llm
    assert Path(g6.__file__).resolve().is_relative_to(Path.cwd() / "src"), g6.__file__
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())


@pytest.fixture
def listed(monkeypatch):
    from g6.core import registry
    from g6.mcp import catalogue
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    return Path(os.environ["G6_HOME"])


def invoke(door, op="echa_verify_ledger", params=None):
    params = {"request_id": "fu2r2-request", "run_id": "fu2r2-run", **(PARAMS if params is None else params)}
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def storage_refused(reply):
    for part in (reply, reply["result"]):
        assert part["completion_state"] == "blocked-escalated", reply
        assert part["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID", reply
        assert part["warning_card"]["message"].startswith("research scratch storage refused:"), reply
    assert "fu2r2-private" not in json.dumps(reply)


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): marker/retry completion replaced by dead-owner crash recovery.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
def test_cancel_inside_underlying_exit_before_close(listed, monkeypatch, caplog, door, abort_type):
    """A stream exit can be interrupted before its real close, not only afterwards."""
    real_fdopen = os.fdopen
    abort = abort_type("exit interrupted before close")
    streams, exits, fired = [], [], []

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self

        def write(self, text):
            return self.raw.write(text)

        @property
        def closed(self):
            return self.raw.closed

        def close(self):
            return self.raw.close()

        def __exit__(self, *exc):
            exits.append(exc)
            if not fired:
                fired.append(True)
                raise abort
            return self.raw.__exit__(*exc)

    def opened(*args, **kwargs):
        wrapped = Stream(real_fdopen(*args, **kwargs))
        streams.append(wrapped)
        return wrapped

    escaped = None
    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", opened)
        try:
            invoke(door)
        except BaseException as exc:
            escaped = exc
    closed = [stream.raw.closed for stream in streams]
    leftovers = list(listed.rglob("*.jsonl"))
    for stream in streams:
        stream.raw.close()
    for path in leftovers:
        path.unlink(missing_ok=True)
    assert fired and escaped is abort, (fired, escaped)
    assert closed == [True], f"exit cancellation left stream open: closed={closed}, exits={len(exits)}, scratch={len(leftovers)}"
    assert not leftovers
    assert len(exits) == 1, "underlying exit must not be invoked twice"
    assert "fu2r2-private" not in caplog.text


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): marker/retry completion replaced by dead-owner crash recovery.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
def test_second_cancel_before_cleanup_close_still_closes(listed, monkeypatch, caplog, door, abort_type):
    """Preserve a write error, while a one-shot abort interrupts the cleanup close call."""
    from g6.research import component
    function = component._ledger_file.__wrapped__
    source, start = inspect.getsourcelines(function)
    nested = next((code for code in function.__code__.co_consts
                   if inspect.iscode(code) and code.co_name == "cleanup"), None)
    if nested is None:
        # Old finalizers perform this action directly in the generator.
        target_code = function.__code__
        target = start + next(i for i, line in enumerate(source)
                              if "close_stream(*sys.exc_info())" in line
                              or "owned_stream.__exit__(*sys.exc_info())" in line)
    else:
        target_code = nested
        target = start + next(i for i, line in enumerate(source) if "owned_stream.__exit__(*exc)" in line)
    primary = component._Refused(component.LEDGER_BROKEN, "original write refusal")
    abort = abort_type("secondary cancellation during cleanup")
    real_fdopen = os.fdopen
    streams, exits, fired = [], [], []
    # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 3 completion, precedence): count physical closes and capture the
    # stream owner, so the restated node can show the resources finish while the stop request re-raises.
    closes, owners = [], []
    owner_init = component._OwnedStream.__init__

    def initialise(self, stream):
        owner_init(self, stream)
        owners.append(self)

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self

        def write(self, text):
            raise primary

        def close(self):
            closes.append(True)
            return self.raw.close()

        def __exit__(self, *exc):
            exits.append(exc)
            return self.raw.__exit__(*exc)

    def opened(*args, **kwargs):
        wrapped = Stream(real_fdopen(*args, **kwargs))
        streams.append(wrapped)
        return wrapped

    def trace(frame, event, arg):
        if frame.f_code is target_code and event == "line" and frame.f_lineno == target and not fired:
            fired.append(True)
            raise abort
        return trace

    previous = sys.gettrace()
    reply = escaped = None
    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", opened)
        fault.setattr(component._OwnedStream, "__init__", initialise)
        try:
            sys.settrace(trace)
            reply = invoke(door)
        except BaseException as exc:
            escaped = exc
        finally:
            sys.settrace(previous)
    closed = [stream.raw.closed for stream in streams]
    leftovers = list(listed.rglob("*.jsonl"))
    for stream in streams:
        stream.raw.close()
    for path in leftovers:
        path.unlink(missing_ok=True)
    free = []

    def acquire():
        for owner in owners:
            got = owner._lock.acquire(blocking=False)
            free.append(got)
            if got:
                owner._lock.release()

    thread = threading.Thread(target=acquire, daemon=True)
    thread.start()
    thread.join(2)
    assert fired, "cleanup cancellation seam did not fire"
    # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 3 completion, precedence): a stop request outranks any ordinary
    # error and always re-raises; it is never turned into a reply. It re-raises as the same object and type on
    # both doors, and the earlier write refusal (stable code LEDGER_BROKEN) is attached beneath it as a note coded
    # G6_E_RESEARCH_CLEANUP_FAILED. Resources still finish: one physical close, no scratch, owner lock free.
    assert escaped is abort and type(escaped) is abort_type and reply is None, (escaped, reply)
    assert primary.code == component.LEDGER_BROKEN
    notes = getattr(escaped, "__notes__", [])
    assert any(note.startswith(CLEANUP + ":") and type(primary).__name__ in note for note in notes), notes
    assert closes == [True] and free == [True], (closes, free)
    assert closed == [True], f"second cancellation skipped stream close: closed={closed}, exits={len(exits)}, scratch={len(leftovers)}"
    assert len(exits) == 1 and not leftovers
    assert any(getattr(record, "code", None) == CLEANUP for record in caplog.records)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("device", ["CONIN$", "CONOUT$"])
def test_additional_device_home_stops_before_resolve(listed, monkeypatch, door, op, device):
    raw = str(listed / device)
    assert Path(raw).is_reserved(), "fixture must be a reserved Windows console name"
    calls = []
    resolve = Path.resolve

    def guarded(path, *args, **kwargs):
        if str(path).casefold() == raw.casefold():
            calls.append(str(path))
            raise OSError("review prevented potential device resolution")
        return resolve(path, *args, **kwargs)

    monkeypatch.setenv("G6_HOME", raw)
    monkeypatch.setattr(Path, "resolve", guarded)
    reply = invoke(door, op)
    storage_refused(reply)
    assert not calls, f"device home reached native resolution: {calls!r}"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("position", ["home", "ancestor"])
def test_local_home_reparse_to_unc_checked_before_resolve(listed, monkeypatch, door, op, position):
    """Model a UNC target of a real, fixture-local junction; block native resolution.

    The junction itself points only to a safe local fixture directory. readlink
    supplies the remote target as test data. No remote link is created or opened.
    """
    from g6.core import storage
    import _winapi
    home = listed if position == "home" else listed / "subhome"
    link = listed
    safe_target = listed.parent / "safe-target"
    safe_target.mkdir()
    _winapi.CreateJunction(str(safe_target), str(link))
    monkeypatch.setenv("G6_HOME", str(home))
    resolve = Path.resolve
    lstat = storage._lstat
    readlink = os.readlink
    calls, inspected = [], []

    def found(path):
        if Path(str(path).removeprefix("\\\\?\\")) == link:
            inspected.append("lstat")
        return lstat(path)

    def target(path, *args, **kwargs):
        if Path(str(path).removeprefix("\\\\?\\")) == link:
            inspected.append("readlink")
            return r"\\review.invalid\share\fu2r2-private"
        return readlink(path, *args, **kwargs)

    def guarded(path, *args, **kwargs):
        if path == home or home in path.parents:
            calls.append(str(path))
            raise OSError("review prevented native traversal of a network reparse target")
        return resolve(path, *args, **kwargs)

    monkeypatch.setattr(storage, "_lstat", found)
    monkeypatch.setattr(os, "readlink", target)
    monkeypatch.setattr(Path, "resolve", guarded)
    with pytest.raises(storage.PathRefused, match="network or device"):
        storage._link_elsewhere(home, 1)
    assert inspected == ["lstat", "readlink"], "modeled link must be discoverable without resolving it"
    inspected.clear()
    try:
        reply = invoke(door, op)
    finally:
        os.rmdir(link)  # remove only the fixture-local junction, never its target
    storage_refused(reply)
    assert not calls, f"home resolver reached before network-link preflight: resolves={calls!r}, inspected={inspected!r}"


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired as moot: per-run dir plus process exit; never close by number.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
def test_raw_descriptor_close_failure_is_reported(listed, monkeypatch, caplog, door):
    """fdopen failed without taking ownership; a subsequent raw close reports a failure."""
    from g6.research import component
    real_close = os.close
    descriptors, close_calls = [], []
    real_allocate = component.tempfile.mkstemp

    class CloseError(OSError):
        pass

    def allocate(*args, **kwargs):
        fd, name = real_allocate(*args, **kwargs)
        descriptors.append(fd)
        return fd, name

    def failed_open(*args, **kwargs):
        raise OSError("fdopen unavailable C:/fu2r2-private/open")

    def failed_close(fd):
        if fd in descriptors:
            close_calls.append(fd)
            # Like a close that releases ownership but reports a delayed I/O error.
            real_close(fd)
            raise CloseError(errno.EIO, "close failed C:/fu2r2-private/close")
        return real_close(fd)

    with monkeypatch.context() as fault:
        fault.setattr(component.tempfile, "mkstemp", allocate)
        fault.setattr(os, "fdopen", failed_open)
        fault.setattr(os, "close", failed_close)
        reply = invoke(door)
    storage_refused(reply)
    assert len(close_calls) == 1 and not list(listed.rglob("*.jsonl"))
    replied = CLEANUP in json.dumps(reply)
    warned = any(getattr(record, "code", None) == CLEANUP and "CloseError" in record.getMessage()
                 for record in caplog.records)
    assert replied and warned, f"raw descriptor close failure missing diagnostics: reply={replied}, log={warned}"
    assert "fu2r2-private" not in caplog.text


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
def test_cancel_at_owner_lock_release_does_not_keep_lock(listed, monkeypatch, door, abort_type):
    from g6.research import component
    owner_class = getattr(component, "_OwnedStream", None)
    if owner_class is None:
        pytest.skip("baseline has no stream owner lock")
    function = owner_class.__exit__
    source, start = inspect.getsourcelines(function)
    target = start + next(i for i, line in enumerate(source) if "with self._lock:" in line)
    abort = abort_type("cancel at lock release")
    events, owners, fired = [], [], []
    previous, escaped = sys.gettrace(), None

    def trace(frame, event, arg):
        if frame.f_code is function.__code__ and event == "line" and frame.f_lineno == target:
            events.append(True)
            if len(events) == 2:
                owners.append(frame.f_locals["self"])
                fired.append(True)
                raise abort
        return trace

    try:
        sys.settrace(trace)
        invoke(door)
    except BaseException as exc:
        escaped = exc
    finally:
        sys.settrace(previous)
    assert fired and escaped is abort, (len(events), escaped)
    free = []

    def acquire():
        got = owners[0]._lock.acquire(blocking=False)
        free.append(got)
        if got:
            owners[0]._lock.release()

    thread = threading.Thread(target=acquire, daemon=True)
    thread.start()
    thread.join(2)
    # If the fault exposed a retained lock, release this test thread's ownership.
    if free == [False]:
        owners[0]._lock.release()
    assert free == [True], f"owner lock retained after cancellation: {free!r}"
    assert not list(listed.rglob("*.jsonl"))


def test_owner_completion_is_idempotent_and_reentrant():
    from g6.research import component
    owner_class = getattr(component, "_OwnedStream", None)
    if owner_class is None:
        pytest.skip("baseline has no stream owner")
    states = []

    class Stream:
        def __exit__(self, *exc):
            states.append(owner._state)
            owner.__exit__(*exc)

    owner = owner_class(Stream())
    owner.__exit__(None, None, None)
    owner.__exit__(None, None, None)
    assert len(states) == 1
    assert owner._state == "closed"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
def test_lead_after_exit_probe_at_completion_seam(listed, monkeypatch, door, abort_type):
    """Behavior control retargeting b28fd237's now-stale after-exit probe."""
    from g6.research import component
    action = getattr(component, "_StreamExit", None)
    if action is None:
        pytest.skip("revision predates exit-completion action")
    function = action.__exit__
    source, start = inspect.getsourcelines(function)
    target = start + next(i for i, line in enumerate(source) if 'self._owner._state = "closed"' in line)
    real_fdopen = os.fdopen
    streams, exits, owners, fired = [], [], [], []
    abort = abort_type("abort after real exit, before completion bookkeeping")

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self

        def write(self, text):
            return self.raw.write(text)

        def __exit__(self, *exc):
            exits.append(exc)
            return self.raw.__exit__(*exc)

    def opened(*args, **kwargs):
        stream = Stream(real_fdopen(*args, **kwargs))
        streams.append(stream)
        return stream

    def trace(frame, event, arg):
        if frame.f_code is function.__code__ and event == "line" and frame.f_lineno == target and not fired:
            owners.append(frame.f_locals["self"]._owner)
            fired.append(True)
            raise abort
        return trace

    previous, escaped = sys.gettrace(), None
    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", opened)
        try:
            sys.settrace(trace)
            invoke(door)
        except BaseException as exc:
            escaped = exc
        finally:
            sys.settrace(previous)
    closed = [stream.raw.closed for stream in streams]
    leftovers = list(listed.rglob("*.jsonl"))
    for stream in streams:
        stream.raw.close()
    for path in leftovers:
        path.unlink()
    assert fired and escaped is abort
    assert closed == [True] and len(exits) == 1 and not leftovers
    free = []

    def acquire():
        got = owners[0]._lock.acquire(blocking=False)
        free.append(got)
        if got:
            owners[0]._lock.release()

    thread = threading.Thread(target=acquire, daemon=True)
    thread.start()
    thread.join(2)
    assert free == [True]


def test_cleanup_code_inventory():
    from g6.core import refusals
    from g6.research import component
    assert refusals.LAYERS[CLEANUP] == ("person", "research")
    assert refusals.read_package(Path(component.__file__).with_name("__init__.py"))[CLEANUP] == "person"


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_original_warning_fields_preserved_with_cleanup_extension(listed, monkeypatch, caplog, door):
    example = invoke(door, "echa_example", {})["result"]["ledger_jsonl"]
    params = {**PARAMS, "ledger_jsonl": example}
    before = invoke(door, "echa_certificate_view", params)
    from g6.research import component  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): run-directory deletion seam.
    rmtree = component.shutil.rmtree

    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): deny the per-run directory deletion, not a flat-file unlink.
    def denied(path, *args, **kwargs):
        if component._RUN_OWNER.fullmatch(Path(path).name):
            raise PermissionError("unlink failed C:/fu2r2-private/scratch")
        return rmtree(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(component.shutil, "rmtree", denied)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): new seam.
        after = invoke(door, "echa_certificate_view", params)
    for path in listed.rglob("*.jsonl"):
        rmtree(path.parent)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): remove the kept run directory.
    for original, reply in ((before, after), (before["result"], after["result"])):
        for key, value in original["warning_card"].items():
            assert reply["warning_card"][key] == value, (key, original, reply)
        assert reply["warning_card"]["cleanup_warning"]["code"] == CLEANUP
    assert "fu2r2-private" not in json.dumps(after) + caplog.text


def test_mcp_handler_signature():
    from g6.mcp import invoke_reply
    assert list(inspect.signature(invoke_reply).parameters) == [
        "component", "op", "params_json", "registry", "allow_sensitive"]
