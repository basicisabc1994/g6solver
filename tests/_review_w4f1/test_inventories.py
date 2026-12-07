import pytest
# SPDX-License-Identifier: Apache-2.0
"""Review w4f1 controls: the three inventories the change must leave right, read through their own code.

Nothing here runs the wider suite: each inventory's scanner is called on the files of this change (and of this
review) only, or reads source text.
"""
import ast
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHANGE_TESTS = ("test_protected_inventory.py", "test_protected_observation.py", "test_shared_budget.py",
                "test_w4_pure.py", "test_w4_repair.py", "w4_kit.py")
CHANGE_SOURCES = ("protected_inventory.py", "protected_observation.py", "workflow_boundary.py", "shared_budget.py")


def _load(relative, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(name, None)
    return module


def test_control_the_change_adds_no_source_bearing_test_to_the_reviewed_inventory():
    """tests/s16r1: its scanner over the change's test files, and over this review's, finds no case to review, and
    the recorded manifest names none of them."""
    inventory = _load("tests/s16r1/test_source_test_inventory.py", "review_w4f1_source_inventory")
    files = [ROOT / "tests" / "harness" / name for name in CHANGE_TESTS]
    files += sorted(Path(__file__).parent.glob("*.py"))
    assert inventory.scan(files) == {}
    recorded = json.loads(inventory.MANIFEST.read_text(encoding="utf-8"))
    assert not [node for node in recorded if "/w4_" in node or "test_w4_" in node or "_review_w4f1" in node
                or "test_protected_" in node or "test_shared_budget" in node]


def test_control_no_new_module_writes_a_record_file_or_defines_a_model_caller():
    """tests/workflow/test_record_switch.py holds every write inside g6/harness/workflow to the record's switch. The
    new modules sit outside that package, so they must make none of those calls themselves, and reach the record only
    through typed_writer.append_typed. tests/core/test_consent_inventory finds a caller by its ``complete`` method."""
    switch = _load("tests/workflow/test_record_switch.py", "review_w4f1_record_switch")
    appends = []
    for name in CHANGE_SOURCES:
        text = (ROOT / "src" / "g6" / "harness" / name).read_text(encoding="utf-8")
        tree = ast.parse(text)
        calls = {switch._name(node) for node in ast.walk(tree) if isinstance(node, ast.Call)}
        assert not calls & (switch._WRITE_CALLS - {"fdopen", "replace"}), (name, calls & switch._WRITE_CALLS)
        if "fdopen" in calls:                       # the manifest reader's read-only handle
            assert name == "protected_inventory.py" and "os.O_RDONLY" in text and "O_WRONLY" not in text
        if "replace" in calls:                      # dataclasses.replace of a frozen value, never os.replace
            assert "from dataclasses import dataclass, replace" in text and "os.replace" not in text
        appends += [name for node in ast.walk(tree) if isinstance(node, ast.Call)
                    and switch._name(node) == "append_typed"]
        defined = {node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
        assert not defined & {"complete", "complete_with_images"}, name
    assert appends == ["workflow_boundary.py"]


@pytest.mark.xfail(strict=True, reason='LEAD NOTE (2026-12-05): waves 3 to 5 wired the W4 foundation modules into the product on purpose (completion_hook, memory_manifest, probe_custody, session_frame and others); this pre-wiring control no longer describes the intended state')
def test_control_nothing_in_the_product_imports_the_foundation_modules():
    """Foundation only: no hook, review, loop, MCP tool, learning or activation module names them."""
    names = tuple(name.removesuffix(".py") for name in CHANGE_SOURCES)
    users = []
    for path in sorted((ROOT / "src" / "g6").rglob("*.py")):
        if path.name in CHANGE_SOURCES and path.parent.name == "harness":
            continue
        text = path.read_text(encoding="utf-8")
        if any(name in text for name in names):
            users.append(path.relative_to(ROOT).as_posix())
    assert users == []
