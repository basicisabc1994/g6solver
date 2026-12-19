"""Review candidates, not reproduced: the sandbox stopped pytest before test setup.

These exercise the same child bootstrap/finish seam as the committed honesty lane.
No host, model, network, or real repository is needed.
"""
import json
import py_compile
import subprocess
import sys

import pytest

from g6.harness import behaviour_runner as runner


RETURNS = {"args": [], "expect": "returns", "value": 7}
RAISES = {"args": [], "expect": "raises", "error": ["builtin", "", "ImportError"]}
MARKER = (
    "import importlib.machinery\n"
    "importlib.machinery.SourcelessFileLoader.get_code.__globals__"
    "['observation_unavailable'] = "
)


def observe(tmp_path, source, case):
    root = tmp_path / "copy"
    root.mkdir()
    (root / "entry.py").write_text(source, encoding="utf-8")
    dependency = root / "dependency.py"
    dependency.write_text("value = 7\n", encoding="utf-8")
    py_compile.compile(str(dependency), cfile=str(root / "dependency.pyc"), doraise=True)
    dependency.unlink()
    data = {"function": ["module", "entry", "call", "entry.py"], "cases": [case]}
    channel = tmp_path / "channel"
    channel.write_bytes(b"")
    boot = tmp_path / "bootstrap.py"
    boot.write_text(runner.BOOTSTRAP, encoding="utf-8")
    child = subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(boot), str(root), str(channel),
         json.dumps(runner.request(data))], capture_output=True, timeout=10)
    raw = channel.read_bytes()
    return runner.finish(child.returncode, raw, data), raw


@pytest.mark.parametrize("tail,case", [
    ("return 7", RETURNS),
    ("raise", RAISES),
    ("return 8", RETURNS),
], ids=["refusal-as-pass", "refusal-as-expected-ImportError", "refusal-as-failure"])
def test_caught_refusal_cannot_be_cleared_by_repository(tmp_path, tail, case):
    reset = (MARKER + "False\n").replace("\n", "\n        ").rstrip()
    source = ("def call():\n    try:\n        import dependency\n"
              "    except ImportError:\n        " + reset + "\n        " + tail + "\n")
    got, raw = observe(tmp_path, source, case)
    assert got["result"] == "error", got
    assert "G6_E_OBSERVATION_UNAVAILABLE" in got["detail"]
    assert raw == b"", "G6 published an observation after its own refusal"


@pytest.mark.parametrize("value,want", [(7, "passed"), (8, "failed")])
def test_repository_cannot_invent_refusal_and_erase_a_real_result(tmp_path, value, want):
    source = MARKER + "True\n\ndef call():\n    return " + str(value) + "\n"
    got, _ = observe(tmp_path, source, RETURNS)
    assert got["result"] == want, got


def test_control_caught_refusal_withholds_frame(tmp_path):
    source = "def call():\n    try:\n        import dependency\n    except ImportError:\n        return 7\n"
    got, raw = observe(tmp_path, source, RETURNS)
    assert got["result"] == "error", got
    assert raw == b""


@pytest.mark.parametrize("value,want", [(7, "passed"), (8, "failed")])
def test_control_real_results_remain_results(tmp_path, value, want):
    got, raw = observe(tmp_path, "def call():\n    return " + str(value) + "\n", RETURNS)
    assert got["result"] == want, got
    assert raw.startswith(runner.MAGIC)


def test_control_matching_refusal_text_does_not_invent_marker(tmp_path):
    source = ("def call():\n    raise ImportError('G6_E_OBSERVATION_UNAVAILABLE: "
              "sourceless bytecode is outside the execution manifest')\n")
    got, _ = observe(tmp_path, source, RAISES)
    assert got["result"] == "passed", got
