"""Prove production is loaded from the archived snapshot, surface sandbox denials, and share helpers."""
from pathlib import Path
import os
import sys

import pytest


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

    previous = sys.gettrace()
    sys.settrace(trace)
    yield
    sys.settrace(previous)
    for item in permissions:
        print("SANDBOX:", item)


@pytest.fixture(autouse=True)
def unmount():
    yield
    from g6.harness import question_transport as qt

    qt.mount(None)
