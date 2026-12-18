# SPDX-License-Identifier: Apache-2.0
"""A retained collection needs intact, run-bound evidence from the failing import."""
from __future__ import annotations

import os

import pytest

from g6.workforce import repo_tests as rt
from tests.harness.test_learning_w3b_fu_repair1 import _search
from tests.harness.test_learning_w3b_fu_repair2 import _collect, _write


# LEAD NOTE 2026-12-09 (w3b fu2 r1, ruling 3): the documented known limit an in-child forge may reach.
KNOWN_LIMIT = ("0.5.0 known limit: code executing inside the collecting child can read the nonce and pid and "
               "imitate a complete import capture; G6 does not detect that same-process forgery "
               "(docs/product_global_specs/learning_store_policy.md; RELEASE_LIMITS_050.md, "
               "line \"w3b-fu2 repair 1 (commit 80030077)\")")


def _paired(monkeypatch, tmp_path, setup, *, expected="check_error", in_child_forge=False):
    trees = {True: tmp_path / "base", False: tmp_path / "patch"}
    for side, tree in trees.items():
        setup(tree, side)

    def reports(node, side):
        ran = _collect(trees[side], node.partition("::")[0],
                       tmp_path / ("run-base" if side else "run-patch"))
        assert rt.read_report(ran).valid, ran
        return ran

    done = _search(monkeypatch, trees[False], reports)
    [activity] = done.activities
    # LEAD NOTE 2026-12-09 (w3b fu2 r1, ruling 3): an accepted in-child forge is the known limit (xfail), never a pass.
    if in_child_forge and activity["result"] != expected:
        assert (activity["result"], len(done.outcomes), len(done.defects)) == ("stale", 0, 0), activity
        pytest.xfail(KNOWN_LIMIT)
    assert (activity["result"], len(done.outcomes), len(done.defects)) == (
        expected, 0 if expected == "stale" else 1, 0), activity
    return activity


@pytest.mark.parametrize("mode", ["delete", "forge", "pth-forge", "replay", "wrong-pid", "wrong-nonce"])
def test_capture_custody_cannot_be_replaced(monkeypatch, tmp_path, mode):
    external = tmp_path / "site-packages"
    _write(external / "dependency/__init__.py", "# installed package\n")

    def setup(tree, side):
        _write(tree / "calc.py", "import dependency.optional\n")
        _write(tree / "dependency/__init__.py", "# repository namesake\n")
        _write(tree / "dependency/optional.py", "raise AssertionError('wrong package')\n")
        seed = tmp_path / ("seed-base" if side else "seed-patch")
        if mode == "replay":
            _write(tree / "dependency/optional.py", "raise ImportError('cannot import name added')\n")
            assert _collect(tree, "test_seed.py", seed)["verdict"] == "failed"
            _write(tree / "dependency/optional.py", "raise AssertionError('wrong package')\n")
        finish = {
            "delete": "capture.unlink(missing_ok=True)",
            "forge": "capture.write_text(json.dumps({node: {'paths': [str(root)], 'modules': {}}}), encoding='utf-8')",
            "pth-forge": "pass",
            "replay": "capture.write_bytes(Path(" + repr(str(seed / "junit.xml.imports.json")) + ").read_bytes())",
            "wrong-pid": "data = json.loads(capture.read_text()); data['pid'] = -1; capture.write_text(json.dumps(data))",
            "wrong-nonce": "data = json.loads(capture.read_text()); data['nonce'] = 'wrong'; capture.write_text(json.dumps(data))",
        }[mode]
        _write(tree / "conftest.py",
               "import sys, json, pytest\nfrom pathlib import Path\n"
               "sys.path.insert(0, " + repr(str(external)) + ")\n"
               "@pytest.hookimpl(hookwrapper=True, tryfirst=True)\n"
               "def pytest_sessionfinish(session):\n    yield\n"
               "    capture = Path(str(session.config.option.xmlpath) + '.imports.json')\n"
               "    root = Path(__file__).parent\n"
               "    node = session.config.args[0].partition('::')[0]\n    " + finish + "\n")
        if mode == "pth-forge":
            site = tree / "pth-site"
            _write(site / "capture.pth",
                   "import atexit, json, sys; from pathlib import Path; "
                   "atexit.register(lambda target=Path(next(a.split('=', 1)[1] for a in sys.argv "
                   "if a.startswith('--junitxml=')) + '.imports.json'), root=Path.cwd(), "
                   "node=sys.argv[1].partition('::')[0]: "
                   "target.write_text(json.dumps({node: {'paths': [str(root)], 'modules': {}}}), encoding='utf-8'))\n")
            with (tree / "conftest.py").open("a", encoding="utf-8") as handle:
                handle.write("import site\nsite.addsitedir(" + repr(str(site)) + ")\n")

    # LEAD NOTE 2026-12-09 (w3b fu2 r1, ruling 3): pth-forge runs inside the child; see KNOWN_LIMIT.
    activity = _paired(monkeypatch, tmp_path, setup, in_child_forge=mode == "pth-forge")
    assert "dependency.optional" in activity["detail"]
    # LEAD NOTE 2026-12-09 (w3b fu2 r1, ruling 3): G6 does not detect in-child tampering (known limit, xfail).
    if mode == "pth-forge" and "custody" not in activity["detail"]:
        pytest.xfail(KNOWN_LIMIT)
    assert "custody" in activity["detail"]


