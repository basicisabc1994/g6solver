# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""W4 scan cost regressions; each test names the adverse mutation it rejects."""
import os
import dataclasses
import stat
from pathlib import Path

import pytest

from g6.harness import protected_inventory as inv
from tests.harness.w4_kit import installation, skip_limited  # noqa: F401


ATTACHMENTS = ("runtime/bounds.json",)


def compose(root, **kwargs):
    return inv.compose_protected_set(root, attachments=ATTACHMENTS, **kwargs)


def test_neighbours_are_never_inspected(installation, monkeypatch):
    """N1: walking neighbours or asking the union about them changes this attestation."""
    before = compose(installation)
    manifest = inv.scan_manifest(before)
    neighbour = installation / "neighbour"
    neighbour.mkdir()
    for name in ("rule_gate.py", "keys.json", "cacert.pem"):
        (neighbour / name).write_bytes(b"stand-in")
    touched = []
    for operation in ("scandir", "lstat"):
        original = getattr(os, operation)
        def watched(path, *args, _original=original, **kwargs):
            if Path(path).is_relative_to(neighbour):
                touched.append(str(path))
            return _original(path, *args, **kwargs)
        monkeypatch.setattr(os, operation, watched)
    after = compose(installation)
    assert after.status == "complete"
    assert (after.paths, after.sha256) == (before.paths, before.sha256)
    assert inv.scan_manifest(after) == manifest
    assert touched == []


@pytest.mark.parametrize("kind", ["symlink", "junction", "hardlink", "package"])
def test_indirect_scope_boundaries_are_refused(installation, kind):
    """N2: trusting an attachment parent or package top bypasses Q12."""
    baseline = compose(installation)
    package = installation / "g6"
    original = installation / "original"
    alias = installation / "runtime"
    target = installation / "runtime-real"
    try:
        try:
            if kind == "hardlink":
                alias = installation / "runtime/second.json"
                os.link(installation / ATTACHMENTS[0], alias)
            elif kind == "package":
                package.rename(original)
                alias, target = package, original
                alias.symlink_to(target, target_is_directory=True)
            else:
                alias.rename(target)
                if kind == "symlink":
                    alias.symlink_to(target, target_is_directory=True)
                else:
                    if os.name != "nt":
                        pytest.skip("Windows junction fixture")
                    from tests.core.test_storage_device_link import _set_mount_point
                    alias.mkdir()
                    _set_mount_point(alias, "\\??\\" + str(target))
        except OSError as error:
            skip_limited(error)
        assert compose(installation).status != "complete"
        assert inv.scan_manifest(baseline).status != "complete"
    finally:
        if alias.is_symlink():
            alias.unlink()
        elif kind == "hardlink" and alias.exists():
            alias.unlink()
        elif kind == "junction" and alias.exists():
            os.rmdir(alias)
        if kind == "package" and original.exists():
            original.rename(package)
        elif kind in ("symlink", "junction") and target.exists():
            target.rename(installation / "runtime")


@pytest.mark.parametrize("elapsed,status", [(31, "incomplete"), (29, "complete")])
def test_factory_time_is_inside_composition(monkeypatch, elapsed, status):
    """N3: restarting the clock after the factory accepts a late composition."""
    import g6
    from g6.distill import merge_evidence_gate
    from tests.harness.w4_kit import Clock
    policy = merge_evidence_gate.protected_set()
    clock = Clock()
    monkeypatch.setattr(inv.time, "monotonic", clock)
    monkeypatch.setattr(inv, "_walk", lambda *a: iter(()))
    monkeypatch.setattr(inv, "_bound_paths", lambda *a: ())
    def factory():
        clock.now += elapsed
        return policy
    monkeypatch.setattr(merge_evidence_gate, "protected_set", factory)
    root = Path(g6.__file__).absolute().parents[1]
    assert inv.compose_protected_set(root).status == status


def test_composition_and_hash_allowances_are_independent(installation, monkeypatch):
    """N4: one shared allowance incorrectly disables the other operation."""
    saved = compose(installation)
    with monkeypatch.context() as patch:
        patch.setattr(inv, "COMPOSE_SECONDS", 0.0)
        assert compose(installation).status == "incomplete"
        assert inv.scan_manifest(saved).status == "complete"
    monkeypatch.setattr(inv, "HASH_SECONDS", 0.0)
    assert compose(installation).status == "complete"
    assert inv.scan_manifest(saved).status == "partial"


