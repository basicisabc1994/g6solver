"""Avoid pytest's mode-0700 temp directories, which this Windows sandbox cannot enter.

Only test temporary-path fixtures change; production storage and ACL checks are unchanged.
"""
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest


@pytest.fixture(scope="session")
def tmp_path_factory():
    root = Path(__file__).parent / ("runtime-" + uuid4().hex)
    root.mkdir()

    def mktemp(basename, numbered=True):
        found = root / (basename + "-" + uuid4().hex)
        found.mkdir()
        return found

    return SimpleNamespace(mktemp=mktemp, getbasetemp=lambda: root)


@pytest.fixture
def tmp_path(tmp_path_factory):
    return tmp_path_factory.mktemp("case")
