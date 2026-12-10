# SPDX-License-Identifier: Apache-2.0
"""Step 5: Windows spellings cannot bypass the existing workforce doors."""
import builtins
import ctypes
import os
from pathlib import Path

import pytest

from g6.workforce import api, bench, calls, coding

CHANGED = "G6_E_WORKFORCE_PROBE_CONTENT_CHANGED"
OUTSIDE = "G6_E_INPUT_VALIDATION"
NODE = "tests/test_policy.py::test_accepts"


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "workforce"
    monkeypatch.setitem(bench._BOUND_ROOTS, "fixture", root)
    repo = root / bench.REPOS / "fixture" / "project"
    (repo / "tests").mkdir(parents=True)
    (repo / "policy.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "tests/test_policy.py").write_text("def test_accepts():\n    assert True\n", encoding="utf-8")
    return repo


def _door(**params):
    return calls._registry_invoke("workforce", "run_tests", {"repo": "project", "tests": [NODE], **params},
                                  venture="fixture")


@pytest.mark.parametrize(("name", "code"), [
    ("x\\..\\conftest.py", OUTSIDE), ("tests\\conftest.py", CHANGED),
    ("conftest.py.", CHANGED), ("conftest.py ", CHANGED),
    ("pkg./policy.py", CHANGED), ("//server/share/policy.py", OUTSIDE),
])
def test_patch_spelling_refused_before_any_write_or_runner(project, monkeypatch, name, code):
    monkeypatch.setattr(bench.shutil, "copytree", lambda *a, **kw: pytest.fail("patch gate started copying"))
    monkeypatch.setattr(bench, "_write", lambda *a: pytest.fail("patch gate reached a copy write"))
    monkeypatch.setattr(bench.truth, "run_isolated", lambda *a: pytest.fail("patch gate started a runner"))
    reply = _door(files={"policy.py": "VALUE = 2\n", name: "HOOK = True\n"})
    assert reply["ok"] is False and reply["error"].startswith(code + ":"), reply
    assert (project / "policy.py").read_text(encoding="utf-8") == "VALUE = 1\n"


ALIAS_NODES = ("tests\\test_policy.py::test_accepts", "tests/test_policy.py.::test_accepts",
               "tests/test_policy.py ::test_accepts")


# LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-1): alias rows expect G6_E_INPUT_VALIDATION.
# The ALIAS_NODES rows keep their old code only so their node ids stay stable; the test expects
# G6_E_INPUT_VALIDATION with an error text that names the alias rule.
@pytest.mark.parametrize(("node", "code"), [
    ("..\\outside\\test_out.py::test_out", OUTSIDE), ("C:/outside/test_out.py::test_out", OUTSIDE),
    ("tests\\test_policy.py::test_accepts", CHANGED), ("tests/test_policy.py.::test_accepts", CHANGED),
    ("tests/test_policy.py ::test_accepts", CHANGED), ("\\\\server\\share\\test.py::test_out", OUTSIDE),
])
def test_node_spelling_refused_before_any_write_or_runner(project, monkeypatch, node, code):
    monkeypatch.setattr(bench.shutil, "copytree", lambda *a, **kw: pytest.fail("node gate started copying"))
    monkeypatch.setattr(bench, "_write", lambda *a: pytest.fail("node gate reached a copy write"))
    monkeypatch.setattr(bench.truth, "run_isolated", lambda *a: pytest.fail("node gate started a runner"))
    if node in ALIAS_NODES:
        # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-1): alias spellings are input errors.
        code = OUTSIDE
    reply = _door(tests=[node], files={"policy.py": "VALUE = 2\n"})
    assert reply["ok"] is False and reply["error"].startswith(code + ":"), reply
    if node in ALIAS_NODES:
        assert "alias" in reply["error"].lower(), reply


def _refusal(scope, name):
    with pytest.raises(ValueError) as caught:
        coding.check_submission({"permissions": {"files": [scope]}}, {"files": {name: "VALUE = 2\n"}})
    return str(caught.value)


@pytest.mark.skipif(os.name != "nt", reason="NTFS short names")
def test_short_name_alias_code_comes_from_filesystem(tmp_path):
    scope = tmp_path / "policymodule.py"
    scope.write_bytes(b"scope")
    get_short = ctypes.WinDLL("kernel32", use_last_error=True).GetShortPathNameW
    get_short.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint)
    get_short.restype = ctypes.c_uint
    buffer = ctypes.create_unicode_buffer(32768)
    assert get_short(str(scope), buffer, len(buffer)), "filesystem could not answer about short names"
    alias = Path(buffer.value).name
    if alias.lower() == scope.name.lower():
        pytest.skip("filesystem reports no 8.3 name for the scope file")
    assert os.path.samestat(scope.stat(), (tmp_path / alias).stat())
    assert _refusal(scope.name, alias).startswith(CHANGED + ":")


