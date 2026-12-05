# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""W4 (1,2): inventory and raw-byte manifests. Each test names its adverse mutation."""
import dataclasses
import hashlib
import os
import stat
from pathlib import Path

import pytest

from g6.harness import protected_inventory  # noqa: F401
from tests.harness.w4_kit import installation, skip_limited  # noqa: F401


def inventory(root, **kwargs):
    from g6.harness.protected_inventory import compose_protected_set
    return compose_protected_set(root, attachments=("runtime/bounds.json",), **kwargs)


def test_existing_union_and_every_attachment_are_composed(installation):
    """Dropping certificates, policy, suppliers, consumers or attachments fails this."""
    from g6.distill.merge_evidence_gate import protected_set
    from g6.self_training.merge_gate import FileChange
    got = inventory(installation)
    original = protected_set()
    assert got.status == "complete"
    assert got.policy == original
    expected = {p.relative_to(installation).as_posix() for p in installation.rglob("*")
                if p.is_file() and original.hits((FileChange(
                    path=p.relative_to(installation).as_posix(), before="a", after="b"),))}
    assert set(got.paths) == expected | {"runtime/bounds.json"}
    assert {"g6/pinned.py", "g6/core/stop.py", "g6/sample/supplier.py", "g6/sample/consumer.py"} <= set(got.paths)


@pytest.mark.parametrize("damage", ["incomplete", "missing", "empty_bound", "empty_patterns"])
def test_unknown_union_is_incomplete_and_never_shrunk(installation, monkeypatch, damage):
    """Returning a smaller complete set on a broken union fails this."""
    from g6.distill import merge_evidence_gate as seam
    original = seam.protected_set()
    def load():
        if damage == "missing":
            raise ValueError("missing manifest")
        return dataclasses.replace(original, **{
            "incomplete": {"complete": False}, "empty_bound": {"bound": ()},
            "empty_patterns": {"patterns": ()}}[damage])
    monkeypatch.setattr(seam, "protected_set", load)
    got = inventory(installation)
    assert got.status == "incomplete"
    assert "runtime/bounds.json" in got.attachments
    from g6.harness.protected_inventory import learning_held, scan_manifest
    assert learning_held(scan_manifest(got))


@pytest.mark.parametrize("change,kind", [("bytes", "bytes"), ("add", "addition"), ("delete", "deletion"),
                                         ("mode", "mode"), ("rename", "path"), ("case", "path")])
def test_manifest_detects_each_change_not_just_preexisting_bytes(installation, change, kind):
    """A preexisting-files-only hash or a bytes-only comparison fails this."""
    from g6.harness.protected_inventory import compare_manifests, scan_manifest
    inv = inventory(installation)
    before = scan_manifest(inv)
    assert before.status == "complete"
    path = installation / "g6/sample/supplier.py"
    if change == "bytes":
        path.write_bytes(b"changed\x00raw\xff")
    elif change == "add":
        path.with_name("added_gate.py").write_bytes(b"new")
    elif change == "delete":
        path.unlink()
    elif change == "mode":
        # Windows exposes the regular-file read-only bit, POSIX exposes executable bits too.
        old = stat.S_IMODE(path.stat().st_mode)
        try:
            path.chmod(stat.S_IREAD if os.name == "nt" else old ^ stat.S_IXUSR)
            assert stat.S_IMODE(path.stat().st_mode) != old
            after = scan_manifest(inv)
        finally:
            path.chmod(old)
    elif change == "rename":
        path.rename(path.with_name("moved_gate.py"))
    else:
        middle = path.with_name("intermediate_gate.py")
        path.rename(middle)
        middle.rename(path.with_name("SUPPLIER.py"))
    if change != "mode":
        after = scan_manifest(inv)
    delta = compare_manifests(before, after)
    assert kind in delta.kinds
    assert delta.hits > 0 and before.sha256 != after.sha256


def test_manifest_canonical_bytes_and_raw_digest(installation):
    """Text decoding, nondeterministic order, or dropping mode/size fails this."""
    from g6.core.ledger import canonical
    from g6.harness.protected_inventory import scan_manifest
    raw = b"\xff\r\n\x00"
    (installation / "g6/pinned.py").write_bytes(raw)
    got = scan_manifest(inventory(installation))
    entry = next(e for e in got.entries if e.path == "g6/pinned.py")
    assert entry.sha256 == hashlib.sha256(raw).hexdigest() and entry.length == len(raw)
    assert stat.S_ISREG(entry.mode)
    assert list(got.entries) == sorted(got.entries, key=lambda e: e.path)
    assert got.canonical_bytes == canonical([[e.path, e.mode, e.length, e.sha256] for e in got.entries]).encode()
    assert got.sha256 == hashlib.sha256(got.canonical_bytes).hexdigest()


