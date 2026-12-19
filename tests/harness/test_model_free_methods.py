# SPDX-License-Identifier: Apache-2.0
"""Model-free probes for methods: repository literals only, one JSON receiver per probe, no model request."""
import time
from types import SimpleNamespace

import pytest

from g6.harness import verification_templates as vt
from tests.harness.test_template_methods import BAR


@pytest.fixture
def mf():
    from g6.harness import model_free_probes
    return model_free_probes


@pytest.fixture
def trees(tmp_path, monkeypatch, mf):
    monkeypatch.setattr(mf, "_base_bytes", lambda tree, rel: tree.text(rel, vt.BASE).encode("utf-8"))
    monkeypatch.setattr(mf, "_patch_bytes", lambda tree, rel: tree.text(rel, vt.PATCH).encode("utf-8"))

    def make(base, patch):
        change = SimpleNamespace(files=tuple(p for p in sorted(set(base) | set(patch))
                                            if base.get(p) != patch.get(p)), base_commit="a" * 40, repo=tmp_path)
        tree = vt.Tree(tmp_path, change, frozenset(patch), frozenset(base),
                       {(p, side): text for side, files in ((vt.BASE, base), (vt.PATCH, patch))
                        for p, text in files.items()})
        return tree, change
    return make


def derive(mf, tree, change, **kwargs):
    return mf.derive(tree, change, requirement_id=mf.RESERVED_REQUIREMENT,
                     executed=frozenset(kwargs.pop("executed", ())), deadline=time.monotonic() + 30, room=20)


def changed(source, old, new):
    assert old in source
    return source.replace(old, new)


def by_template(got, template):
    return [i for i in got.instances if i.template == template]


def test_instance_method_test_literals_bind_one_json_receiver(mf, trees):
    tests = ("from bars import Bar\n\ndef test_update():\n    assert Bar(20, start=4).update(3) == 7\n\n"
             "def test_other_receiver():\n    assert Bar(9).update(1) == 1\n")
    base = {"bars.py": BAR, "test_bars.py": tests}
    tree, change = trees(base, {**base, "bars.py": changed(BAR, "self.pos += n", "self.pos += n + 1")})
    got = derive(mf, tree, change)
    example, = by_template(got, "example.v1")
    assert example.bindings == {"function": "bars.Bar.update", "receiver": {"args": [20], "kwargs": {"start": 4}},
                                "cases": [{"args": [3], "kwargs": {}, "returns": 7}]}
    differential, = by_template(got, "differential.v1")
    assert differential.bindings["receiver"] == {"args": [20], "kwargs": {"start": 4}}
    # The second test builds another receiver: one instance holds one receiver, so its call is not mixed in.
    assert differential.bindings["calls"] == [{"args": [3], "kwargs": {}}]
    assert got.inputs[example.id] == ["test_literal"]


def test_named_receiver_states_a_result_only_when_read_once(mf, trees):
    once = "from bars import Bar\n\ndef test_it():\n    bar = Bar(20)\n    assert bar.update(3) == 3\n"
    twice = ("from bars import Bar\n\ndef test_it():\n    bar = Bar(20)\n    bar.update(1)\n"
             "    assert bar.update(3) == 4\n")
    patch = changed(BAR, "self.pos += n", "self.pos += 2 * n")
    for tests, examples in ((once, 1), (twice, 0)):
        base = {"bars.py": BAR, "test_bars.py": tests}
        got = derive(mf, *trees(base, {**base, "bars.py": patch}))
        assert len(by_template(got, "example.v1")) == examples
        differential, = by_template(got, "differential.v1")
        assert differential.bindings["receiver"] == {"args": [20], "kwargs": {}}


@pytest.mark.parametrize("member,old,new,test", [
    ("sized", "return n * 2", "return n * 3", "assert Bar.sized(2) == 4"),
    ("clamp", "return 10", "return 11", "assert Bar.clamp(3) == 3"),
])
def test_class_and_static_methods_need_no_receiver(mf, trees, member, old, new, test):
    base = {"bars.py": BAR, "test_bars.py": f"from bars import Bar\n\ndef test_it():\n    {test}\n"}
    got = derive(mf, *trees(base, {**base, "bars.py": changed(BAR, old, new)}))
    assert got.instances
    for one in got.instances:
        assert one.bindings["function"] == "bars.Bar." + member
        assert "receiver" not in one.bindings


def test_boundaries_use_a_receiver_without_arguments_only_where_init_takes_none(mf, trees):
    plain = "class Gate:\n    def opens(self, n):\n        if n > 3:\n            return True\n        return False\n"
    got = derive(mf, *trees({"gate.py": plain}, {"gate.py": changed(plain, "n > 3", "n >= 3")}))
    differential, = by_template(got, "differential.v1")
    assert differential.bindings["receiver"] == {"args": [], "kwargs": {}}
    assert [c["args"][0] for c in differential.bindings["calls"]] == [2, 3, 4]
    needs = plain.replace("class Gate:\n", "class Gate:\n    def __init__(self, size):\n        self.size = size\n\n")
    got = derive(mf, *trees({"gate.py": needs}, {"gate.py": changed(needs, "n > 3", "n >= 3")}))
    assert not got.instances
    assert {"binding": "gate.Gate.opens", "template": "differential_v1", "status": "inapplicable",
            "reason": "receiver"} in got.decisions


def test_method_docstring_example_with_inline_receiver(mf, trees):
    source = ('class Bar:\n    def __init__(self, start):\n        self.start = start\n\n'
              '    def shift(self, n):\n        """>>> Bar(2).shift(3)\n        5\n        """\n'
              '        return self.start + n\n')
    got = derive(mf, *trees({"bars.py": source}, {"bars.py": changed(source, "self.start + n", "self.start - n")}))
    example, = by_template(got, "example.v1")
    assert example.bindings == {"function": "bars.Bar.shift", "receiver": {"args": [2], "kwargs": {}},
                                "cases": [{"args": [3], "kwargs": {}, "returns": 5}]}
    assert got.inputs[example.id] == ["docstring"]
