# SPDX-License-Identifier: Apache-2.0
"""example.v1 and differential.v1 bound to methods: a classmethod or staticmethod through its class, an ordinary method
on a fresh receiver built for each call from JSON arguments; refusals where G6 cannot build a receiver safely."""
import ast
import types
from types import SimpleNamespace

import pytest

from g6.harness import behaviour_runner, verification_templates as vt
from g6.workforce import repo_tests


BAR = '''class Bar:
    def __init__(self, length, *, start=0):
        self.length = length
        self.pos = start

    def update(self, n):
        self.pos += n
        return self.pos

    @classmethod
    def sized(cls, n):
        return n * 2

    @staticmethod
    def clamp(n):
        if n > 10:
            return 10
        return n
'''


@pytest.fixture
def trees(tmp_path):
    def make(base, patch):
        change = SimpleNamespace(files=(), base_commit="a" * 40, repo=tmp_path)
        return vt.Tree(tmp_path, change, frozenset(patch), frozenset(base),
                       {(p, side): text for side, files in ((vt.BASE, base), (vt.PATCH, patch))
                        for p, text in files.items()}), change
    return make


REFUSED = {
    "property": ("class Bar:\n    @property\n    def size(self):\n        return 1\n", "Bar.size", "property"),
    "decorated": ("def deco(f):\n    return f\n\nclass Bar:\n    @deco\n    def size(self, n):\n        return n\n",
                  "Bar.size", "decorated method"),
    "dataclass": ("import dataclasses\n\n@dataclasses.dataclass\nclass Bar:\n    n: int = 0\n\n"
                  "    def size(self, n):\n        return n\n", "Bar.size", "decorated class"),
    "metaclass": ("class Meta(type):\n    pass\n\nclass Bar(metaclass=Meta):\n    def size(self, n):\n        return n\n",
                  "Bar.size", "metaclass"),
    "nested": ("class Outer:\n    class Bar:\n        def size(self, n):\n            return n\n",
               "Outer.Bar.size", "nested class"),
    "alias": ("class Bar:\n    def size(self, n):\n        return n\n\nAlias = Bar\n", "Alias.size", "class statement"),
    "member alias": ("class Bar:\n    def size(self, n):\n        return n\n    other = size\n", "Bar.other",
                     "not a def"),
    "inherited": ("class Base:\n    def size(self, n):\n        return n\n\nclass Bar(Base):\n    pass\n", "Bar.size",
                  "no method size"),
    "async": ("class Bar:\n    async def size(self, n):\n        return n\n", "Bar.size", "asynchronous"),
    "no receiver parameter": ("class Bar:\n    def size():\n        return 1\n", "Bar.size", "receiver"),
}


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_unsafe_or_unreadable_members_are_refused_with_the_reason(trees, case):
    source, name, reason = REFUSED[case]
    tree, _ = trees({"m.py": source}, {"m.py": source})
    with pytest.raises(vt.Inapplicable, match=reason):
        vt.resolve_callable(tree, "m." + name, vt.BASE)


RECEIVERS = {
    "inherited constructor": ("class Base:\n    def __init__(self, n):\n        self.n = n\n\nclass Bar(Base):\n"
                              "    def size(self):\n        return self.n\n", [1], "inherited constructor"),
    "own __new__": ("class Bar:\n    def __new__(cls):\n        return object.__new__(cls)\n\n    def size(self):\n"
                    "        return 1\n", [], "__new__"),
    "decorated __init__": ("def deco(f):\n    return f\n\nclass Bar:\n    @deco\n    def __init__(self):\n"
                           "        pass\n\n    def size(self):\n        return 1\n", [], "not an ordinary method"),
    "arguments __init__ does not take": ("class Bar:\n    def __init__(self, n):\n        self.n = n\n\n"
                                         "    def size(self):\n        return 1\n", [1, 2], "cannot be called"),
}


