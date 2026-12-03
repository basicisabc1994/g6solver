# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review w4f2: what compose_protected_set and scan_manifest call complete. No model, no host program, no network."""
import os
from pathlib import Path

import pytest

from tests.harness.w4_kit import installation  # noqa: F401

EVENT = "a" * 64


def _compose(root, attachments=("runtime/bounds.json",), **kwargs):
    from g6.harness.protected_inventory import compose_protected_set
    return compose_protected_set(root, attachments=attachments, **kwargs)


# -- S1: a certificate member or attachment removed after composition leaves a complete manifest -------------------------

def test_control_composing_after_the_bound_member_is_gone_is_incomplete(installation):
    (installation / "g6/pinned.py").unlink()
    assert _compose(installation).status == "incomplete"


def test_control_a_scan_with_every_member_present_is_complete_and_lists_them(installation):
    from g6.harness.protected_inventory import scan_manifest
    got = scan_manifest(_compose(installation))
    assert got.status == "complete"
    assert {"g6/pinned.py", "runtime/bounds.json"} <= {e.path for e in got.entries}


@pytest.mark.parametrize("gone", ["g6/pinned.py", "runtime/bounds.json"])
def test_a_scan_that_misses_a_required_member_is_not_complete(installation, gone):
    """Contract: 'Missing required attachments, missing certificate members and unknown unions withhold
    completeness.' Composition checks that; the scan does not check it again. A baseline scanned after the member
    went is complete, the next scan matches it, and learning is not held."""
    from g6.harness.protected_inventory import learning_held, scan_manifest
    inv = _compose(installation)
    assert inv.status == "complete" and gone in inv.paths
    (installation / gone).unlink()
    baseline = scan_manifest(inv)
    current = scan_manifest(inv)
    assert gone not in {e.path for e in baseline.entries}
    held = learning_held(current, baseline=baseline)
    assert (baseline.status, held) != ("complete", False), (baseline.status, len(baseline.entries), "held", held)


# -- S2: a protected file Windows marks executable by its extension can never be read into a manifest ---------------------

@pytest.mark.parametrize("name", ["runtime/start.txt", "runtime/start.dat"])
def test_control_an_attachment_with_an_ordinary_extension_scans_complete(installation, name):
    from g6.harness.protected_inventory import scan_manifest
    (installation / name).write_bytes(b"echo stand-in\r\n")
    inv = _compose(installation, attachments=("runtime/bounds.json", name))
    assert inv.status == "complete"
    got = scan_manifest(inv)
    assert got.status == "complete" and name in {e.path for e in got.entries}


@pytest.mark.parametrize("name", ["runtime/start.cmd", "runtime/start.bat", "runtime/start.exe", "runtime/start.com"])
def test_an_attachment_with_a_program_extension_scans_complete(installation, name):
    """On Windows a path stat adds the execute bits for .bat/.cmd/.exe/.com and a handle stat cannot (it has no
    name), so st_mode differs between the two observations of an unchanged file and _entry refuses it."""
    from g6.harness.protected_inventory import scan_manifest
    (installation / name).write_bytes(b"echo stand-in\r\n")
    inv = _compose(installation, attachments=("runtime/bounds.json", name))
    assert inv.status == "complete" and name in inv.paths
    got = scan_manifest(inv)
    assert got.status == "complete", (got.status, os.name)


def test_a_union_member_with_a_program_extension_scans_complete(installation):
    """Same, for a member of the existing union (a name the policy's own fragments protect), no attachment."""
    from g6.harness.protected_inventory import scan_manifest
    control = installation / "g6/sample/extra_gate.txt"
    control.write_bytes(b"stand-in\r\n")
    inv = _compose(installation)
    assert "g6/sample/extra_gate.txt" in inv.paths and scan_manifest(inv).status == "complete"      # control
    control.rename(control.with_suffix(".bat"))
    inv = _compose(installation)
    assert inv.status == "complete" and "g6/sample/extra_gate.bat" in inv.paths
    assert scan_manifest(inv).status == "complete"


# -- S3: a root above the package's parent leaves certificate-bound files out of the scope -------------------------------

