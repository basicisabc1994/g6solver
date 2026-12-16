"""Ordinary in-folder temp fixtures avoid Python 3.12 private-temp ACLs."""
from pathlib import Path
import os
import uuid
import sys
import pytest


@pytest.fixture(scope="session")
def tmp_path_factory():
    class Factory:
        def mktemp(self, name, numbered=True):
            folder = Path(os.environ["TEMP"]) / (name + "-" + uuid.uuid4().hex[:6])
            folder.mkdir(parents=True)
            return folder

        def getbasetemp(self):
            return Path(os.environ["TEMP"])

    return Factory()


@pytest.fixture
def tmp_path(tmp_path_factory, request):
    return tmp_path_factory.mktemp(request.node.name[:24])


@pytest.fixture(autouse=True)
def sandbox_diagnostics():
    """Report swallowed sandbox refusals without replacing any production path."""
    permissions, frame_errors = [], []

    def trace(frame, event, arg):
        if event == "exception":
            if isinstance(arg[1], PermissionError) and len(permissions) < 3:
                permissions.append(f"{frame.f_code.co_filename}:{frame.f_lineno}: {arg[1]}")
            if frame.f_code.co_filename.endswith(("session_frame.py", "record.py")) and len(frame_errors) < 8:
                frame_errors.append(f"{frame.f_code.co_filename}:{frame.f_lineno}: {arg[1]!r}")
        return trace

    sys.settrace(trace)
    yield
    sys.settrace(None)
    for item in permissions:
        print("SANDBOX:", item)
    for item in frame_errors:
        print("FRAME DIAGNOSTIC:", item)
