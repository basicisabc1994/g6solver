"""Import plumbing for unchanged, pre-move review acceptance tests."""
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


@pytest.fixture(autouse=True)
def moved_inventory_root(request, monkeypatch):
    # ADAPTED: the source inventory follows the private modules' package move.
    if hasattr(request.module, "KNOWLEDGE"):
        monkeypatch.setattr(request.module, "KNOWLEDGE", Path(g6._context_engine.__file__).parent)