@pytest.mark.parametrize(("scope", "name"), [("strasse.py", "stra\u00dfe.py"), ("kelvin.py", "\u212aelvin.py")])
def test_distinct_names_get_outside_code(tmp_path, scope, name):
    (tmp_path / scope).write_bytes(b"scope")
    (tmp_path / name).write_bytes(b"outside")
    assert not os.path.samestat((tmp_path / scope).stat(), (tmp_path / name).stat())
    assert _refusal(scope, name).startswith(OUTSIDE + ":")


DEVICES = ["nul.txt", "LPT0", "aux.py", "pkg/con.py", "NUL.txt.", "pkg/AuX.py ",
           "CONIN$", "conout$.log", "COM\u00b9.py", "LPT\u00b2", "COM0", "LPT9."]


@pytest.mark.parametrize("name", DEVICES)
def test_device_patch_refused_before_probe_open_consent_or_grant(tmp_path, monkeypatch, name):
    wf = api.bind(db_dir=tmp_path / "workforce")
    granted = list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))
    real_open, real_os_open = builtins.open, os.open

    def guard(delegate):
        def opening(path, *args, **kwargs):
            if not isinstance(path, int) and Path(path).name.rstrip(" .").split(".")[0].upper() in {
                    "NUL", "LPT0", "AUX", "CON", "CONIN$", "CONOUT$", "COM\u00b9", "LPT\u00b2", "COM0", "LPT9"}:
                pytest.fail("opened a reserved device path")
            return delegate(path, *args, **kwargs)
        return opening

    monkeypatch.setattr(builtins, "open", guard(real_open))
    monkeypatch.setattr(os, "open", guard(real_os_open))
    monkeypatch.setattr(bench, "_probe_tree", lambda *a: pytest.fail("device patch reached probe"))
    with pytest.raises(ValueError, match="^" + CHANGED + ":"):
        api.allow_execution(wf, "project", lambda lines: pytest.fail("device patch reached consent"),
                            mission_id="absent", files={name: "VALUE = 2\n"})
    assert list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)) == granted


@pytest.mark.parametrize("cache", ["__pycache__", "__PYCACHE__", "__PyCache__"])
def test_committed_cache_refused_before_consent(tmp_path, monkeypatch, cache):
    from .test_wire_learn_fu_repair3 import _committed

    wf = api.bind(db_dir=tmp_path / "workforce")
    repo = api.repository_dir(wf) / "project"
    repo.mkdir(parents=True)
    _committed(repo, {"policy.py": b"VALUE = 1\n", cache + "/policy.pyc": b"unchecked bytecode"})
    with pytest.raises(ValueError, match="^" + CHANGED + ":"):
        api.allow_execution(wf, "project", lambda lines: pytest.fail("committed cache reached consent"))
    assert list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)) == []


def test_ordinary_patch_and_node_reach_runner_in_copy(project, monkeypatch):
    class Reached(Exception):
        pass

    def run(node, copy):
        assert node == NODE and project.resolve() != copy.resolve()
        assert (copy / "policy.py").read_text(encoding="utf-8") == "VALUE = 2\n"
        assert (copy / "tests/test_policy.py").is_file()
        raise Reached

    monkeypatch.setattr(bench.truth, "run_isolated", run)
    with pytest.raises(Reached):
        _door(files={"policy.py": "VALUE = 2\n"})
    assert (project / "policy.py").read_text(encoding="utf-8") == "VALUE = 1\n"
