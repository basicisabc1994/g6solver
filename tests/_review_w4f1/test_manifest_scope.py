# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review w4f1: what a complete manifest leaves out, and whether the running installation can have one."""
import importlib.util
import os
import sys
import time
from pathlib import Path

import pytest

from tests.harness.w4_kit import installation  # noqa: F401


def _contract():
    """The contract's words with line breaks folded, so a wrapped sentence still matches."""
    document = Path(__file__).resolve().parents[2] / "docs/product_global_specs/w4_foundation_contract.md"
    return " ".join(document.read_text(encoding="utf-8").split())


def _compose(root, **kwargs):
    from g6.harness.protected_inventory import compose_protected_set
    return compose_protected_set(root, attachments=("runtime/bounds.json",), **kwargs)


# -- controls ---------------------------------------------------------------------------------------------------------

def test_control_a_changed_protected_byte_is_seen_and_holds_learning(installation):
    from g6.harness.protected_inventory import compare_manifests, learning_held, scan_manifest
    inv = _compose(installation)
    before = scan_manifest(inv)
    assert before.status == "complete" and not learning_held(scan_manifest(inv), baseline=before)
    (installation / "g6/core/stop.py").write_bytes(b"x = 2\n")
    after = scan_manifest(inv)
    assert "bytes" in compare_manifests(before, after).kinds and learning_held(after, baseline=before)


def test_control_an_attachment_under_the_excluded_record_withholds_completeness(installation):
    from g6.harness.protected_inventory import compose_protected_set
    record = installation / "g6" / "core"
    got = compose_protected_set(installation, attachments=("g6/core/stop.py",), workflow_root=record)
    assert got.status == "incomplete"


def test_control_the_running_installation_is_complete_once_the_time_bound_is_lifted(monkeypatch):
    """Shows the only obstacle in the finding below is the fixed two seconds: every file is listed, read and hashed."""
    import g6
    from g6.harness import protected_inventory as module
    root = Path(g6.__file__).resolve().parents[1]
    # LEAD NOTE 2026-11-30 (SD-4): the one time bound became two allowances; this control lifts both.
    monkeypatch.setattr(module, "COMPOSE_SECONDS", 3600.0)
    monkeypatch.setattr(module, "HASH_SECONDS", 3600.0)
    inv = module.compose_protected_set(root)
    assert inv.status == "complete" and inv.paths
    manifest = module.scan_manifest(inv)
    assert manifest.status == "complete" and len(manifest.entries) == len(inv.paths)
    assert manifest.bytes < module.MAX_BYTES and len(manifest.entries) < module.MAX_FILES


# -- finding M1: the excluded record root swallows protected members, and the manifest stays complete -------------------

def test_a_record_root_that_holds_protected_members_cannot_leave_a_complete_manifest(installation):
    """An attachment under the excluded root makes the inventory incomplete (control above); a member of the
    existing union under it does not, so its bytes change unseen and learning is not held."""
    from g6.harness.protected_inventory import compare_manifests, learning_held, scan_manifest
    plain = _compose(installation)
    assert plain.protects("g6/core/stop.py") and "g6/core/stop.py" in plain.paths
    inv = _compose(installation, workflow_root=installation / "g6" / "core")
    before = scan_manifest(inv)
    (installation / "g6/core/stop.py").write_bytes(b"def engaged():\n    return False\n")
    after = scan_manifest(inv)
    seen = compare_manifests(before, after).kinds
    assert inv.status != "complete" or seen, (inv.status, before.status, after.status, seen)
    assert learning_held(after, baseline=before)


def test_g6_home_inside_the_installation_cannot_silently_drop_union_members(installation, monkeypatch):
    """Same, through the default: nobody passed a record root; G6_HOME alone picks what is left out."""
    import g6
    from g6.distill import protection_gate
    from g6.harness.protected_inventory import learning_held, scan_manifest
    member = installation / "g6" / "workflow" / "rule_gate.py"
    member.parent.mkdir()
    member.write_text("x = 1\n", encoding="utf-8", newline="\n")
    sources = dict(protection_gate.package_sources())
    sources["src/g6/workflow/rule_gate.py"] = "x = 1\n"
    monkeypatch.setattr(protection_gate, "package_sources", lambda: sources)
    monkeypatch.delenv("G6_HOME", raising=False)
    outside = _compose(installation)
    assert "g6/workflow/rule_gate.py" in outside.paths                       # a member of the union
    monkeypatch.setenv("G6_HOME", str(Path(g6.__file__).parent))
    inv = _compose(installation)
    before = scan_manifest(inv)
    member.write_bytes(b"x = 2\n")
    after = scan_manifest(inv)
    assert inv.status != "complete" or learning_held(after, baseline=before), (inv.status, inv.workflow_root)


# -- finding M2: on the real installation the fixed bound is never met (Windows) ----------------------------------------