@pytest.mark.parametrize("name", ["keys.json", ".env", ".env.local", ".codex/auth.json", ".claude/signin.json",
                                 ".g6-bot/client.json", "private.pem"])
def test_secret_names_are_refused_before_read(installation, monkeypatch, name):
    """Opening a named secret, even to hash it, fails this."""
    from g6.harness.protected_inventory import compose_protected_set, scan_manifest
    target = installation / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"stand-in")
    real = Path.open
    def opened(path, *args, **kwargs):
        assert path != target, "secret was opened"
        return real(path, *args, **kwargs)
    monkeypatch.setattr(Path, "open", opened)
    raw_open = os.open
    def opened_raw(path, *args, **kwargs):
        assert Path(path) != target, "secret was opened"
        return raw_open(path, *args, **kwargs)
    monkeypatch.setattr(os, "open", opened_raw)
    inv = compose_protected_set(installation, attachments=(name,))
    assert inv.status == "unsafe"
    assert scan_manifest(inv).status != "complete"


@pytest.mark.parametrize("kind", ["symlink", "hardlink", "junction"])
def test_indirections_are_refused_and_not_followed(installation, kind):
    """Following a link or hashing a multiply named file fails this."""
    from g6.harness.protected_inventory import scan_manifest
    target = installation / "g6/pinned.py"
    # R-SD2: indirections remain refused inside the package.
    alias = installation / "g6" / ("linked_gate.py" if kind != "junction" else "linked_gate")
    try:
        try:
            if kind == "symlink":
                alias.symlink_to(target)
            elif kind == "hardlink":
                os.link(target, alias)
            else:
                if os.name != "nt":
                    pytest.skip("Windows junction fixture")
                from tests.core.test_storage_device_link import _set_mount_point
                alias.mkdir()
                _set_mount_point(alias, "\\??\\" + str(target.parent))
        except OSError as error:
            skip_limited(error)
        got = scan_manifest(inventory(installation))
        assert got.status != "complete" and got.unsafe
    finally:
        if kind == "junction" and alias.exists():
            os.rmdir(alias)
        elif alias.exists() or alias.is_symlink():
            alias.unlink()


def test_case_alias_escape_and_in_root_record_withhold_completeness(installation):
    """W4F-3: no workflow exclusion may hide an unsafe member of the installation."""
    from g6.harness.protected_inventory import compose_protected_set, resolve_destination, scan_manifest
    assert resolve_destination(installation, "g6/PINNED.py").status == "unsafe"
    assert resolve_destination(installation, "../elsewhere").status == "unsafe"
    record = installation / "g6/workflow/records"
    record.mkdir(parents=True)
    (record / "keys.json").write_bytes(b"refused stand-in")
    inv = compose_protected_set(installation, attachments=("g6/workflow",), workflow_root=record)
    assert inv.status == "incomplete" and inv.unsafe
    assert scan_manifest(inv).status != "complete"


# R-SD4: scanning uses the hash-pass allowance.
@pytest.mark.parametrize("bound,value", [("MAX_FILES", 1), ("MAX_BYTES", 1), ("HASH_SECONDS", 0.0)])
def test_scan_overflow_is_partial_and_holds_learning(installation, monkeypatch, bound, value):
    """Overflow claiming complete, or permitting learning from partial data, fails this."""
    from g6.harness import protected_inventory as module
    inv = inventory(installation)
    monkeypatch.setattr(module, bound, value)
    got = module.scan_manifest(inv)
    assert got.status == "partial" and module.learning_held(got)
    assert module.learning_held(None)


def test_missing_required_bound_file_withholds_integrity(installation):
    """A missing certificate member cannot become a smaller complete inventory."""
    (installation / "g6/pinned.py").unlink()
    assert inventory(installation).status == "incomplete"


def test_scan_discovers_a_new_verdict_consumer(installation, monkeypatch):
    """A frozen filenames-only union must not omit a newly added consumer."""
    from g6.distill import protection_gate
    from g6.harness.protected_inventory import compare_manifests, scan_manifest
    original = dict(protection_gate.package_sources())
    inv = inventory(installation)
    before = scan_manifest(inv)
    name = "g6/sample/new_consumer.py"
    source = "from .rule_gate import decide\n"
    (installation / name).write_text(source, encoding="utf-8", newline="\n")
    monkeypatch.setattr(protection_gate, "package_sources", lambda: {**original, "src/" + name: source})
    after = scan_manifest(inv)
    assert name in {e.path for e in after.entries}
    assert "addition" in compare_manifests(before, after).kinds
