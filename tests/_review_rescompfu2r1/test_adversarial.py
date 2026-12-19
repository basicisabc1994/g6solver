"""fu2 review 1: independent behavior probes, loaded from a named revision."""
from __future__ import annotations

import asyncio
import inspect
import json
import os
from pathlib import Path
import sys
import threading

import pytest

CLEANUP = "G6_E_RESEARCH_CLEANUP_FAILED"
OPS = ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"]
PARAMS = {"ledger_jsonl": '{"kind":"probe","body":{}}\n',
          "certificate": {}, "artifact_sha256": "a" * 64}
ABORTS = [KeyboardInterrupt, SystemExit, GeneratorExit, asyncio.CancelledError]


@pytest.fixture(autouse=True)
def safety(monkeypatch, tmp_path):
    import g6
    from g6.core import llm
    assert Path(g6.__file__).resolve().is_relative_to(Path.cwd() / "src"), g6.__file__
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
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
    params = {"request_id": "fu2r1-request", "run_id": "fu2r1-run", **(PARAMS if params is None else params)}
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def storage_refusal(reply):
    for part in (reply, reply["result"]):
        assert part["completion_state"] == "blocked-escalated", reply
        assert part["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID", reply
        assert part["warning_card"]["message"].startswith("research scratch storage refused:"), reply
    assert "fu2r1-private" not in json.dumps(reply)


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): marker/retry completion replaced by dead-owner crash recovery.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
def test_cancel_inside_owner_before_underlying_exit(listed, monkeypatch, door, abort_type):
    """Interrupt after entering the owner's finally, before calling the real exit."""
    from g6.research import component
    ledger = component._ledger_file.__wrapped__
    owner = getattr(component, "_OwnedStream", None)
    if owner is not None:
        function = owner.__exit__
        needle = "self._stream.__exit__(*exc)"
    else:
        function = ledger
        needle = "owned_stream.__exit__(*exc)"
    source, start = inspect.getsourcelines(function)
    code = function.__code__
    if owner is None:
        code = next(c for c in code.co_consts if inspect.iscode(c) and c.co_name == "close_stream")
    target = start + next(i for i, line in enumerate(source) if needle in line)
    streams, exits, fired, owners = [], [], [], []
    real_fdopen = os.fdopen
    abort = abort_type("original cancellation")

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def write(self, value):
            return self.stream.write(value)

        def __exit__(self, *exc):
            exits.append(exc)
            return self.stream.__exit__(*exc)

    def opened(*args, **kwargs):
        stream = Stream(real_fdopen(*args, **kwargs))
        streams.append(stream)
        return stream

    def trace(frame, event, arg):
        if frame.f_code is code and event == "line" and frame.f_lineno == target and not fired:
            fired.append(True)
            if "self" in frame.f_locals:
                owners.append(frame.f_locals["self"])
            raise abort
        return trace

    escaped = None
    previous = sys.gettrace()
    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", opened)
        try:
            sys.settrace(trace)
            invoke(door)
        except BaseException as exc:
            escaped = exc
        finally:
            sys.settrace(previous)
    closed = [item.stream.closed for item in streams]
    leftovers = list(listed.rglob("*.jsonl"))
    lock_free = []
    if owners:
        def check_lock():
            got = owners[0]._lock.acquire(blocking=False)
            lock_free.append(got)
            if got:
                owners[0]._lock.release()
        thread = threading.Thread(target=check_lock, daemon=True)
        thread.start()
        thread.join(2)
    for item in streams:
        item.stream.close()
    for path in leftovers:
        path.unlink(missing_ok=True)
    print("OWNER_BEFORE_EXIT", dict(closed=closed, exits=len(exits), leftovers=len(leftovers), lock_free=lock_free))
    assert fired and escaped is abort, (fired, escaped)
    assert streams and all(closed), f"stream left open: exits={len(exits)}, closed={closed}, leftovers={len(leftovers)}"
    assert not leftovers
    assert not owners or lock_free == [True]


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_handled_caller_exception_does_not_hide_unlink_failure(listed, monkeypatch, caplog, door):
    """A successful call from an except suite has no research exception to preserve."""
    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): restated: deny the per-run directory deletion, not a flat-file unlink.
    from g6.research import component
    real_rmtree = component.shutil.rmtree
    example = invoke(door, "echa_example", {})["result"]["ledger_jsonl"]
    attempts = []

    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): the run directory (PID-start-token name) is the scratch now.
    def denied(path, *args, **kwargs):
        if component._RUN_OWNER.fullmatch(Path(path).name):
            attempts.append(path)
            raise PermissionError("cleanup failed C:/fu2r1-private/secret")
        return real_rmtree(path, *args, **kwargs)

    unrelated = RuntimeError("caller handled this before invoking research")
    with monkeypatch.context() as fault:
        fault.setattr(component.shutil, "rmtree", denied)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): new seam.
        try:
            raise unrelated
        except RuntimeError:
            reply = invoke(door, params={"ledger_jsonl": example})
    leftovers = list(listed.rglob("*.jsonl"))
    for path in leftovers:
        real_rmtree(path.parent)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): remove the kept run directory.
    assert attempts and leftovers, "cleanup fault was not reached"
    assert not reply["ok"], f"unlink failure suppressed by unrelated caller exception: {reply}"
    storage_refusal(reply)
    assert not getattr(unrelated, "__notes__", []), "research modified an unrelated handled exception"


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_normal_close_failure_is_coded(listed, monkeypatch, caplog, door):
    from g6.research import component
    real_open = open  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): the stream comes from open(), not os.fdopen.
    exits = []

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def write(self, value):
            return self.stream.write(value)

        # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): the run's one stream close replaces the fdopen __exit__.
        def flush(self):
            return self.stream.flush()

        def close(self):
            exits.append(())
            self.stream.close()
            raise OSError("flush/close failed C:/fu2r1-private/secret")

        def __exit__(self, *exc):
            exits.append(exc)
            self.stream.__exit__(*exc)
            raise OSError("flush/close failed C:/fu2r1-private/secret")

    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): inject at the component's stream open instead of os.fdopen.
    monkeypatch.setattr(component, "open", lambda *a, **k: Stream(real_open(*a, **k)), raising=False)
    reply = invoke(door)
    storage_refusal(reply)
    assert len(exits) == 1
    assert not list(listed.rglob("*.jsonl"))
    assert any(getattr(record, "code", None) == CLEANUP for record in caplog.records), "close failure has no CLEANUP_FAILED diagnostic"


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_cleanup_warning_reaches_reply_beside_original_code(listed, monkeypatch, caplog, door):
    from g6.research import component
    real_rmtree = component.shutil.rmtree  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): run-directory deletion seam.
    original = component._Refused(component.LEDGER_BROKEN, "original broken ledger")

    def reader(text):
        raise original

    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): deny the per-run directory deletion, not a flat-file unlink.
    def denied(path, *args, **kwargs):
        if component._RUN_OWNER.fullmatch(Path(path).name):
            raise PermissionError("cleanup failed C:/fu2r1-private/secret")
        return real_rmtree(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(component, "_validate_echa_records", reader)
        fault.setattr(component.shutil, "rmtree", denied)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): new seam.
        reply = invoke(door)
    for path in listed.rglob("*.jsonl"):
        real_rmtree(path.parent)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): remove the kept run directory.
    assert reply["warning_card"]["code"] == component.LEDGER_BROKEN
    assert "fu2r1-private" not in json.dumps(reply) + caplog.text
    assert any(getattr(record, "code", None) == CLEANUP for record in caplog.records), "missing log diagnostic"
    assert CLEANUP in json.dumps(reply), "secondary CLEANUP_FAILED code missing from research reply"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("spelling", ["drive-relative", "unc-mixed", "extended-unc-mixed", "device-mixed", "env", "tilde"])
