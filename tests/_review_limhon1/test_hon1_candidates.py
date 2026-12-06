"""HON-1: compare with base dependencies, not only the base template file.

Prepare .review/mut first with .review/prepare_mutants.py. These tests have not run:
the permitted pytest invocation was stopped by basetemp permissions.
"""
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

from g6.harness import behaviour_runner as runner, verification_templates as templates


ROOT = Path(__file__).resolve().parents[2]
# LEAD NOTE 2026-12-06 (review 2, item E): these nodes read untracked scratch copies under .review/mut/base that a
# clean checkout does not have. `load` now acquires a missing base file itself from the base commit (git show, read
# only), into a folder named for that commit. The change was re-applied on the 0.4.0 tip a9f8d8cb, which is that
# base. No assertion is changed.
BASE_COMMIT = "a9f8d8cb"
BASE = Path(tempfile.gettempdir()) / f"g6-limhon1-base-{BASE_COMMIT}"
BINDINGS = {"function": ["module", "calc", "add", "calc.py"],
            "cases": [{"args": [2, 3], "kwargs": {}, "expect": "returns", "value": 5}]}


def load(monkeypatch, name, path):
    if not path.is_file():   # LEAD NOTE (item E): acquire the base file, never rely on review scratch
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(subprocess.run(["git", "show", f"{BASE_COMMIT}:src/g6/harness/{path.name}"], cwd=ROOT,
                                        check=True, capture_output=True, timeout=20).stdout)
    spec =importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


def frozen_base(monkeypatch):
    old_runner = load(monkeypatch, "g6.harness._limhon1_base_runner", BASE / "behaviour_runner.py")
    with monkeypatch.context() as local:
        local.setattr(runner, "example_text", old_runner.example_text)
        old = load(local, "g6.harness._limhon1_base_templates", BASE / "verification_templates.py")
    return old


def test_hon1_compiled_bytes_really_equal_integration_base(monkeypatch):
    old = frozen_base(monkeypatch)
    assert templates.compile_text(templates.TEMPLATES["example.v1"], BINDINGS) == old.compile_text(
        old.TEMPLATES["example.v1"], BINDINGS), "HON-1 borrows the changed runner and hides changed compiled bytes"


def test_hon1_ordinary_example_identity_really_equals_integration_base(monkeypatch):
    old = frozen_base(monkeypatch)
    data = templates.EXAMPLES["example.v1"]
    assert templates.instance_digest(templates.TemplateInstance(**data)) == old.instance_digest(
        old.TemplateInstance(**data)), "the template-text digest includes the changed child bootstrap"


def test_control_hon1_shared_current_dependency_explains_equal_comparison(monkeypatch):
    old = load(monkeypatch, "g6.harness._limhon1_shared_templates", BASE / "verification_templates.py")
    assert templates.compile_text(templates.TEMPLATES["example.v1"], BINDINGS) == old.compile_text(
        old.TEMPLATES["example.v1"], BINDINGS)


def test_control_unmodified_relation_template_equals_frozen_base(monkeypatch):
    old = frozen_base(monkeypatch)
    data = templates.EXAMPLES["relation.v1"]
    assert templates.instance_digest(templates.TemplateInstance(**data)) == old.instance_digest(
        old.TemplateInstance(**data))


def test_control_hon1_rejects_a_real_template_text_change(monkeypatch):
    import dataclasses

    old = frozen_base(monkeypatch)
    changed = dataclasses.replace(old.TEMPLATES["relation.v1"], text=old.TEMPLATES["relation.v1"].text + "\n# mutant\n")
    monkeypatch.setitem(old.TEMPLATES, "relation.v1", changed)
    data = templates.EXAMPLES["relation.v1"]
    assert templates.instance_digest(templates.TemplateInstance(**data)) != old.instance_digest(
        old.TemplateInstance(**data))
