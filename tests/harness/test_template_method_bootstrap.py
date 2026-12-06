# SPDX-License-Identifier: Apache-2.0
"""Lead ruling R2 (2026-12-06): an ordinary instance's compiled check keeps the 0.4.0 template text, bootstrap
included, so a check identity stored under 0.4.0 still matches after an upgrade. The method binder and its dispatch
are in a text of their own that only a method-bound instance compiles from."""
import os

from g6.harness import behaviour_runner, verification_templates as vt
from g6.workforce import repo_tests
from tests.harness.test_template_methods import BAR, _git

CALC = "def add(a, b):\n    return a + b\n"
ITEMS = [
    {"id": "plain-example", "template": "example.v1", "requirement_id": "R1", "intent": "preserve",
     "bindings": {"function": "calc.add", "cases": [{"args": [2, 3], "returns": 5}]}},
    {"id": "plain-differential", "template": "differential.v1", "requirement_id": "R1", "intent": "preserve",
     "bindings": {"function": "calc.add", "mode": "outputs", "calls": [{"args": [2, 3]}]}},
    {"id": "method-example", "template": "example.v1", "requirement_id": "R1", "intent": "preserve",
     "bindings": {"function": "bars.Bar.clamp", "cases": [{"args": [12], "returns": 10}]}},
    {"id": "method-differential", "template": "differential.v1", "requirement_id": "R1", "intent": "preserve",
     "bindings": {"function": "bars.Bar.update", "mode": "outputs", "calls": [{"args": [3]}],
                  "receiver": {"args": [20], "kwargs": {"start": 4}}}},
]


def _prepared(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "bars.py").write_text(BAR, encoding="utf-8", newline="\n")
    (root / "calc.py").write_text(CALC, encoding="utf-8", newline="\n")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "base")
    prepared = vt.prepare(root, repo_tests.change(root), vt.template_instances(ITEMS, {"R1"}))
    assert prepared.activities == []
    return root, {check.id: str.__str__(check.source) for check in prepared.checks}


def test_r2_the_method_text_is_compiled_only_for_a_method_bound_instance(tmp_path):
    _, sources = _prepared(tmp_path)
    assert sorted(sources) == sorted(item["id"] for item in ITEMS)
    for ident in ("plain-example", "plain-differential"):
        assert "bind_member" not in sources[ident], ident
    for ident in ("method-example", "method-differential"):
        assert "def bind_member(module, spec, receiver):" in sources[ident], ident
    # Each compiled check is its template's own text with the bindings written once: the ordinary text for a
    # module's function, the method text for a method, and no other.
    for ident, (name, method) in {"plain-example": ("example.v1", False), "plain-differential": ("differential.v1", False),
                                  "method-example": ("example.v1", True),
                                  "method-differential": ("differential.v1", True)}.items():
        definition = vt.REGISTRY[name]
        _, data = behaviour_runner.bindings(sources[ident])
        text = definition.method_text if method else definition.text
        assert sources[ident] == text.replace(vt.SLOT, ascii(data)), ident
        assert vt.compile_text(definition, data) == sources[ident], ident


def test_r2_no_template_identity_holds_the_method_binder():
    # A template's identity is its ordinary text: an ordinary instance's digest and compiled bytes never include it.
    for name, definition in vt.REGISTRY.items():
        assert "bind_member" not in definition.text, name
    assert "bind_member" not in behaviour_runner.example_text(vt.SLOT)
    assert "def bind_member(" in behaviour_runner.example_text(vt.SLOT, method=True)
    assert "def bind_member(" in behaviour_runner.BOOTSTRAP   # the runtime child still calls each method kind


def test_r2_both_portable_examples_still_reproduce(tmp_path, monkeypatch):
    root, sources = _prepared(tmp_path)
    monkeypatch.chdir(root)
    for ident in ("plain-example", "method-example"):
        namespace = {"__name__": "g6_r2_" + ident.replace("-", "_")}
        exec(compile(sources[ident], os.fspath(root / "test_g6_example.py"), "exec"), namespace)
        namespace["_check_example"]()   # raises AssertionError when the reproduction does not pass
