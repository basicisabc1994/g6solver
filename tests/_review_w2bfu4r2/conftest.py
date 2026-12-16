"""Prove production is loaded from the archived snapshot, surface sandbox denials, and share helpers."""
from pathlib import Path
import os
import sys
from types import SimpleNamespace

import pytest

H = "a" * 64
REFUSED = "question_recovery_refused"
UNKNOWN = "question_recovery_unknown"
OLD = b'{ "used": 1, "extra": [7] }\n'


def pytest_sessionstart(session):
    import g6

    snapshot = os.environ.get("RVF4_SNAPSHOT")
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


@pytest.fixture
def attributed(sink):  # noqa: F811 - sink comes from the importing test module
    boundary, rows = sink
    boundary.record = SimpleNamespace(project="b" * 64, events=lambda task=None: [])
    boundary.run = "c" * 64
    boundary.phase = "repair"
    boundary.invocation_id = None
    return boundary, rows


def send(boundary, folder):
    from g6.harness import question_transport as qt

    return qt.dispatch(boundary, folder, "inert", candidate_event=H, pre_checkpoint_sha256=H)


def evidence(folder):
    from g6.harness import question_transport as qt

    return {p.name: p.read_bytes() for p in Path(folder).iterdir() if p.name.startswith(qt.SLOTS)}


def spent(folder, rows):
    from g6.harness import completion_loop as loop, control

    return dict(used=control._load(folder).get("used", 0), repairs=loop._load(folder).get("check_repairs", 0),
                decisions=[(r.data.get("action"), r.data.get("extra_continuations"))
                           for r in rows if r.kind == "control_decision"])
