"""Fu3 review 1: bounded offline probes of the stop/cleanup/marker rules (rulings 1-5)."""
from __future__ import annotations

import asyncio
import inspect
import json
import os
from pathlib import Path
import sys
import tempfile
import uuid

import pytest

ABORTS = [asyncio.CancelledError, KeyboardInterrupt, SystemExit, GeneratorExit]
CLEANUP = "G6_E_RESEARCH_CLEANUP_FAILED"
LEDGER = '{"kind":"probe","body":{}}\n'


@pytest.fixture(autouse=True)
def safety(monkeypatch, tmp_path):
    import g6
    from g6.core import llm
    assert Path(g6.__file__).resolve().is_relative_to(Path.cwd() / "src")
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    yield
    from g6.research import component
    for token, (path, _, _) in list(component._PENDING_RESEARCH.items()):
        if Path(tmp_path) in path.parents:
            component._PENDING_RESEARCH.pop(token, None)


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
    params = {"ledger_jsonl": LEDGER} if params is None else params
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def card(reply):
    result = reply.get("result") or {}
    return result.get("completion_state"), (result.get("warning_card") or {}).get("code")


def markers(home):
    found = {}
    for marker in (home / "research" / "pending-cleanup").glob("*.pending"):
        try:
            found[marker.name] = json.loads(marker.read_text(encoding="utf-8")).get("scratch")
        except ValueError:
            found[marker.name] = None
    return found


def line_of(code_object, needle):
    source, start = inspect.getsourcelines(code_object)
    return start + next(i for i, line in enumerate(source) if needle in line)


def traced(trace, action):
    previous = sys.gettrace()
    escaped = reply = None
    try:
        sys.settrace(trace)
        reply = action()
    except BaseException as failure:
        escaped = failure
    finally:
        sys.settrace(previous)
    return escaped, reply


# (c) Ruling 4: the descriptor is guarded from os.open, not from the assignment of mkstemp's result.
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): marker/retry completion replaced by dead-owner crash recovery.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("boundary", ["inner-after-open", "mkstemp-return"])
def test_stop_after_os_open_leaks_no_descriptor_or_unmarked_scratch(listed, monkeypatch, door, abort_type, boundary):
    real_open = os.open
    opened = []
    abort = abort_type("stop after os.open")
    fired = []
    inner = tempfile._mkstemp_inner
    after_open = line_of(inner, "return fd, file")

    def recording_open(path, *args, **kwargs):
        fd = real_open(path, *args, **kwargs)
        if Path(path).parent.name == "scratch" and str(path).endswith(".jsonl"):
            opened.append((fd, Path(path)))
        return fd

    def trace(frame, event, arg):
        if fired or not opened:
            return trace
        if (boundary == "inner-after-open" and event == "line" and frame.f_code is inner.__code__
                and frame.f_lineno == after_open):
            fired.append(True)
            raise abort
        if (boundary == "mkstemp-return" and event == "return" and frame.f_code is tempfile.mkstemp.__code__
                and arg is not None):
            fired.append(True)
            del arg
            raise abort
        return trace

    with monkeypatch.context() as fault:
        fault.setattr(os, "open", recording_open)
        escaped, reply = traced(trace, lambda: invoke(door))
    live = []
    for fd, _ in opened:
        try:
            os.fstat(fd)
        except OSError:
            continue
        live.append(fd)
        os.close(fd)
    leftovers = [path for _, path in opened if path.exists()]
    recorded = set(markers(listed).values())
    unrecorded = [path.name for path in leftovers if path.name not in recorded]
    for path in leftovers:
        path.unlink()
    assert fired and escaped is abort, (fired, escaped, reply)
    assert live == [], f"descriptor allocated by os.open leaked: live={live}"
    assert unrecorded == [], f"scratch left with no pending-cleanup marker: {unrecorded}"


