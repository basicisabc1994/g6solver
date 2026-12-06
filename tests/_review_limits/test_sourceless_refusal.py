"""G6's bytecode refusal cannot supply a confirmed outcome."""
import json
import py_compile
import subprocess
import sys

import pytest

from g6.harness import behaviour_runner as runner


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
    bootstrap = tmp_path / "bootstrap.py"
    bootstrap.write_text(runner.BOOTSTRAP, encoding="utf-8")
    child = subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(bootstrap), str(root), str(channel),
         json.dumps(runner.request(data))], capture_output=True, timeout=10)
    return runner.finish(child.returncode, channel.read_bytes(), data)


@pytest.mark.parametrize("case", [
    {"args": [], "expect": "raises", "error": ["builtin", "", "ImportError"]},
    {"args": [], "expect": "raises", "error": ["builtin", "", "Exception"]},
    {"args": [], "expect": "returns", "value": 7},
])
def test_sourceless_refusal_is_unavailable(tmp_path, case):
    got = observe(tmp_path, "def call():\n    import dependency\n    return dependency.value\n", case)
    assert got["result"] == "error", got
    assert "G6_E_OBSERVATION_UNAVAILABLE" in got["detail"]


def test_caught_sourceless_refusal_is_still_unavailable(tmp_path):
    source = ("def call():\n    try:\n        import dependency\n"
              "    except ImportError:\n        return 7\n")
    got = observe(tmp_path, source, {"args": [], "expect": "returns", "value": 7})
    assert got["result"] == "error", got
    assert "G6_E_OBSERVATION_UNAVAILABLE" in got["detail"]


@pytest.mark.parametrize("source,case", [
    ("def call():\n    raise ImportError('repository failure')\n",
     {"args": [], "expect": "raises", "error": ["builtin", "", "ImportError"]}),
    ("def call():\n    return 7\n", {"args": [], "expect": "returns", "value": 7}),
])
def test_repository_outcomes_still_match(tmp_path, source, case):
    assert observe(tmp_path, source, case)["result"] == "passed"
