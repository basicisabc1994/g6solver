"""Prove production is loaded from the archived snapshot, surface sandbox denials, and share helpers."""
from pathlib import Path
import json
import os
import sys
import threading

import pytest

H = "a" * 64
REFUSED = "question_recovery_refused"
OLD = b'{ "used": 1, "extra": [7] }\n'


def pytest_sessionstart(session):
    import g6

    snapshot = os.environ.get("RV4_SNAPSHOT")
    if snapshot:
        assert Path(g6.__file__).resolve().is_relative_to(Path(snapshot).resolve()), g6.__file__


@pytest.fixture(autouse=True)
def sandbox_diagnostics():
    permissions = []

    def trace(frame, event, arg):
        if event == "exception" and isinstance(arg[1], PermissionError) and len(permissions) < 5:
            permissions.append(f"{frame.f_code.co_filename}:{frame.f_lineno}: {arg[1]}")
        return trace

    sys.settrace(trace)
    yield
    sys.settrace(None)
    for item in permissions:
        print("SANDBOX:", item)


@pytest.fixture(autouse=True)
def unmount():
    yield
    from g6.harness import question_transport as qt

    qt.mount(None)


def send(boundary, folder):
    from g6.harness import question_transport as qt

    return qt.dispatch(boundary, folder, "inert", candidate_event=H, pre_checkpoint_sha256=H)


def evidence(folder):
    from g6.harness import question_transport as qt

    return {p.name: p.read_bytes() for p in Path(folder).iterdir() if p.name.startswith(qt.SLOTS)}


def suspended(folder, boundary, monkeypatch):
    """A real failed start whose owned intent is retained (recovery suspended), as the repair-3 tests build it."""
    from g6.harness import question_transport as qt

    (Path(folder) / qt.SLOTS).write_bytes(OLD)
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
        fault.setattr(qt, "_recover_start", lambda path: None)
        assert send(boundary, folder).status == "unavailable"
    qt._START_BOUNDARIES.pop(Path(folder) / qt.SLOTS, None)
    return Path(folder) / (qt.SLOTS + ".intent")


def malformed(folder, boundary, monkeypatch):
    path = suspended(folder, boundary, monkeypatch)
    intent = json.loads(path.read_bytes())
    intent["owner"] = None
    path.write_bytes(json.dumps(intent).encode())
    return path
