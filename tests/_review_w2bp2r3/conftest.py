"""Ordinary worktree directories avoid pytest's Windows mode-0700 temp ACL issue."""
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import pytest

collect_ignore_glob = ["temp-*", "runtime-*", "snapshot-*"]


@pytest.fixture(scope="session")
def tmp_path_factory():
    root = Path(__file__).parent / ("temp-" + uuid4().hex)
    root.mkdir()

    def mktemp(basename, numbered=True):
        path = root / (basename + "-" + uuid4().hex)
        path.mkdir()
        return path

    return SimpleNamespace(mktemp=mktemp, getbasetemp=lambda: root)


@pytest.fixture
def tmp_path(tmp_path_factory):
    return tmp_path_factory.mktemp("case")