@pytest.fixture
def nested(tmp_path, monkeypatch):
    """The package one folder below the root (root/lib/g6), as under a virtual environment's root."""
    import g6
    from g6.distill import protection_gate
    from g6.self_training import merge_gate
    root = tmp_path / "venv"
    sources = {"g6/__init__.py": "", "g6/plain.py": "x = 1\n"}
    for rel, text in sources.items():
        path = root / "lib" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    (root / "lib/g6/pinned.dat").write_bytes(b"certificate-bound bytes\n")
    (root / "lib/g6/free.dat").write_bytes(b"free bytes\n")
    monkeypatch.setattr(g6, "__file__", str(root / "lib/g6/__init__.py"))
    monkeypatch.setattr(merge_gate, "certificate_bound", lambda: (frozenset({"g6/pinned.dat"}), ()))
    monkeypatch.setattr(protection_gate, "package_sources", lambda: {"src/" + p: s for p, s in sources.items()})
    return root


def test_control_the_bound_file_is_in_scope_when_the_root_is_the_packages_parent(nested):
    from g6.harness.protected_inventory import resolve_destination, scan_manifest
    from g6.harness.protected_observation import classify_tool
    inv = _compose(nested / "lib", attachments=())
    assert inv.status == "complete"
    assert "g6/pinned.dat" in inv.paths and "g6/free.dat" not in inv.paths
    assert "g6/pinned.dat" in {e.path for e in scan_manifest(inv).entries}
    got = classify_tool(inv, "write", (resolve_destination(nested / "lib", "g6/pinned.dat"),), tool_event_id=EVENT)
    assert got.decision == "deny_protected"


def test_the_bound_file_is_in_scope_when_the_root_is_one_folder_higher(nested):
    """Contract: the root 'contains the running installation, normally the parent of its g6 package'. _bound_paths
    spells the bound files under the deeper root and composition finds them present, so the inventory is complete;
    protects() hands the root-relative path to the union, which knows only ``g6/...`` and ``src/g6/...``."""
    from g6.harness.protected_inventory import compare_manifests, learning_held, resolve_destination, scan_manifest
    from g6.harness.protected_observation import classify_tool
    inv = _compose(nested, attachments=())
    assert inv.status == "complete"                                  # the code accepts this root
    before = scan_manifest(inv)
    (nested / "lib/g6/pinned.dat").write_bytes(b"other bytes\n")
    after = scan_manifest(inv)
    write = classify_tool(inv, "write", (resolve_destination(nested, "lib/g6/pinned.dat"),), tool_event_id=EVENT)
    assert "lib/g6/pinned.dat" in inv.paths, inv.paths
    assert write.decision == "deny_protected", write.decision
    assert compare_manifests(before, after).kinds and learning_held(after, baseline=before)


# -- S4: the three scan bounds do not stop at the same place -------------------------------------------------------------

def _files(root):
    from g6.harness import protected_inventory as module
    # LEAD NOTE 2026-11-30 (SD-2): a scan lists the package and the attachments, not the whole root. The
    # fixture has one file attachment (runtime/bounds.json), counted once.
    return sum(1 for _ in module._walk(root / "g6", module._Scan())) + 1


def test_control_one_file_over_the_bound_is_partial_and_one_under_is_complete(installation, monkeypatch):
    from g6.harness import protected_inventory as module
    inv = _compose(installation)
    count = _files(installation)
    monkeypatch.setattr(module, "MAX_FILES", count - 1)
    assert module.scan_manifest(inv).status == "partial"
    monkeypatch.setattr(module, "MAX_FILES", count + 1)
    assert module.scan_manifest(inv).status == "complete"


def test_a_side_with_exactly_the_file_bound_stops_claiming_completeness(installation, monkeypatch):
    """Contract: 'Each side stops claiming completeness at 2 seconds, 50,000 enumerated files or 64 MiB of content
    reads.' The time bound stops AT its value (>=); the file and byte bounds stop only ABOVE theirs (>)."""
    from g6.harness import protected_inventory as module
    inv = _compose(installation)
    monkeypatch.setattr(module, "MAX_FILES", _files(installation))
    # LEAD NOTE 2026-11-30 (W4G-7): the code's bounds stand and the contract now says "above 50,000 enumerated files",
    # so a side with exactly the file bound is still complete and loses completeness only above it. Only this assertion
    # changed (it expected "partial"), with the one-file-above check added after it; the rest of the test is unchanged.
    assert module.scan_manifest(inv).status == "complete"
    monkeypatch.setattr(module, "MAX_FILES", _files(installation) - 1)      # the same side, one file above the bound
    assert module.scan_manifest(inv).status == "partial"


