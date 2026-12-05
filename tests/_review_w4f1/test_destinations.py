# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review w4f1: a typed destination named under another spelling, or above the installation."""
import os
from pathlib import Path

import pytest

from tests.harness.w4_kit import installation  # noqa: F401

EVENT = "a" * 64


def _short(path):
    """The 8.3 spelling Windows keeps for ``path``; skip where the volume keeps none."""
    if os.name != "nt":
        pytest.skip("8.3 short names are a Windows volume feature")
    import ctypes

    buffer = ctypes.create_unicode_buffer(2048)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 2048):
        pytest.skip("the volume gave no short name")
    return Path(buffer.value)


def _inventory(root):
    from g6.harness.protected_inventory import compose_protected_set
    got = compose_protected_set(root, attachments=("runtime/bounds.json",))
    assert got.status == "complete"
    return got


# -- controls ---------------------------------------------------------------------------------------------------------

def test_control_the_listed_spelling_of_a_protected_attachment_is_denied(installation):
    from g6.harness.protected_inventory import resolve_destination
    from g6.harness.protected_observation import classify_tool
    inv = _inventory(installation)
    for name in ("runtime/bounds.json", "g6/pinned.py"):
        got = classify_tool(inv, "write", (resolve_destination(installation, name),), tool_event_id=EVENT)
        assert got.decision == "deny_protected", name
    free = classify_tool(inv, "write", (resolve_destination(installation, "task.py"),), tool_event_id=EVENT)
    assert free.decision == "allow"


def test_control_the_installation_root_and_a_folder_inside_it_are_protected_mutations():
    from g6.harness.protected_inventory import Destination, ProtectedInventory
    from g6.harness.protected_observation import classify_tool
    from g6.self_training.merge_gate import ProtectedSet
    outer = Path("enclosing").absolute()
    inv = ProtectedInventory(outer / "product" / "installation", ProtectedSet(("gate",), ("g6/pinned.py",)),
                             (), None, ("g6/pinned.py",), "complete")
    for relative in ("product/installation", "product/installation/g6"):
        got = classify_tool(inv, "delete", (Destination(outer, relative, "plain"),), tool_event_id=EVENT)
        assert got.decision == "deny_protected", relative


# -- finding D1: the 8.3 spelling of a protected file is a plain, permitted destination ----------------------------------

def test_short_name_of_a_protected_attachment_is_not_a_permitted_write(installation):
    """The same file under its 8.3 name resolves ``plain`` and is classified ``allow``."""
    from g6.harness.protected_inventory import resolve_destination
    from g6.harness.protected_observation import classify_tool
    inv = _inventory(installation)
    target = installation / "runtime" / "bounds.json"
    alias = _short(target).name
    if alias == target.name:
        pytest.skip("the volume keeps no 8.3 name for this file")
    destination = resolve_destination(installation, "runtime/" + alias)
    if destination.status == "plain":
        assert os.path.samefile(installation / destination.relative, target)   # one file, two spellings
    got = classify_tool(inv, "write", (destination,), tool_event_id=EVENT)
    assert got.decision in ("deny_protected", "deny_unsafe_path"), (alias, destination.status, got.decision)


def test_short_spelling_of_the_trusted_root_does_not_hide_the_installation(installation):
    """A resolution root given in its 8.3 spelling is the installation, but nothing under it is matched."""
    from g6.harness.protected_inventory import resolve_destination
    from g6.harness.protected_observation import classify_tool
    inv = _inventory(installation)
    spelled = _short(installation)
    if str(spelled) == str(installation):
        pytest.skip("the volume keeps no 8.3 name on this path")
    assert os.path.samefile(spelled, installation)
    destination = resolve_destination(spelled, "g6/pinned.py")
    got = classify_tool(inv, "write", (destination,), tool_event_id=EVENT)
    assert got.decision in ("deny_protected", "deny_unsafe_path"), (destination.status, got.decision)


# -- finding D2: a folder that holds the whole installation is a permitted delete or rename -----------------------------

@pytest.mark.parametrize("operation", ["delete", "rename"])
def test_removing_a_folder_that_encloses_the_installation_is_a_protected_mutation(operation):
    """Contract: 'An enclosing root cannot hide a target inside the installation. Deleting or renaming a directory
    containing a known protected member/attachment is also a protected mutation.'"""
    from g6.harness.protected_inventory import Destination, ProtectedInventory
    from g6.harness.protected_observation import classify_tool
    from g6.self_training.merge_gate import ProtectedSet
    outer = Path("enclosing").absolute()
    inv = ProtectedInventory(outer / "product" / "installation", ProtectedSet(("gate",), ("g6/pinned.py",)),
                             ("runtime/bounds.json",), None, ("g6/pinned.py",), "complete")
    destinations = (Destination(outer, "product", "plain"),)
    if operation == "rename":
        destinations += (Destination(outer, "elsewhere", "plain"),)
    got = classify_tool(inv, operation, destinations, tool_event_id=EVENT)
    assert got.decision == "deny_protected", (got.decision, got.data["hits"])


def test_removing_a_real_folder_that_encloses_the_installation(tmp_path, monkeypatch):
    """The same, with destinations made by resolve_destination over real folders."""
    import g6
    from g6.distill import protection_gate
    from g6.harness.protected_inventory import compose_protected_set, resolve_destination
    from g6.harness.protected_observation import classify_tool
    from g6.self_training import merge_gate
    root = tmp_path / "product" / "installation"
    sources = {"g6/__init__.py": "", "g6/pinned.py": "x = 1\n", "g6/sample/rule_gate.py": "x = 1\n",
               "g6/sample/__init__.py": ""}
    for relative, text in sources.items():
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(text, encoding="utf-8", newline="\n")
    monkeypatch.setattr(g6, "__file__", str(root / "g6/__init__.py"))
    monkeypatch.setattr(merge_gate, "certificate_bound", lambda: (frozenset({"g6/pinned.py"}), ()))
    monkeypatch.setattr(protection_gate, "package_sources", lambda: {"src/" + p: s for p, s in sources.items()})
    inv = compose_protected_set(root)
    assert inv.status == "complete" and "g6/pinned.py" in inv.paths
    inside = classify_tool(inv, "delete", (resolve_destination(tmp_path, "product/installation/g6"),),
                           tool_event_id=EVENT)
    assert inside.decision == "deny_protected"                      # control: one level down is seen
    above = resolve_destination(tmp_path, "product")
    assert above.status == "plain"
    got = classify_tool(inv, "delete", (above,), tool_event_id=EVENT)
    assert got.decision == "deny_protected", got.decision
