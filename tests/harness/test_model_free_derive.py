# SPDX-License-Identifier: Apache-2.0
"""Slice A acceptance: repository literals only, no imports or model requests."""
import ast
import hashlib
import time
from types import SimpleNamespace

import pytest

from g6.harness import verification_templates as vt


@pytest.fixture
def mf():
    from g6.harness import model_free_probes
    return model_free_probes


@pytest.fixture
def trees(tmp_path, monkeypatch, mf):
    monkeypatch.setattr(mf, "_base_bytes", lambda tree, rel: tree.text(rel, vt.BASE).encode("utf-8"))
    monkeypatch.setattr(mf, "_patch_bytes", lambda tree, rel: tree.text(rel, vt.PATCH).encode("utf-8"))
    def make(base, patch=None):
        patch = patch if patch is not None else base
        change = SimpleNamespace(files=tuple(p for p in sorted(set(base) | set(patch))
                                            if base.get(p) != patch.get(p)), base_commit="a" * 40, repo=tmp_path)
        tree = vt.Tree(tmp_path, change, frozenset(patch), frozenset(base),
                       {(p, side): text for side, files in ((vt.BASE, base), (vt.PATCH, patch))
                        for p, text in files.items()})
        return tree, change
    return make


def derive(mf, tree, change, **kwargs):
    return mf.derive(tree, change, requirement_id=mf.RESERVED_REQUIREMENT,
                     executed=frozenset(kwargs.pop("executed", ())), deadline=time.monotonic() + 30,
                     room=kwargs.pop("room", 20), **kwargs)


DOC = 'def f(n):\n    """Café.\n\n    >>> f(2)\n    4\n    """\n    return n * 2\n'


def test_M1_base_docstring_literal_and_byte_quote(mf, trees):
    tree, change = trees({"m.py": DOC}, {"m.py": DOC.replace("n * 2", "n * 3")})
    got = derive(mf, tree, change)
    example = next(i for i in got.instances if i.template == "example.v1")
    assert example.provenance == "g6_derived"
    assert example.bindings == {"function": "m.f", "cases": [{"args": [2], "kwargs": {}, "returns": 4}]}
    q, = got.quotes[example.id]
    raw = DOC.encode()
    node = ast.parse(DOC).body[0].body[0].value
    segment = ast.get_source_segment(DOC, node).encode()
    assert raw[q["offset"]:q["offset"] + q["length"]] == segment
    assert q["source_sha256"] == hashlib.sha256(raw).hexdigest()
    assert q["source_class"] == "base_docstring"


def test_M2_changed_docstring_is_excluded(mf, trees):
    tree, change = trees({"m.py": DOC}, {"m.py": DOC.replace("    4", "    6").replace("n * 2", "n * 3")})
    got = derive(mf, tree, change)
    assert not got.instances
    assert any(d["reason"] == "changed_by_patch" for d in got.decisions)


@pytest.mark.parametrize("source,want", [("f(x)", "4"), ("print(f(2))", "4"),
    ("f(2)  # doctest: +ELLIPSIS", "4"), ("f(2)", "object()"), ("f(2)", "(1, 2)")])
def test_M3_nonliteral_examples_are_inapplicable(mf, trees, source, want):
    base = f'def f(n):\n    """>>> {source}\n    {want}\n    """\n    return n * 2\n'
    tree, change = trees({"m.py": base}, {"m.py": base.replace("n * 2", "n * 3")})
    got = derive(mf, tree, change)
    assert not got.instances
    assert any(d["status"] == "inapplicable" and d["reason"] == "binding" for d in got.decisions)


@pytest.mark.parametrize("config,text", [("pytest.ini", "[pytest]\naddopts = --doctest-modules\n"),
    ("pyproject.toml", '[tool.pytest.ini_options]\naddopts = ["--doctest-glob=*.rst"]\n')])
def test_M1_doctests_already_run_are_not_derived(mf, trees, config, text):
    base = {"m.py": DOC, config: text}
    tree, change = trees(base, {**base, "m.py": DOC.replace("n * 2", "n * 3")})
    assert not derive(mf, tree, change).instances


@pytest.mark.parametrize("imports,call", [("import m as mod", "mod.f"), ("from m import f as fun", "fun"),
                                        ("from pkg import mod", "mod.f")])
def test_M4_unexecuted_test_assertion_and_import_resolution(mf, trees, imports, call):
    path = "pkg/mod.py" if "pkg" in imports else "m.py"
    base = {path: "def f(n):\n    return n * 3\n", "test_literals.py": f"{imports}\ndef test_it():\n    assert {call}(3) == 9\n",
            "test_wrong.py": "from other import f\ndef test_wrong():\n    assert f(7) == 1\n"}
    tree, change = trees(base, {**base, path: base[path].replace("n * 3", "n * 4")})
    got = derive(mf, tree, change)
    example, = [i for i in got.instances if i.template == "example.v1"]
    assert example.bindings["cases"] == [{"args": [3], "kwargs": {}, "returns": 9}]
    ran = derive(mf, tree, change, executed=["test_literals.py::test_it"])
    assert [i.template for i in ran.instances] == ["differential.v1"]
    assert ran.instances[0].bindings["calls"] == [{"args": [3], "kwargs": {}}]