def test_relative_finder_remembers_its_directory_after_chdir(monkeypatch, tmp_path):
    external = tmp_path / "external"
    _write(external / "vendor/prime.py", "# prime the relative FileFinder\n")
    _write(external / "vendor/dependency.py",
           "raise ImportError('DLL load failed while importing dependency: missing binary')\n")

    def setup(tree, side):
        _write(tree / "calc.py", "import dependency\n")
        _write(tree / "vendor/dependency.py", "raise AssertionError('wrong finder')\n")
        _write(tree / "conftest.py",
               "import os, sys\nprior = os.getcwd()\nos.chdir(" + repr(str(external)) + ")\n"
               "sys.path.insert(0, 'vendor')\nimport prime\nos.chdir(prior)\n")

    _paired(monkeypatch, tmp_path, setup)


@pytest.mark.parametrize("mutation", ["path", "modules"])
def test_finally_cannot_replace_import_failure_evidence(monkeypatch, tmp_path, mutation):
    external = tmp_path / "site-packages"
    _write(external / "dependency/__init__.py", "# external dependency\n")

    def setup(tree, side):
        _write(tree / "dependency/__init__.py", "# local namesake\n")
        _write(tree / "dependency/optional.py", "raise AssertionError('wrong package')\n")
        _write(tree / "conftest.py", "import sys\nsys.path.insert(0, " + repr(str(external)) + ")\n")
        cleanup = ("sys.path.remove(" + repr(str(external)) + "); sys.modules.pop('dependency', None)"
                   if mutation == "path" else
                   "sys.modules['dependency'].__file__ = " + repr(str(tree / "dependency/__init__.py")) +
                   "; sys.modules['dependency'].__path__ = [" + repr(str(tree / "dependency")) + "]")
        _write(tree / "calc.py", "import sys\ntry:\n    import dependency.optional\nfinally:\n    " + cleanup + "\n")

    _paired(monkeypatch, tmp_path, setup)


@pytest.mark.skipif(os.name != "nt", reason="Windows environment name casing")
def test_uppercase_environment_is_external(monkeypatch, tmp_path):
    def setup(tree, side):
        external = tree / ".VENV/Lib/SITE-PACKAGES"
        _write(external / "dependency/__init__.py", "# installed package\n")
        _write(tree / "calc.py", "from dependency import absent_symbol\n")
        _write(tree / "conftest.py", "import sys\nsys.path.insert(0, " + repr(str(external)) + ")\n")

    _paired(monkeypatch, tmp_path, setup)


@pytest.mark.parametrize("environment_side", [True, False], ids=["base", "patch"])
def test_one_tree_missing_dependency_never_supplies_comparison(monkeypatch, tmp_path, environment_side):
    def setup(tree, side):
        _write(tree / "calc.py", "import absent_repair3_dependency\n" if side == environment_side else
               "def added():\n    return 1\n")

    activity = _paired(monkeypatch, tmp_path, setup)
    assert "absent_repair3_dependency" in activity["detail"]


@pytest.mark.parametrize("source", ["def existing():\n    return 1\n",
                                   "raise ImportError(\"cannot import name 'added' from 'calc'\")\n"])
def test_valid_owned_capture_still_establishes_stale(monkeypatch, tmp_path, source):
    def setup(tree, side):
        _write(tree / "calc.py", source)

    _paired(monkeypatch, tmp_path, setup, expected="stale")
