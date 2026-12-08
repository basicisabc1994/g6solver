"""False repeat evidence and unknown-scope bounds through the existing MCP op."""
import json
import pytest
from g6.algorithm_design import autonomous, step
from .helpers import h, invoke

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


@pytest.fixture
def door(tmp_path, monkeypatch):
    assert PathCheck(autonomous.__file__)
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", h.ALLOW)
    monkeypatch.setattr(step, "RUNNER", h.Bench)
    h.Bench.runs = []
    return tmp_path / "repo"


def PathCheck(file):
    from pathlib import Path
    return Path(file).resolve().is_relative_to(Path.cwd() / "src")


PAIRS = [
    # A positional-only parameter does not bind this keyword: **kw receives it.
    ("posonly_keyword",
     'def double(x):\n    def inner(amount, /, **kw): return amount + kw.get("amount", 0) + 2\n    return inner(x, amount=x)\n',
     'def double(x):\n    def inner(total, /, **kw): return total + kw.get("amount", 0) + 2\n    return inner(x, total=x)\n'),
    # With no alias, import os.path binds os, not os.path.
    ("dotted_import",
     'def double(x):\n    import os.path\n    return x + 2 + hasattr(os, "path")\n',
     'def double(x):\n    import os.path as item\n    return x + 2 + hasattr(item, "path")\n'),
    # Reflective lookup observes local names, so lexical alpha equivalence is insufficient here.
    ("eval_local",
     'def double(x):\n    value = x + x\n    return eval("locals().get(\'value\', 2)") + 2\n',
     'def double(x):\n    total = x + x\n    return eval("locals().get(\'value\', 2)") + 2\n'),
]


@pytest.mark.parametrize("name,first,second", PAIRS, ids=[p[0] for p in PAIRS])
def test_observably_distinct_candidate_is_not_refused_as_repeat(door, name, first, second):
    values = []
    for source in (first, second):
        scope = {}
        exec(compile(source, "review_owned.py", "exec"), scope)
        values.append(scope["double"](2))
    assert values[0] != values[1] and values[1] == 4, values
    initial = invoke(door, first, max_attempts=3)
    assert initial["warning_card"]["code"] == "G6_E_ALGO_COUNTEREXAMPLE", initial
    got = invoke(door, second, max_attempts=3)
    assert got["warning_card"]["code"] != "G6_E_ALGO_CANDIDATE_REPEATED", (name, values, got)
    assert h.Bench.runs == ["baseline", "candidate", "baseline", "candidate"], got
    assert got["completion_state"] != "verified", got


@pytest.mark.parametrize("source", [
    'def double(x):\n    class C: pass\n    return x + x + 2\n',
    'def double(x):\n    f = lambda **kw: x+x+2\n    return f(amount=x)\n',
    'from math import *\ndef double(x): return x+x+2\n',
    'def double(x):\n    callbacks = [(lambda: (max := 0)) for item in [x]]\n    return max([x, 3])+2\n',
    'def double(x):\n    def decorate(f): return f\n    @decorate\n    def inner(*, amount): return amount+2\n    return inner(amount=x+x)\n',
], ids=["class", "dynamic_keywords", "star_import", "comprehension_lambda", "decorator"])
def test_deliberate_unknown_still_spends_max_attempts(door, source):
    for used in (1, 2):
        got = invoke(door, source, max_attempts=2)
        assert got["warning_card"]["code"] == "G6_E_ALGO_COUNTEREXAMPLE", got
        assert got["result"]["stop"]["attempts_used"] == used
    got = invoke(door, source, max_attempts=2)
    assert got["warning_card"]["code"] == "G6_E_ALGO_REPAIR_LIMIT", got
    assert len(h.Bench.runs) == 4


@pytest.mark.parametrize("first,second", [
    ('def double(x):\n    v=x+x\n    def f():\n        nonlocal v\n        return v+2\n    return f()\n',
     'def double(a):\n    total=a+a\n    def inner():\n        nonlocal total\n        return total+2\n    return inner()\n'),
    ('def double(x):\n    match [x]:\n        case [item]: return item+item+2\n',
     'def double(value):\n    match [value]:\n        case [got]: return got+got+2\n'),
], ids=["nonlocal", "match"])
def test_resolved_alpha_repeat_is_refused(door, first, second):
    assert invoke(door, first)["warning_card"]["code"] == "G6_E_ALGO_COUNTEREXAMPLE"
    got = invoke(door, second)
    assert got["warning_card"]["code"] == "G6_E_ALGO_CANDIDATE_REPEATED", got
