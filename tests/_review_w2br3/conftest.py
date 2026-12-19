"""Ordinary directories avoid Python 3.12's private-temp ACL in the Windows sandbox.

Only pytest's temporary-directory fixtures are replaced; production is untouched.
"""
from pathlib import Path
import os
import uuid
import sys
import pytest


@pytest.fixture(autouse=True)
def diagnose_sandbox_errors(request):
    errors = []
    details = []
    def trace(frame, event, arg):
        if event == "exception" and isinstance(arg[1], PermissionError) and not errors:
            errors.append(f"{frame.f_code.co_filename}:{frame.f_lineno}: {arg[1]}")
        if (event == "exception" and frame.f_code.co_filename.endswith(("session_frame.py", "record.py"))
                and len(details) < 20):
            details.append(f"{frame.f_code.co_filename}:{frame.f_lineno}: {type(arg[1]).__name__}: {arg[1]}")
        return trace
    if request.path.name == "test_review.py":
        sys.settrace(trace)
    yield
    sys.settrace(None)
    if errors:
        print("SANDBOX:", errors[0])
    for detail in details:
        print("DIAGNOSTIC:", detail)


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
