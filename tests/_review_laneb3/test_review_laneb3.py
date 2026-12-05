"""Lane B review 3: static-source decoding and base-run authority.

Only local synthetic inputs; execution seams use recorded pytest phases.
"""
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pytest

from g6.workforce import repo_tests as rt
from tests._review_laneb2.test_review_laneb2 import (
    LEGACY, LOADED_THE_CHANGE, TIER_ONE, assess, recorded,
)


@pytest.fixture
def folder():
    path = Path.cwd() / ".review" / ("probe-" + uuid4().hex)
    path.mkdir(parents=True)
    return path


@pytest.mark.parametrize("encoding", ["utf-8", "latin-1"], ids=["control_utf8", "latin1"])
def test_valid_python_encoding_keeps_transitive_static_imports(folder, monkeypatch, encoding):
    files = {
        "calc.py": b"VALUE = 1\n",
        "api.py": (f"# coding: {encoding}\nimport calc\ncaf\u00e9 = calc.VALUE\n").encode(encoding),
        "tests/test_api.py": b"from api import caf\xc3\xa9\n\ndef test_value():\n    assert caf\xc3\xa9 == 1\n",
    }
    for rel, raw in files.items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        compile(raw, str(path), "exec")  # Python accepts every input, including the source cookie.
    listing = b"\0".join(rel.encode() for rel in files) + b"\0"
    monkeypatch.setattr(rt, "_git", lambda repo, *args, **kw: b"" if "--others" in args else listing)
    change = rt.Change(folder, "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    selected, more = rt.derive_tests(change)
    assert selected.completed is True and selected.not_read == {} and more == 0
    assert "tests/test_api.py" in selected, (list(selected), selected.completed, selected.not_read)
    assert selected.reasons["tests/test_api.py"] == [{"rule": "imports", "distance": 2}]


@pytest.mark.parametrize("loading", ["own", "foreign", "incomplete"],
                         ids=["control_established_failure", "foreign_failure", "loading_unknown_failure"])
def test_base_failure_must_be_of_the_base_code(folder, monkeypatch, loading):
    inventory = dict(LOADED_THE_CHANGE)
    if loading == "foreign":
        inventory.update(loaded_inside={}, loaded_outside={"calc": "C:/installed/calc.py"})
    elif loading == "incomplete":
        inventory.update(loaded_inside={}, loaded_complete=False)
    baseline = recorded([], [LEGACY + "::test_add"], **inventory)
    established = rt.established(baseline, sources=("calc.py",))
    assert established.of() == ("failed" if loading == "own" else "unknown")

    @contextmanager
    def copy(repo, **kw):
        yield folder

    @contextmanager
    def restore(*args, **kw):
        yield

    calls = []
    monkeypatch.setattr(rt, "repository_copy", copy)
    monkeypatch.setattr(rt, "_base_revision", restore)
    monkeypatch.setattr(rt, "interpreter", lambda repo: "recorded-python")
    monkeypatch.setattr(rt, "_run", lambda *args, **kw: calls.append(args[1]) or baseline)
    change = rt.Change(folder, "HEAD", "a" * 40, "a" * 40, ("calc.py",),
                       {LEGACY: "import calc\n"}, {}, ("calc.py",), ())
    replay = rt.run_before(change, timeout_s=3, require_isolation=True)[LEGACY]
    assert calls == [[LEGACY]] and replay["baseline"] == "failed"
    got, _ = assess(monkeypatch, tier_one=TIER_ONE,
                    derived={LEGACY: recorded([], [LEGACY + "::test_add"], **LOADED_THE_CHANGE)},
                    replay={LEGACY: replay})
    codes = {r["code"] for r in got["reasons"]}
    if loading == "own":
        assert got["outcome"] == "supported_within_scope"
        assert any("did not pass at the base commit either" in s for s in got["unknowns"])
    else:
        suppressed = [s for s in got["unknowns"] if "did not pass at the base commit either" in s]
        assert "derived_test_not_compared" in codes, (established.withheld, got["outcome"], codes, suppressed)

@pytest.mark.parametrize("oversized", [False, True], ids=["control_no_reach", "oversized_reaching_test"])
def test_empty_bundle_selection_keeps_read_omissions(folder, monkeypatch, oversized):
    from g6.bundles import agent_change

    text = ("import calc\n\ndef test_value():\n    assert calc.VALUE == 1\n" + "#" * 1_000_001
            if oversized else "def test_other(): pass\n")
    files = {"calc.py": "VALUE = 1\n", "test_large.py": text}
    for rel, content in files.items():
        (folder / rel).write_text(content, encoding="utf-8")
    listing = b"calc.py\0test_large.py\0"
    monkeypatch.setattr(rt, "_git", lambda repo, *args, **kw: b"" if "--others" in args else listing)
    change = rt.Change(folder, "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    monkeypatch.setattr(rt, "checked_repo", lambda *a: folder)
    monkeypatch.setattr(rt, "change", lambda *a: change)
    selected, more = rt.derive_tests(change)
    assert selected == [] and selected.completed and more == 0
    if oversized:
        assert selected.not_read == {"test_large.py": "exceeds 1000000 bytes; not read"}
        assert "calc" in text and "import calc" in text
    else:
        assert selected.not_read == {}
    out = agent_change.run({"repo": str(folder), "task": "preserve VALUE", "answer": "changed calc"})
    if oversized:
        words = str(out)
        assert "test_large.py: exceeds 1000000 bytes; not read" in words, words
        assert "No test touches this change" not in out.summary
    else:
        assert out.code == "G6_E_NO_TESTS"