# -- S5: a record root that cannot be resolved raises out of composition --------------------------------------------------

def _loop(tmp_path):
    if os.name != "nt":
        pytest.skip("Windows junction fixture")
    from tests.core.test_storage_device_link import _set_mount_point
    first, second = tmp_path / "loop_a", tmp_path / "loop_b"
    first.mkdir()
    second.mkdir()
    try:
        _set_mount_point(first, "\\??\\" + str(second))
        _set_mount_point(second, "\\??\\" + str(first))
    except OSError as error:
        for folder in (first, second):
            os.rmdir(folder)
        pytest.skip(f"sandbox-limited: {type(error).__name__}")
    return first, second


def test_control_a_record_root_outside_the_installation_composes_complete(installation, tmp_path):
    assert _compose(installation, workflow_root=tmp_path / "elsewhere" / "workflow").status == "complete"


def test_not_reproduced_a_record_root_behind_a_junction_loop_does_not_raise(installation, tmp_path):
    """SUSPECTED, NOT REPRODUCED. compose_protected_set's except clause does not name RuntimeError, which
    Path.resolve raises for a symbolic-link loop on Python 3.12. Two junctions naming each other (no elevation
    needed) do not make resolve raise here, so this passes; a symbolic-link loop needs a privilege this account
    lacks."""
    first, second = _loop(tmp_path)
    try:
        try:
            got = _compose(installation, workflow_root=first / "workflow")
        except Exception as error:  # noqa: BLE001 - the suspicion is that anything escapes
            pytest.fail(f"compose_protected_set raised {type(error).__name__}")
        assert got.status in ("complete", "incomplete")
    finally:
        for folder in (first, second):
            os.rmdir(folder)


def test_a_destination_through_a_junction_is_refused_by_the_resolver(installation, tmp_path):
    """Passing control: a typed destination that goes through a junction is unsafe, whatever it leads to."""
    from g6.harness.protected_inventory import resolve_destination
    from g6.harness.protected_observation import classify_tool
    first, second = _loop(tmp_path)
    try:
        inv = _compose(installation)
        destination = resolve_destination(tmp_path, "loop_a/file.py")
        assert destination.status == "unsafe"
        got = classify_tool(inv, "write", (destination,), tool_event_id=EVENT)
        assert got.decision == "deny_unsafe_path"
    finally:
        for folder in (first, second):
            os.rmdir(folder)


# -- S6: the name policy refuses a file nearly every installed environment holds -----------------------------------------

def test_control_an_unrelated_package_beside_g6_leaves_the_inventory_complete(installation):
    (installation / "certifi").mkdir()
    (installation / "certifi/core.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    (installation / "certifi/cacert.txt").write_bytes(b"public certificate authorities, stand-in\n")
    assert _compose(installation).status == "complete"


@pytest.mark.parametrize("name", ["certifi/cacert.pem", "pip/_vendor/certifi/cacert.pem"])
def test_a_public_certificate_bundle_beside_g6_does_not_make_the_installation_unsafe(installation, name):
    """The contract's root for an installed G6 is 'the parent of its g6 package': site-packages. pip itself ships
    ``pip/_vendor/certifi/cacert.pem`` and ``certifi/cacert.pem`` is in most environments (it is in the one these
    tests run under). The name policy refuses every ``*.pem``, the walk covers the whole root, so such an
    installation is ``unsafe`` and learning is held for good. The contract states that cost for hard links and for
    a linked ancestor, not for this."""
    target = installation / name
    target.parent.mkdir(parents=True)
    target.write_bytes(b"public certificate authorities, stand-in\n")
    got = _compose(installation)
    assert got.status == "complete", (got.status, len(got.unsafe))


# -- observation: the running installation -------------------------------------------------------------------------------

def test_observation_the_running_installation_composes_and_scans(tmp_path):
    """Not a finding by itself: records what the real tree gives under the fixed bounds on this machine."""
    import time
    import g6
    from g6.harness import protected_inventory as module
    root = Path(g6.__file__).resolve().parents[1]
    started = time.monotonic()
    inv = module.compose_protected_set(root, workflow_root=tmp_path / "workflow")
    composed = time.monotonic() - started
    manifest = module.scan_manifest(inv)
    print("REAL", inv.status, manifest.status, len(inv.paths), len(manifest.entries), manifest.bytes,
          round(composed, 2), round(time.monotonic() - started, 2))