# (b) Ruling 3: an empty marker never lingers, and the next call or doctor completes cleanup.
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (b): live/unknown/malformed owners are left alone and never block research.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("completer", ["python", "mcp", "doctor"])
@pytest.mark.parametrize("origin", ["empty-file", "writer-interrupted"])
def test_empty_marker_never_lingers_or_blocks_research(listed, monkeypatch, completer, origin):
    from g6.research import component
    pending = listed / "research" / "pending-cleanup"
    scratch = listed / "research" / "scratch"
    unlink = Path.unlink
    if origin == "empty-file":
        # What a process killed after open("w") and before json.dump leaves behind.
        pending.mkdir(parents=True)
        (pending / (uuid.uuid4().hex + ".pending")).write_bytes(b"")
    else:
        real_dump = component.json.dump

        def refused(path, *args, **kwargs):
            if path.parent == scratch and path.suffix == ".jsonl":
                raise PermissionError("scratch deletion refused")
            return unlink(path, *args, **kwargs)

        def interrupted_dump(obj, handle, *args, **kwargs):
            if str(getattr(handle, "name", "")).endswith(".pending"):
                raise SystemExit("stop while recording the marker")
            return real_dump(obj, handle, *args, **kwargs)

        with monkeypatch.context() as fault:
            fault.setattr(Path, "unlink", refused)
            fault.setattr(component.json, "dump", interrupted_dump)
            with pytest.raises(SystemExit):
                invoke("python")
        # The stop ends the process: its in-memory journal is gone, the file remains.
        for token, (path, _, _) in list(component._PENDING_RESEARCH.items()):
            if path.parent == scratch:
                component._PENDING_RESEARCH.pop(token)
    empty = [m.name for m in pending.glob("*.pending") if m.stat().st_size == 0]
    assert empty, "precondition: an empty marker exists"
    if completer == "doctor":
        from g6.cli.doctor import _research_cleanup
        check = _research_cleanup()
        outcome = (check.status, check.detail if hasattr(check, "detail") else str(check))
        blocked = check.status == "fail"
    else:
        reply = invoke(completer)
        outcome = card(reply)
        blocked = outcome == ("blocked-escalated", CLEANUP)
    lingering = [m.name for m in pending.glob("*.pending") if m.stat().st_size == 0]
    for path in scratch.glob("*.jsonl"):
        unlink(path)
    for path in pending.glob("*.pending"):
        unlink(path)
    assert not blocked, f"an empty marker blocks research: {outcome}"
    assert lingering == [], f"empty marker lingered after the next completer: {lingering}"


# (c) Descriptor reuse after close: fdopen's own error path closes the fd; the number is reused.
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired as moot: per-run dir plus process exit; never close by number.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", [*ABORTS, OSError])
def test_reused_descriptor_number_is_never_closed(listed, monkeypatch, tmp_path, door, abort_type):
    fdopen = os.fdopen
    abort = abort_type("fdopen failed after closing what it opened")
    numbers, foreign = [], []
    target = tmp_path / "foreign.txt"

    def failing_fdopen(fd, *args, **kwargs):
        stream = fdopen(fd, *args, **kwargs)
        stream.close()  # io.open closes the raw file on its own error path.
        numbers.append(fd)
        # Another thread opens a file and the CRT hands out the lowest free number.
        foreign.append(os.open(str(target), os.O_RDWR | os.O_CREAT))
        raise abort

    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", failing_fdopen)
        try:
            reply = invoke(door)
            escaped = None
        except BaseException as failure:
            escaped, reply = failure, None
    if not foreign or foreign[0] != numbers[0]:
        for fd in foreign:
            os.close(fd)
        pytest.skip("descriptor number was not reused in this environment")
    try:
        identity = os.fstat(foreign[0])
        alive = (identity.st_ino == os.stat(target).st_ino)
    except OSError:
        alive = False
    else:
        os.close(foreign[0])
    for path in (listed / "research" / "scratch").glob("*.jsonl"):
        path.unlink()
    if abort_type is not OSError:
        assert escaped is abort, (escaped, reply)
    assert alive, "cleanup closed a descriptor number another owner had reused"


# (d)/(a) The stream-close step is bounded to three physical attempts per call.
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): marker/retry completion replaced by dead-owner crash recovery.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
def test_stop_between_close_attempts_keeps_three_attempt_bound(listed, monkeypatch, door, abort_type):
    from g6.research import component
    fdopen = os.fdopen
    streams, closes = [], []
    abort = abort_type("stop between close attempts")
    code = component._StreamExit.__exit__.__code__
    between = line_of(component._StreamExit.__exit__, "self._failed_close = True")
    fired = []

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self

        def write(self, text):
            return self.raw.write(text)

        def __exit__(self, *exc):
            return None  # the owner's separate physical close step does the closing

        def close(self):
            closes.append(True)
            raise OSError("persistent physical close failure")

    def opened(*args, **kwargs):
        stream = Stream(fdopen(*args, **kwargs))
        streams.append(stream)
        return stream

    def trace(frame, event, arg):
        if not fired and event == "line" and frame.f_code is code and frame.f_lineno == between:
            fired.append(True)
            raise abort
        return trace

    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", opened)
        escaped, reply = traced(trace, lambda: invoke(door))
    for stream in streams:
        stream.raw.close()
    for path in (listed / "research" / "scratch").glob("*.jsonl"):
        path.unlink()
    for path in (listed / "research" / "pending-cleanup").glob("*.pending"):
        path.unlink()
    assert fired and escaped is abort, (fired, escaped, reply)
    assert len(closes) <= 3, f"physical close attempted {len(closes)} times in one call (bound 3)"