def test_other_nonlocal_spellings_stop_before_lookup(listed, monkeypatch, door, op, spelling):
    from g6.core import storage
    raw = {"drive-relative": "C:fu2r1-private", "unc-mixed": "/\\server/share/fu2r1-private",
           "extended-unc-mixed": "\\/?/UNC/server/share/fu2r1-private",
           "device-mixed": "//./pipe/fu2r1-private", "env": "%USERPROFILE%/fu2r1-private",
           "tilde": "~/fu2r1-private"}[spelling]
    calls = []

    def lookup():
        calls.append(True)
        raise OSError("native lookup was reached")

    monkeypatch.setenv("G6_HOME", raw)
    monkeypatch.setattr(storage, "g6_home", lookup)
    reply = invoke(door, op)
    storage_refusal(reply)
    assert not calls, f"lexically nonlocal home reached g6_home: {raw!r}"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("device", ["NUL", "CON.txt", "COM1.log"])
def test_drive_home_device_name_never_reaches_resolve(listed, monkeypatch, door, op, device):
    """Native resolution of reserved DOS device names is prevented, not performed."""
    raw = str(listed / device)
    assert Path(raw).is_reserved(), "probe must name a Windows reserved device"
    calls = []
    resolve = Path.resolve

    def guarded(path, *args, **kwargs):
        if str(path).casefold() == raw.casefold():
            calls.append(str(path))
            raise OSError("test prevented native device resolution")
        return resolve(path, *args, **kwargs)

    monkeypatch.setenv("G6_HOME", raw)
    monkeypatch.setattr(Path, "resolve", guarded)
    reply = invoke(door, op)
    storage_refusal(reply)
    assert not calls, f"DOS device home reached native resolver: {calls!r}"