def test_M4_changed_test_source_is_excluded(mf, trees):
    base = {"m.py": "def f(n):\n    return n\n", "test_m.py": "from m import f\nassert f(1) == 1\n"}
    tree, change = trees(base, {"m.py": base["m.py"].replace("return n", "return n+1"),
                               "test_m.py": base["test_m.py"].replace("== 1", "== 2")})
    got = derive(mf, tree, change)
    assert not got.instances
    assert any(d["reason"] == "changed_by_patch" for d in got.decisions)


@pytest.mark.parametrize("params,expected", [("n, optional=2", [9, 10, 11]), ("n, required", [])])
def test_M5_boundary_literals_need_one_required_parameter(mf, trees, params, expected):
    base = f"def f({params}):\n    if n > 10:\n        return 1\n    return 0\n"
    tree, change = trees({"m.py": base}, {"m.py": base.replace("return 1", "return 2")})
    got = derive(mf, tree, change)
    assert [c["args"][0] for i in got.instances for c in i.bindings.get("calls", [])] == expected
    assert all(p == "diff_literal" for tags in got.inputs.values() for p in tags)


def test_M6_no_name_inference_private_added_deleted_or_methods(mf, trees):
    base = "".join(f"def {name}(n):\n    return n\n" for name in ("normalize", "is_admin", "encode", "decode", "_private"))
    base += 'class C:\n    def f(self, n):\n        """>>> f(2)\n        2\n        """\n        return n\n'
    tree, change = trees({"m.py": base}, {"m.py": base.replace("return n", "return n + 1") + "def new(n):\n    return n\n"})
    assert not derive(mf, tree, change).instances


def test_M13_caps_and_deterministic_ranking(mf, trees):
    base = {f"m{i}.py": DOC for i in range(10)}
    patch = {p: text.replace("n * 2", "n * 3") for p, text in base.items()}
    tree, change = trees(base, patch)
    got = derive(mf, tree, change)
    assert len(got.instances) == 6
    assert sum(i.template == "example.v1" for i in got.instances) == 2
    assert sum(i.template == "differential.v1" for i in got.instances) == 4
    assert [i.template for i in got.instances[:2]] == ["example.v1"] * 2
    change.files = tuple(reversed(change.files))
    assert [vt.instance_digest(i) for i in derive(mf, tree, change).instances] == [vt.instance_digest(i) for i in got.instances]
    assert len(derive(mf, tree, change, room=1).instances) == 1


def test_M22_request_cannot_claim_g6_derived_provenance():
    with pytest.raises(ValueError, match="provenance"):
        vt.template_instances([dict(id="fake", template="example.v1", requirement_id="R", intent="preserve",
                                    bindings={"function": "m.f", "cases": [{"args": [2], "returns": 4}]},
                                    provenance="g6_derived")], ["R"])


def test_M1_quotes_bind_raw_crlf_and_unicode_bytes(mf, trees, monkeypatch):
    raw = ('# Café\r\ndef f(n):\r\n    """>>> f(2)\r\n    4\r\n    """\r\n    return n*2\r\n').encode()
    text = raw.decode().replace("\r\n", "\n")
    tree, _ = trees({"m.py": text})
    monkeypatch.setattr(mf, "_base_bytes", lambda tree, rel: raw)
    node = ast.parse(text).body[0].body[0].value
    quote = mf._quote(tree, "m.py", node, "base_docstring")
    assert raw[quote["offset"]:quote["offset"]+quote["length"]] == b'""">>> f(2)\r\n    4\r\n    """'
    assert quote["source_sha256"] == hashlib.sha256(raw).hexdigest()


def test_M1_literal_builtin_exception_is_kept(mf, trees):
    doc = ('def f(n):\n    """>>> f(0)\n    Traceback (most recent call last):\n        ...\n'
           '    ValueError: zero\n    """\n    raise ValueError("zero")\n')
    tree, change = trees({"m.py": doc}, {"m.py": doc.replace('raise ValueError("zero")', 'return n')})
    got = derive(mf, tree, change)
    example = next(i for i in got.instances if i.template == "example.v1")
    assert example.bindings["cases"] == [{"args": [0], "kwargs": {}, "raises": "ValueError"}]


def test_M2_raw_docstring_edits_are_excluded_even_when_decoding_normalises_them(mf, trees, monkeypatch):
    tree, change = trees({"m.py": DOC}, {"m.py": DOC.replace("n * 2", "n * 3")})
    monkeypatch.setattr(mf, "_base_bytes", lambda tree, rel: tree.text(rel, vt.BASE).replace("\n", "\r\n").encode())
    monkeypatch.setattr(mf, "_patch_bytes", lambda tree, rel: tree.text(rel, vt.PATCH).encode(), raising=False)
    got = derive(mf, tree, change)
    assert not got.instances
    assert any(row["reason"] == "changed_by_patch" for row in got.decisions)