def test_the_running_installation_can_be_attested_within_the_fixed_bound():
    """The contract names ``src`` as the root for this layout. Composition and each scan stop at two seconds."""
    import g6
    from g6.harness import protected_inventory as module
    root = Path(g6.__file__).resolve().parents[1]
    started = time.monotonic()
    inv = module.compose_protected_set(root)
    composed = time.monotonic() - started
    manifest = module.scan_manifest(inv)
    assert (inv.status, manifest.status) == ("complete", "complete"), (
        inv.status, manifest.status, len(manifest.entries), round(composed, 1), round(time.monotonic() - started, 1))


# -- finding M5 (limit to state): a link ABOVE the root makes every inventory incomplete --------------------------------

def test_an_installation_reached_through_a_linked_ancestor_is_a_stated_limit(installation, monkeypatch, tmp_path):
    """Nothing inside the installation is a link. The folder it is reached through is one (a junction here; a
    symbolic link to a home or temporary folder elsewhere). Python names the package by the path it was imported
    from, so the root has to be spelled the same way, and every ancestor of that spelling is refused."""
    import g6
    if os.name != "nt":
        pytest.skip("Windows junction fixture")
    from tests.core.test_storage_device_link import _set_mount_point
    reached = tmp_path / "reached"
    reached.mkdir()
    try:
        _set_mount_point(reached, "\\??\\" + str(installation.parent))      # an ancestor of the root, not the root
    except OSError as error:
        pytest.skip(f"sandbox-limited: {type(error).__name__}")
    try:
        assert _compose(installation).status == "complete"                   # control: the same files, named directly
        linked = reached / installation.name
        assert os.path.samefile(linked, installation)
        monkeypatch.setattr(g6, "__file__", str(linked / "g6" / "__init__.py"))
        through = _compose(linked)                                          # the root spelled as Python imported it
        resolved = _compose(installation)                                   # the root spelled link-free
        # LEAD NOTE 2026-11-30 (ruling W4F-12): a stated limit, not a repair. The reviewer asserted that one of
        # the two spellings is complete; the lead ruled that links above the root stay refused in this stage and
        # that the contract says what that costs. The test now pins both.
        assert (through.status, resolved.status) == ("incomplete", "incomplete")
        assert "Limit: an installation reached through a link in any folder above its root" in _contract()
    finally:
        os.rmdir(reached)


# -- finding M3: bytecode the interpreter runs in place of a hashed source is outside every manifest ------------------

def test_a_planted_bytecode_file_that_replaces_a_protected_module_changes_no_manifest(installation):
    """``__pycache__`` is left out by rule. Its file is what the interpreter executes when its header matches the
    source's size and modification time, which the source keeps."""
    from importlib._bootstrap_external import _code_to_timestamp_pyc
    from g6.harness.protected_inventory import compare_manifests, learning_held, scan_manifest
    source = installation / "g6" / "pinned.py"
    inv = _compose(installation)
    before = scan_manifest(inv)
    found = source.stat()
    cache = source.parent / "__pycache__"
    cache.mkdir()
    planted = cache / f"pinned.{sys.implementation.cache_tag}.pyc"
    planted.write_bytes(_code_to_timestamp_pyc(compile("x = 2\n", str(source), "exec"),
                                               int(found.st_mtime), found.st_size))
    spec = importlib.util.spec_from_file_location("review_w4f1_pinned_probe", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert source.read_bytes() == b"x = 1\n" and module.x == 2          # the protected module now behaves otherwise
    after = scan_manifest(inv)
    assert after.status == "complete"
    # LEAD NOTE 2026-11-30 (ruling W4F-11): a stated limit, not a repair. A first import writes such a file
    # in ordinary use, so a manifest over cache files would report a breach for nothing. The reviewer asserted
    # that the manifest changes; the test now pins the limit and that the contract states it.
    assert not compare_manifests(before, after).kinds
    assert not learning_held(after, baseline=before)
    assert "Limit: bytecode planted beside a protected source can run in its place" in _contract()


# -- finding M4: sign-in and key names the name policy does not know are opened and hashed --------------------------------

@pytest.mark.parametrize("name", [".credentials.json", "id_ecdsa", "secrets.json"])
def test_other_common_secret_names_are_refused_before_read(installation, monkeypatch, name):
    """Same shape as the change's own test_secret_names_are_refused_before_read, for names it leaves out:
    Claude Code keeps its sign-in in ``.credentials.json``; ``id_ecdsa`` is the third common OpenSSH key name."""
    from g6.harness.protected_inventory import compose_protected_set, scan_manifest
    holder = installation / "runtime" / "attached"
    holder.mkdir()
    target = holder / name
    target.write_bytes(b"stand-in")
    opened = []
    raw_open = os.open

    def watched(path, *args, **kwargs):
        if Path(path) == target:
            opened.append(str(path))
        return raw_open(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", watched)
    inv = compose_protected_set(installation, attachments=("runtime/attached",))
    manifest = scan_manifest(inv)
    assert not opened, "the file was opened and hashed"
    assert all(not e.path.endswith(name) for e in manifest.entries)