def test_cleanup_code_inventory():
    from g6.core import refusals
    from g6.research import component
    assert refusals.LAYERS[CLEANUP] == ("person", "research")
    assert refusals.read_package(Path(component.__file__).with_name("__init__.py"))[CLEANUP] == "person"


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): marker/retry completion replaced by dead-owner crash recovery.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
def test_cancel_entering_cleanup_still_removes_scratch(listed, monkeypatch, door, abort_type):
    from g6.research import component
    function = component._ledger_file.__wrapped__
    source, start = inspect.getsourcelines(function)
    yielded = next(i for i, line in enumerate(source) if "yield scratch_path" in line)
    # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 2, F3 probe seam): repair 2 moved scratch cleanup
    # into a nested cleanup() called from the finally after the yield, so the old search for a
    # top-level "    finally:" landed on a comment line and never fired. Retarget the cancel to
    # that cleanup() call (cleanup being entered), and assert behaviour, not only the probe:
    # the probe fires, the scratch file is removed, the stream is closed exactly once and the
    # original abort is re-raised.
    finals = [i for i in range(yielded + 1, len(source)) if source[i].strip() == "finally:"]
    assert finals and source[finals[0] + 1].strip() == "cleanup()", "cleanup seam not found"
    target = start + finals[0] + 1
    abort = abort_type("cancellation entering scratch cleanup")
    fired = []
    previous = sys.gettrace()
    streams, exits = [], []
    real_fdopen = os.fdopen

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def write(self, value):
            return self.stream.write(value)

        def __exit__(self, *exc):
            exits.append(exc)
            return self.stream.__exit__(*exc)

    def opened(*args, **kwargs):
        stream = Stream(real_fdopen(*args, **kwargs))
        streams.append(stream)
        return stream

    def trace(frame, event, arg):
        if frame.f_code is function.__code__ and event == "line" and frame.f_lineno == target and not fired:
            fired.append(True)
            raise abort
        return trace

    example = invoke(door, "echa_example", {})["result"]["ledger_jsonl"]
    escaped = None
    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", opened)
        try:
            sys.settrace(trace)
            invoke(door, params={"ledger_jsonl": example})
        except BaseException as exc:
            escaped = exc
        finally:
            sys.settrace(previous)
    closed = [item.stream.closed for item in streams]
    for item in streams:
        item.stream.close()
    leftovers = list(listed.rglob("*.jsonl"))
    for path in leftovers:
        path.unlink(missing_ok=True)
    assert fired, "probe did not fire at the cleanup seam"
    assert escaped is abort, (fired, escaped)
    assert not leftovers, "cancellation entering cleanup skipped scratch removal"
    assert len(streams) == 1 and closed == [True], (len(streams), closed)
    assert len(exits) == 1, f"stream closed {len(exits)} times"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("original_type", [RuntimeError, asyncio.CancelledError])
