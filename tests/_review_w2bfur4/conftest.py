"""Use ordinary directories within each archived run, and surface sandbox denials."""
from pathlib import Path
import os
import sys
import uuid

import pytest


@pytest.fixture(scope="session")
def tmp_path_factory():
    class Factory:
        def mktemp(self, name, numbered=True):
            folder = Path(os.environ["TEMP"]) / (name[:24] + "-" + uuid.uuid4().hex[:6])
            folder.mkdir(parents=True)
            return folder

        def getbasetemp(self):
            return Path(os.environ["TEMP"])
    return Factory()


@pytest.fixture
def tmp_path(tmp_path_factory, request):
    return tmp_path_factory.mktemp(request.node.name)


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
