"""Keep every test write in this review folder, using inherited workspace ACLs."""
import os
from pathlib import Path
import uuid

import pytest

import g6
from g6.core import host_models
from g6.harness import outcome_history as h

REPOSITORY = "a" * 64


@pytest.fixture
def tmp_path():
    path = Path(__file__).parent / "scratch" / ("case-" + uuid.uuid4().hex)
    path.mkdir(parents=True)
    return path


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    assert Path(g6.__file__).resolve().is_relative_to(Path(os.environ["REVIEW_SNAPSHOT"]).resolve())
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("G6_LEARNING", raising=False)
    monkeypatch.setattr(h, "learning_reason", lambda **kw: "")
    monkeypatch.setattr(h, "repository_id", lambda root: REPOSITORY)
    monkeypatch.setattr(host_models, "find_program", lambda name: None)
