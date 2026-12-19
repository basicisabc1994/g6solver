"""Prove production is loaded from the archived snapshot, and surface sandbox denials."""
from pathlib import Path
import os
import sys

import pytest


def pytest_sessionstart(session):
    import g6

    snapshot = os.environ.get("RV3_SNAPSHOT")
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