@pytest.mark.parametrize("case", sorted(RECEIVERS))
def test_receivers_g6_cannot_build_from_the_class_body_are_refused(trees, case):
    source, args, reason = RECEIVERS[case]
    tree, _ = trees({"m.py": source}, {"m.py": source})
    target = vt.resolve_callable(tree, "m.Bar.size", vt.BASE)
    with pytest.raises(vt.Inapplicable, match=reason):
        vt.receiver_data(target, vt.Call(args=args), vt.BASE)


def test_receiver_is_stated_for_an_ordinary_method_and_only_for_it(trees):
    tree, _ = trees({"bars.py": BAR}, {"bars.py": BAR})
    with pytest.raises(vt.Inapplicable, match="needs receiver"):
        vt.receiver_data(vt.resolve_callable(tree, "bars.Bar.update", vt.BASE), None, vt.BASE)
    with pytest.raises(vt.Inapplicable, match="only for an ordinary method"):
        vt.receiver_data(vt.resolve_callable(tree, "bars.Bar.clamp", vt.BASE), vt.Call(), vt.BASE)
    # Other templates keep top-level names only: their checks call what they name directly.
    with pytest.raises(vt.Inapplicable, match="no module"):
        vt.resolve(tree, "bars.Bar.update", vt.BASE)