def test_note_allocation_fault_does_not_replace_original(listed, monkeypatch, door, original_type):
    from g6.research import component
    if not hasattr(component, "_note_cleanup"):
        pytest.skip("this revision has no cleanup note allocation seam")
    original = original_type("original research error")
    diagnostic = MemoryError("diagnostic allocation failed")
    called, observed = [], []
    real_rmtree = component.shutil.rmtree  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): run-directory deletion seam.

    def reader(text):
        raise original

    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): deny the per-run directory deletion, not a flat-file unlink.
    def denied(path, *args, **kwargs):
        if component._RUN_OWNER.fullmatch(Path(path).name):
            raise PermissionError("unlink failed C:/fu2r1-private/secret")
        return real_rmtree(path, *args, **kwargs)

    def note_failed(note):
        called.append(note)
        raise diagnostic

    operation = component._RUN["echa_verify_ledger"]

    def observe(data):
        try:
            return operation(data)
        except BaseException as exc:
            observed.append(exc)
            raise

    original.add_note = note_failed
    escaped = reply = None
    with monkeypatch.context() as fault:
        fault.setattr(component, "_validate_echa_records", reader)
        fault.setitem(component._RUN, "echa_verify_ledger", observe)
        fault.setattr(component.shutil, "rmtree", denied)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): new seam.
        try:
            reply = invoke(door)
        except BaseException as exc:
            escaped = exc
    for path in listed.rglob("*.jsonl"):
        real_rmtree(path.parent)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): remove the kept run directory.
    assert called, "note fault was not reached on this revision"
    assert observed == [original], f"diagnostic fault replaced original before the door: {[type(e).__name__ for e in observed]}"
    if door == "mcp" and original_type is RuntimeError:
        assert reply and reply["warning_card"]["code"] == "G6_E_INVOKE_FAILED", reply
    else:
        assert escaped is original, f"diagnostic fault replaced original: {type(escaped).__name__}"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("spelling", ["forward", "mixed", "dot", "space", "literal-tilde", "literal-env",
                                      "case", "extended"])
def test_local_home_spellings_stay_local(listed, monkeypatch, door, op, spelling):
    """Actual local aliases/literal names, with every write inside this fixture."""
    from g6.research import component
    listed.mkdir(parents=True)
    raw = str(listed)
    if spelling == "forward":
        raw = raw.replace("\\", "/")
    elif spelling == "mixed":
        raw = raw.replace("\\home", "/home")
    elif spelling == "dot":
        raw += "."
    elif spelling == "space":
        raw += " "
    elif spelling == "literal-tilde":
        raw += "\\~"
    elif spelling == "literal-env":
        raw += "\\%USERPROFILE%"
    elif spelling == "case":
        # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 2, F7 dot/space): added accept node; an
        # ordinary case variant of a local home stays accepted with exactly one allocation.
        raw = raw.swapcase()
    elif spelling == "extended":
        # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 2, F7 dot/space): added accept node; a
        # local extended \\?\X:\ home stays accepted with exactly one allocation.
        raw = "\\\\?\\" + raw
    monkeypatch.setenv("G6_HOME", raw)
    allocations = []
    real_mkdir = Path.mkdir  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): per-run directory allocation seam.

    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): observe the per-run directory allocation instead of mkstemp.
    def allocate(path, *args, **kwargs):
        if component._RUN_OWNER.fullmatch(path.name):
            location = Path(path.parent).resolve()
            assert location.is_relative_to(listed), location
            allocations.append(location)
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", allocate)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): new seam.
    reply = invoke(door, op)
    if spelling in ("dot", "space"):
        # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 2, F7 dot/space): restated from "one allocation,
        # no storage refusal" to refusal. Windows silently strips a trailing dot or space, so the
        # folder used is not the one named (same policy as wire-learn): zero allocations, the
        # masked stable storage refusal, and nothing written under the named or stripped home.
        assert allocations == [], reply
        storage_refusal(reply)
        text = json.dumps(reply)
        assert listed.parent.name not in text and str(listed) not in text, reply
        assert not list(listed.rglob("*")), list(listed.rglob("*"))
        return
    assert len(allocations) == 1, reply
    for part in (reply, reply["result"]):
        message = str((part.get("warning_card") or {}).get("message", ""))
        assert not message.startswith("research scratch storage refused:"), reply
    assert not list(listed.rglob("*.jsonl"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", OPS)
def test_short_home_alias_stays_local(listed, monkeypatch, door, op):
    import ctypes
    from ctypes import wintypes
    listed.mkdir(parents=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    short_path = kernel32.GetShortPathNameW
    short_path.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    short_path.restype = wintypes.DWORD
    buffer = ctypes.create_unicode_buffer(32768)
    length = short_path(str(listed), buffer, len(buffer))
    assert length and length < len(buffer), ctypes.get_last_error()
    raw = buffer.value
    if raw.casefold() == str(listed).casefold():
        pytest.skip("fixture volume provides no distinct 8.3 alias")
    assert Path(raw).resolve() == listed
    monkeypatch.setenv("G6_HOME", raw)
    reply = invoke(door, op)
    for part in (reply, reply["result"]):
        message = str((part.get("warning_card") or {}).get("message", ""))
        assert not message.startswith("research scratch storage refused:"), reply
    assert (listed / "research" / "scratch").is_dir(), reply
    assert not list(listed.rglob("*.jsonl"))
