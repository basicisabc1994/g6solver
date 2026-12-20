# SPDX-License-Identifier: Apache-2.0
"""Review gates depend on missing runner context or bare local helpers only."""
import importlib.util
from pathlib import Path

import pytest


@pytest.fixture
def gate():
    spec = importlib.util.spec_from_file_location("review_gate", Path(__file__).resolve().parents[2] / "tools/review_gate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("source,files,environment,expected", [
    ("import support_x\n", ["support_x.py"], {}, "folder-local bare imports"),
    ("from .support_x import value\n", ["support_x.py"], {}, ""),
    ("import os\nroot = os.environ['REVIEW_SNAPSHOT']\n", [], {}, "review runner environment unavailable"),
    ("import os\nroot = os.environ['REVIEW_SNAPSHOT']\n", [], {"REVIEW_SNAPSHOT": "provided"}, ""),
    ("def test_product(): assert True\n", [], {}, ""),
])
def test_gate_retains_ordinary_evidence(gate, tmp_path, monkeypatch, source, files, environment, expected):
    folder = "tests/_review_w3b_fixture"
    target = tmp_path / folder
    target.mkdir(parents=True)
    (target / "test_probe.py").write_text(source, encoding="utf-8")
    for name in files:
        (target / name).write_text("value = 1\n", encoding="utf-8")
    tracked = [folder + "/" + name for name in ["test_probe.py", *files]]
    monkeypatch.setattr(gate.subprocess, "check_output", lambda *args, **kwargs: "\n".join(tracked))
    for name in gate.RUNNER_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    reason = gate.reason(tmp_path, folder)
    assert (expected in reason if expected else reason == "")