def _git(root, *args):
    import subprocess
    subprocess.run(["git", "-C", str(root), "-c", "user.name=T", "-c", "user.email=t@example.invalid",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


def test_prepare_compiles_receiver_as_literal_data_only(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "bars.py").write_text(BAR, encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "base")
    hostile = "'); raise SystemExit(9) #\n__import__('os')"
    items = [{"id": "m1", "template": "differential.v1", "requirement_id": "R1", "intent": "preserve",
              "bindings": {"function": "bars.Bar.update", "mode": "outputs", "calls": [{"args": [3]}],
                           "receiver": {"args": [hostile]}}},
             {"id": "m2", "template": "example.v1", "requirement_id": "R1", "intent": "preserve",
              "bindings": {"function": "bars.Bar.clamp", "cases": [{"args": [3], "returns": 3}]}},
             {"id": "m3", "template": "differential.v1", "requirement_id": "R1", "intent": "preserve",
              "bindings": {"function": "bars.Bar.update", "mode": "outputs", "calls": [{"args": [3]}]}}]
    prepared = vt.prepare(root, repo_tests.change(root), vt.template_instances(items, {"R1"}))
    assert [c.id for c in prepared.checks] == ["m1", "m2"]
    refused, = prepared.activities
    assert refused["check"] == "m3" and "needs receiver" in refused["reason"]
    checks = {c.id: c for c in prepared.checks}
    _, data = behaviour_runner.bindings(checks["m1"].source)
    assert data["function"] == ["method", "bars", "Bar.update"] and data["receiver"]["args"] == [hostile]
    assert behaviour_runner.request(behaviour_runner.located(root, data))["receiver"] == {"args": [hostile],
                                                                                         "kwargs": {}}
    _, example = behaviour_runner.bindings(checks["m2"].source)
    assert example["function"] == ["staticmethod", "bars", "Bar.clamp", "bars.py"] and "receiver" not in example
    hostile_strings = [n.value for n in ast.walk(ast.parse(checks["m1"].source)) if isinstance(n, ast.Constant)]
    assert hostile in hostile_strings
    compile(checks["m1"].source, "<differential>", "exec")


def _observed(tmp_path, items, source=BAR):
    """Each prepared check's request run through the runner's own child bootstrap, as the portable example's
    reproduction runs it (a fresh isolated interpreter on the fixture's files), and its frame read by G6's reader."""
    import json
    import subprocess
    import sys

    root = tmp_path / "repo"
    root.mkdir()
    (root / "bars.py").write_text(source, encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "base")
    prepared = vt.prepare(root, repo_tests.change(root), vt.template_instances(items, {"R1"}))
    assert prepared.activities == []
    boot = tmp_path / "bootstrap.py"
    boot.write_text(behaviour_runner.BOOTSTRAP, encoding="utf-8", newline="\n")
    found = {}
    for check in prepared.checks:
        _, data = behaviour_runner.bindings(check.source)
        channel = tmp_path / (check.id + ".bin")
        channel.write_bytes(b"")
        ran = subprocess.run([sys.executable, "-I", "-S", "-B", "-X", "utf8", str(boot), str(root), str(channel),
                              json.dumps(behaviour_runner.request(behaviour_runner.located(root, data)))],
                             capture_output=True, timeout=60)
        found[check.id] = behaviour_runner.finish(ran.returncode, channel.read_bytes(), data)
    return found


def test_child_bootstrap_calls_each_method_kind_on_fresh_receivers(tmp_path):
    items = [{"id": "update", "template": "differential.v1", "requirement_id": "R1", "intent": "preserve",
              "bindings": {"function": "bars.Bar.update", "mode": "outputs", "calls": [{"args": [3]}, {"args": [3]}],
                           "receiver": {"args": [20], "kwargs": {"start": 4}}}},
             {"id": "sized", "template": "differential.v1", "requirement_id": "R1", "intent": "preserve",
              "bindings": {"function": "bars.Bar.sized", "mode": "outputs", "calls": [{"args": [2]}]}},
             {"id": "clamp", "template": "example.v1", "requirement_id": "R1", "intent": "preserve",
              "bindings": {"function": "bars.Bar.clamp", "cases": [{"args": [12], "returns": 10},
                                                                   {"args": [3], "returns": 3}]}}]
    found = _observed(tmp_path, items)
    assert [o["output"] for o in found["update"]["observations"]] == [{"returned": 7}, {"returned": 7}], found
    assert [o["output"] for o in found["sized"]["observations"]] == [{"returned": 4}], found
    assert found["clamp"]["result"] == "passed", found


def test_child_bootstrap_refuses_the_observation_when_the_receiver_cannot_be_built(tmp_path):
    source = BAR.replace("        self.length = length\n", "        raise ValueError(length)\n")
    items = [{"id": "update", "template": "differential.v1", "requirement_id": "R1", "intent": "preserve",
              "bindings": {"function": "bars.Bar.update", "mode": "outputs", "calls": [{"args": [3]}],
                           "receiver": {"args": [20]}}}]
    found = _observed(tmp_path, items, source)
    assert found["update"]["result"] == "error" and "OBSERVATION_UNAVAILABLE" in found["update"]["detail"], found


def _module(source):
    module = types.ModuleType("bars")
    exec(compile(source, "bars.py", "exec"), module.__dict__)
    return module


def test_child_binder_builds_a_fresh_receiver_for_each_call():
    module = _module(BAR)
    binder = behaviour_runner.bind_member(module, ["method", "bars", "Bar.update", "bars.py"],
                                          {"args": [20], "kwargs": {"start": 4}})
    assert [binder()(3), binder()(3)] == [7, 7]
    assert behaviour_runner.bind_member(module, ["classmethod", "bars", "Bar.sized"], None)()(2) == 4
    assert behaviour_runner.bind_member(module, ["staticmethod", "bars", "Bar.clamp"], None)()(12) == 10


@pytest.mark.parametrize("source,spec,receiver,why", [
    (BAR.replace("    @classmethod\n", ""), ["classmethod", "bars", "Bar.sized"], None, "no longer"),
    (BAR, ["method", "bars", "Bar.update"], None, "needs a receiver"),
    (BAR, ["staticmethod", "bars", "Bar.clamp"], {"args": [], "kwargs": {}}, "needs a receiver"),
    (BAR + "\nclass Meta(type):\n    pass\n\nBar = Meta('Bar', (), {'update': lambda self, n: n})\n",
     ["method", "bars", "Bar.update"], {"args": [], "kwargs": {}}, "not an ordinary class"),
    (BAR.replace("        self.length = length\n", "        self.length = length\n\n    def __new__(cls, *a, **k):\n"
                 "        return object()\n"), ["method", "bars", "Bar.update"], {"args": [1], "kwargs": {}},
     "did not build"),
])
def test_child_binder_refuses_what_g6_did_not_read(source, spec, receiver, why):
    binder = None
    with pytest.raises(RuntimeError, match=why):
        binder = behaviour_runner.bind_member(_module(source), spec, receiver)
        binder()
