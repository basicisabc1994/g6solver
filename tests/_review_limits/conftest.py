# SPDX-License-Identifier: Apache-2.0
"""Shared setup for the limits review tests in this folder.

Two lanes share it: import plumbing for unchanged, pre-move review acceptance tests of the Context Engine, and a
G6_HOME of its own for each revs17a (workflow record) review test, whose record switch each test sets.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

import g6._context_engine
import g6.knowledge

# ADAPTED: old private-module imports now resolve to the Context Engine package.
for name in ("_engine", "_envelope", "_registry", "_scope", "_walk", "_refresh", "_graph", "_snapshots", "_jobs"):
    module = importlib.import_module(f"g6._context_engine.{name}")
    sys.modules[f"g6.knowledge.{name}"] = module
    setattr(g6.knowledge, name, module)

sys.path.insert(0, str(Path(__file__).resolve().parent))      # revs17a_kit, beside the tests


@pytest.fixture(autouse=True)
def moved_inventory_root(request, monkeypatch):
    # ADAPTED: the source inventory follows the private modules' package move.
    if hasattr(request.module, "KNOWLEDGE"):
        monkeypatch.setattr(request.module, "KNOWLEDGE", Path(g6._context_engine.__file__).parent)


@pytest.fixture
def home(tmp_path, monkeypatch):
    # ADAPTED: bind synthetic repository folders without creating or committing git repositories.
    from g6.workforce import repo_tests
    monkeypatch.setattr(repo_tests, "checked_repo", lambda path: Path(path).resolve())
    path = tmp_path / "g6-home"
    monkeypatch.setenv("G6_HOME", str(path))
    monkeypatch.delenv("G6_WORKFLOW_RECORD", raising=False)
    monkeypatch.delenv("G6_WORKFLOW_VIEW", raising=False)
    monkeypatch.delenv("G6_FEEDBACK_QUESTION", raising=False)
    return path


@pytest.fixture
def on(home, monkeypatch):
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return home