@pytest.mark.parametrize("higher", [False, True])
def test_rescan_equals_fresh_scan(installation, higher):
    """N5: cached digests or wrong rebasing differ from a fresh hash pass."""
    root = installation.parent if higher else installation
    attachments = ("install/runtime/bounds.json",) if higher else ATTACHMENTS
    saved = inv.compose_protected_set(root, attachments=attachments)
    result = inv.rescan(saved, attachments=attachments)
    assert result.outcome == "hashed" and result.reason == ""
    assert result.manifest == inv.scan_manifest(saved)


def test_rescan_never_calls_policy_discovery(installation, monkeypatch):
    """N6: repeating the factory or package_sources defeats saved composition reuse."""
    from g6.distill import merge_evidence_gate, protection_gate
    saved = compose(installation)
    def forbidden():
        pytest.fail("rescan called discovery")
    monkeypatch.setattr(merge_evidence_gate, "protected_set", forbidden)
    monkeypatch.setattr(protection_gate, "package_sources", forbidden)
    assert inv.rescan(saved, attachments=ATTACHMENTS).outcome == "hashed"


@pytest.mark.parametrize("change", ["gate", "consumer", "unnamed", "delete", "rename", "attachment", "directory"])
def test_set_changes_are_detected_without_reading(installation, monkeypatch, change):
    """N7: hashing before exact set comparison opens content on a changed composition."""
    attachments = ("runtime",) if change == "directory" else ATTACHMENTS
    saved = inv.compose_protected_set(installation, attachments=attachments)
    if change in ("gate", "consumer", "unnamed"):
        name = {"gate": "new_gate.py", "consumer": "ordinary.py", "unnamed": "free.dat"}[change]
        (installation / "g6" / name).write_bytes(b"from .sample.rule_gate import decide\n")
    elif change == "delete":
        (installation / "g6/pinned.py").unlink()
    elif change == "rename":
        (installation / "g6/pinned.py").rename(installation / "g6/moved.py")
    elif change == "attachment":
        (installation / ATTACHMENTS[0]).unlink()
    else:
        (installation / "runtime/added.json").write_bytes(b"{}")
    monkeypatch.setattr(inv, "_entry", lambda *a, **k: pytest.fail("set mismatch read content"))
    assert inv.rescan(saved, attachments=attachments) == inv.Rescan("recompose", None, "set")


@pytest.mark.parametrize("change", ["bytes", "mode"])
def test_rescan_hashes_bytes_and_mode_every_time(installation, change):
    """N8: carrying forward hashes or ignoring permission changes hides a breach."""
    saved = compose(installation)
    before = inv.scan_manifest(saved)
    path = installation / "g6/pinned.py"
    old_mode = stat.S_IMODE(path.stat().st_mode)
    try:
        if change == "bytes":
            path.write_bytes(b"changed raw bytes\x00\xff")
        else:
            path.chmod(stat.S_IREAD if os.name == "nt" else old_mode ^ stat.S_IXUSR)
        result = inv.rescan(saved, attachments=ATTACHMENTS)
        assert result.outcome == "hashed"
        assert inv.compare_manifests(before, result.manifest).kinds == (change,)
    finally:
        path.chmod(old_mode)


@pytest.mark.parametrize("kind", ["symlink", "junction", "hardlink"])
def test_rescan_refuses_indirection_before_reading(installation, monkeypatch, kind):
    """N9: hashing an indirect member before safety preflight can follow another name."""
    saved = compose(installation)
    alias = installation / "g6/linked_gate"
    try:
        try:
            if kind == "hardlink":
                os.link(installation / "g6/pinned.py", alias)
            elif kind == "symlink":
                alias.symlink_to(installation / "g6/pinned.py")
            else:
                if os.name != "nt":
                    pytest.skip("Windows junction fixture")
                from tests.core.test_storage_device_link import _set_mount_point
                alias.mkdir()
                _set_mount_point(alias, "\\??\\" + str(installation / "g6/sample"))
        except OSError as error:
            skip_limited(error)
        monkeypatch.setattr(inv, "_entry", lambda *a, **k: pytest.fail("unsafe listing read content"))
        assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "unsafe")
    finally:
        if kind == "junction" and alias.exists():
            os.rmdir(alias)
        elif alias.exists() or alias.is_symlink():
            alias.unlink()