# (a)/(b) A stop at the marker step's entry: the scratch that remains must still be recorded durably.
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): marker/retry completion replaced by dead-owner crash recovery.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("primary", ["none", "write-stop"])
@pytest.mark.parametrize("boundary", ["finally-path", "finally-close-pending", "keep-pending-folder"])
def test_stop_at_marker_step_entry_leaves_no_unrecorded_scratch(listed, monkeypatch, door, abort_type,
                                                                primary, boundary):
    from g6.research import component
    scratch = listed / "research" / "scratch"
    unlink, fdopen = Path.unlink, os.fdopen
    ledger_code = component._ledger_file.__wrapped__.__code__
    keep_code = component._keep_pending.__code__
    where = {
        "finally-path": (ledger_code, line_of(component._ledger_file.__wrapped__,
                                              "path = scratch_path if scratch_path is not None")),
        "finally-close-pending": (ledger_code, line_of(component._ledger_file.__wrapped__,
                                                       "close_pending = _close_pending(raw_close, owner)")),
        "keep-pending-folder": (keep_code, line_of(component._keep_pending, "pending = _pending_folder(folder)")),
    }[boundary]
    first = abort_type("first stop")
    second = SystemExit("second stop") if primary == "write-stop" else first
    streams, fired = [], []

    class Stream:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self

        def write(self, text):
            raise first

        def __exit__(self, *exc):
            return self.raw.__exit__(*exc)

        def close(self):
            return self.raw.close()

    def opened(*args, **kwargs):
        stream = fdopen(*args, **kwargs)
        if primary == "write-stop":
            stream = Stream(stream)
        streams.append(stream)
        return stream

    def refused(path, *args, **kwargs):
        if path.parent == scratch and path.suffix == ".jsonl":
            raise PermissionError("scratch deletion refused")
        return unlink(path, *args, **kwargs)

    def trace(frame, event, arg):
        if not fired and event == "line" and frame.f_code is where[0] and frame.f_lineno == where[1]:
            fired.append(True)
            raise second
        return trace

    with monkeypatch.context() as fault:
        fault.setattr(os, "fdopen", opened)
        fault.setattr(Path, "unlink", refused)
        escaped, reply = traced(trace, lambda: invoke(door))
    leftovers = sorted(path.name for path in scratch.glob("*.jsonl"))
    recorded = set(markers(listed).values())
    for stream in streams:
        raw = getattr(stream, "raw", stream)
        raw.close()
    for path in scratch.glob("*.jsonl"):
        unlink(path)
    for path in (listed / "research" / "pending-cleanup").glob("*.pending"):
        unlink(path)
    assert fired and escaped is first, (fired, escaped, reply)
    assert leftovers, "precondition: the refused scratch remains"
    unrecorded = [name for name in leftovers if name not in recorded]
    assert unrecorded == [], f"scratch remains with no durable pending-cleanup marker: {unrecorded}"


# Availability: another live G6 process's pending marker must not disable research here.
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (b): live/unknown/malformed owners are left alone and never block research.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["help", "echa_verify_ledger"])
def test_foreign_live_owner_marker_does_not_disable_research(listed, door, op):
    pending = listed / "research" / "pending-cleanup"
    scratch = listed / "research" / "scratch"
    pending.mkdir(parents=True)
    scratch.mkdir(parents=True)
    token = uuid.uuid4().hex
    (scratch / "tmpforeign.jsonl").write_text(LEDGER, encoding="utf-8")
    owner = os.getppid()
    assert owner != os.getpid()
    record = {"version": 1, "owner": {"pid": owner, "instance": "f" * 32, "token": token, "kind": "raw",
                                      "fd": None}, "scratch": "tmpforeign.jsonl"}
    (pending / (token + ".pending")).write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
    reply = invoke(door, op, {} if op == "help" else None)
    outcome = card(reply)
    assert outcome[1] != CLEANUP, f"a live foreign owner's marker refuses {op} in this process: {outcome}"


# (b) Two processes completing the same marker: the loser must not report a failure.
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): marker/retry completion replaced by dead-owner crash recovery.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
def test_marker_completed_concurrently_is_not_a_failure(listed, monkeypatch, door):
    from g6.core import storage
    pending = listed / "research" / "pending-cleanup"
    scratch = listed / "research" / "scratch"
    pending.mkdir(parents=True)
    scratch.mkdir(parents=True)
    token = uuid.uuid4().hex
    (scratch / "tmpdead.jsonl").write_text(LEDGER, encoding="utf-8")
    record = {"version": 1, "owner": {"pid": 2 ** 32 - 4, "instance": "e" * 32, "token": token, "kind": "raw",
                                      "fd": None}, "scratch": "tmpdead.jsonl"}
    marker = pending / (token + ".pending")
    marker.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
    real = storage.plain_file
    raced = []

    def other_process_first(path):
        if Path(path) == marker and not raced:
            raced.append(True)
            (scratch / "tmpdead.jsonl").unlink()
            marker.unlink()
        return real(path)

    with monkeypatch.context() as fault:
        fault.setattr(storage, "plain_file", other_process_first)
        reply = invoke(door)
    assert raced
    outcome = card(reply)
    assert outcome[1] != CLEANUP, f"a marker another process completed refuses this call: {outcome}"