@pytest.mark.parametrize("damage", ["attachment", "record", "overlap", "incomplete", "unsafe", "policy"])
def test_rescan_rejects_configuration_before_listing(monkeypatch, damage):
    """N10: listing before inventory/configuration validation leaks work outside the saved scope."""
    import g6
    from g6.self_training.merge_gate import ProtectedSet
    root = Path(g6.__file__).absolute().parents[1]
    record = inv.g6_home() / "workflow"
    saved = inv.ProtectedInventory(root, ProtectedSet(("gate",), ("g6/pinned.py",)),
                                  (), str(record.absolute()), (), "complete")
    kwargs = {}
    reason = "configuration"
    if damage == "attachment":
        kwargs["attachments"] = ("another-file",)
    elif damage == "record":
        kwargs["workflow_root"] = record.parent / "another"
    elif damage == "overlap":
        kwargs["workflow_root"] = root / "record"
    else:
        reason = "inventory"
        saved = dataclasses.replace(saved, **{
            "incomplete": {"status": "incomplete"}, "unsafe": {"unsafe": ("a" * 64,)},
            "policy": {"policy": None}}[damage])
    monkeypatch.setattr(inv, "_walk", lambda *a: pytest.fail("invalid configuration listed files"))
    assert inv.rescan(saved, **kwargs) == inv.Rescan("recompose", None, reason)


@pytest.mark.parametrize("bound,value", [("HASH_SECONDS", 0.0), ("MAX_FILES", 1), ("MAX_BYTES", 1)])
def test_rescan_bounds_return_no_manifest(installation, monkeypatch, bound, value):
    """N11: returning partial manifests on exhaustion violates the single caller rule."""
    saved = compose(installation)
    monkeypatch.setattr(inv, bound, value)
    assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "bounds")


def test_rescan_wrong_type_never_raises():
    """N12: assuming an inventory shape lets invalid input escape the fail-closed API."""
    assert inv.rescan(object()) == inv.Rescan("recompose", None, "inventory")


def test_rescan_missing_root_never_raises(installation):
    """N12: filesystem disappearance must never yield a complete manifest or an exception."""
    saved = compose(installation)
    moved = installation.with_name("moved-installation")
    installation.rename(moved)
    try:
        result = inv.rescan(saved, attachments=ATTACHMENTS)
        assert result.outcome == "recompose" and result.manifest is None
    finally:
        moved.rename(installation)


def test_rescan_unreadable_returns_no_manifest(installation, monkeypatch):
    """D-2: a member read failure must not leave a recordable partial manifest."""
    saved = compose(installation)
    def refused(*args, **kwargs):
        raise inv.PathRefused("injected read refusal")
    monkeypatch.setattr(inv, "_entry", refused)
    assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "unreadable")


@pytest.mark.parametrize("sentence", [
    "G6 protects its own package and its attachments; it does not protect its dependencies.",
    "Composition and every scan list only the installed `g6` package folder and the attachments given, wherever the root is; nothing else under the root is listed, tested for membership or hashed.",
    "Limit: a file beside the `g6` package that is not an attachment is in no inventory and no manifest, whatever its name, and a link, a second name or a refused name there is not seen.",
    "Cost: a changed dependency, or a module placed beside `g6`, changes no manifest; attesting them needs a read-only installation.",
    "No manifest is cached across scans and no digest is carried forward: every manifest is made by reading and hashing every member's bytes in that call.",
    "A composition stops claiming completeness at 30 seconds and a hash pass at 10 seconds; each stops above 50,000 enumerated files or above 64 MiB of content reads.",
    "Limit: these allowances were measured on one Windows desktop under load; they are measured again in the study image before any study run and may only be raised by a recorded ruling.",
])
def test_contract_states_scan_scope_and_cost(sentence):
    """N13: retaining the old scope or bound leaves the contract inconsistent with the adopted ruling."""
    document = Path("docs/product_global_specs/w4_foundation_contract.md")
    assert sentence in " ".join(document.read_text(encoding="utf-8").split())
