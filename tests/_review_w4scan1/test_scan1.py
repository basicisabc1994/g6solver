# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review 1 of the W4 scan cost change (b544ee36). No model, no host program, no network.

Each finding test is named test_finding_*; each control or check is named test_control_* / test_check_*.
"""
import dataclasses
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.harness.w4_kit import installation  # noqa: F401

ATTACHMENTS = ("runtime/bounds.json",)


def _inv():
    from g6.harness import protected_inventory
    return protected_inventory


def _compose(root, attachments=ATTACHMENTS, **kwargs):
    return _inv().compose_protected_set(root, attachments=attachments, **kwargs)


def _contract():
    document = Path(__file__).resolve().parents[2] / "docs/product_global_specs/w4_foundation_contract.md"
    return " ".join(document.read_text(encoding="utf-8").split())


def _junction(link: Path, target: Path):
    """A Windows junction (no privilege needed); skip elsewhere."""
    if os.name != "nt":
        pytest.skip("Windows junction fixture")
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True)
    if done.returncode:
        pytest.skip(f"junction not made: {done.stdout} {done.stderr}")


def _unjunction(link: Path):
    if link.exists() or os.path.lexists(link):
        os.rmdir(link)                       # removes the junction only, never its target's contents


# -- F1: a contract sentence the code no longer does ------------------------------------------------------------------

SENTENCE_219 = ("Limit: a folder renamed or moved into the installation is classified by its two endpoints, so the "
                "classifier does not see what the folder brings; the next manifest shows the additions.")
# LEAD NOTE 2026-12-01 (F1): the lead kept the sentence above and added this one after it.
SENTENCE_F1 = ("A folder moved beside the `g6` package, not into it or an attachment, is in no manifest (see the scope "
               "Limit above).")


def test_finding_a_folder_moved_into_the_installation_is_not_in_the_next_manifest(installation, tmp_path):
    """Contract (protection observation section): '... the next manifest shows the additions.' Since SD-2 a folder
    moved into the installation root beside `g6` is never listed, so the next manifest is identical."""
    inv = _inv()
    assert SENTENCE_219 in _contract()
    saved = _compose(installation)
    before = inv.scan_manifest(saved)
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    (incoming / "rule_gate.py").write_bytes(b"def decide():\n    return False\n")
    incoming.rename(installation / "incoming")
    after = inv.scan_manifest(saved)
    assert after.status == "complete"
    # LEAD NOTE 2026-12-01 (F1): a folder moved beside the package is in no manifest by the scope rule; the contract now says so.
    assert not inv.compare_manifests(before, after).kinds and SENTENCE_F1 in _contract()


def test_control_a_folder_moved_into_the_package_is_in_the_next_manifest(installation, tmp_path):
    inv = _inv()
    saved = _compose(installation)
    before = inv.scan_manifest(saved)
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    (incoming / "rule_gate.py").write_bytes(b"def decide():\n    return False\n")
    incoming.rename(installation / "g6" / "incoming")
    after = inv.scan_manifest(saved)
    assert "addition" in inv.compare_manifests(before, after).kinds
    assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "set")


# -- Q12 at and below g6, with junctions (the change's own N2 package case needs symlink privilege) ---------------------

def test_check_the_package_folder_replaced_by_a_junction_is_refused_everywhere(installation):
    inv = _inv()
    saved = _compose(installation)
    assert saved.status == "complete" and inv.rescan(saved, attachments=ATTACHMENTS).outcome == "hashed"   # control
    package, real = installation / "g6", installation / "g6-real"
    package.rename(real)
    try:
        _junction(package, real)
        assert _compose(installation).status != "complete"
        assert inv.scan_manifest(saved).status != "complete"
        got = inv.rescan(saved, attachments=ATTACHMENTS)
        assert got.outcome == "recompose" and got.manifest is None and got.reason == "unsafe", got
    finally:
        _unjunction(package)
        real.rename(package)


def test_check_a_directory_attachment_replaced_by_a_junction_is_refused(installation):
    inv = _inv()
    saved = _compose(installation, attachments=("runtime",))
    assert saved.status == "complete" and inv.rescan(saved, attachments=("runtime",)).outcome == "hashed"  # control
    runtime, real = installation / "runtime", installation / "runtime-real"
    runtime.rename(real)
    try:
        _junction(runtime, real)
        assert _compose(installation, attachments=("runtime",)).status != "complete"
        assert inv.scan_manifest(saved).status != "complete"
        assert inv.rescan(saved, attachments=("runtime",)).outcome == "recompose"
    finally:
        _unjunction(runtime)
        real.rename(runtime)


def test_check_a_junction_beside_g6_into_the_package_is_not_seen_but_a_hard_link_beside_g6_is(installation):
    """SD-2's stated limit (a link beside g6 is not seen), and the second-name rule still reaching a member whose
    second name lives beside g6 (the member's own link count)."""
    inv = _inv()
    saved = _compose(installation)
    alias = installation / "alias"
    _junction(alias, installation / "g6" / "sample")
    try:
        assert _compose(installation).status == "complete"                # stated limit: not seen
        assert inv.rescan(saved, attachments=ATTACHMENTS).outcome == "hashed"
    finally:
        _unjunction(alias)
    second = installation / "pinned_alias.py"
    os.link(installation / "g6" / "pinned.py", second)
    try:
        assert _compose(installation).status == "unsafe"
        assert inv.scan_manifest(saved).status != "complete"
        assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "unsafe")
    finally:
        second.unlink()


# -- rescan: same bytes only ------------------------------------------------------------------------------------------

def test_check_rescan_sees_a_same_size_rewrite_with_mtime_restored(installation):
    inv = _inv()
    saved = _compose(installation)
    baseline = inv.rescan(saved, attachments=ATTACHMENTS).manifest
    path = installation / "g6" / "core" / "stop.py"
    old = os.stat(path)
    path.write_bytes(b"x = 9\n")                                         # same length as "x = 1\n"
    os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns))
    got = inv.rescan(saved, attachments=ATTACHMENTS)
    assert got.outcome == "hashed"
    assert inv.compare_manifests(baseline, got.manifest).kinds == ("bytes",)


def test_check_a_member_replaced_by_a_folder_of_the_same_name_is_a_set_change(installation):
    inv = _inv()
    saved = _compose(installation)
    (installation / "g6/core/stop.py").unlink()
    (installation / "g6/core/stop.py").mkdir()
    (installation / "g6/core/stop.py/inner.txt").write_bytes(b"x")
    assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "set")


def test_check_a_swapped_saved_inventory_cannot_pass_as_the_baseline(installation):
    """A saved composition swapped for another policy still hashes, but its set digest differs from the baseline's;
    one with a member left out of `paths` answers `set`."""
    from g6.self_training.merge_gate import ProtectedSet
    inv = _inv()
    saved = _compose(installation)
    baseline = inv.scan_manifest(saved)
    swapped = dataclasses.replace(saved, policy=ProtectedSet(saved.policy.patterns + ("zz-extra",), saved.policy.bound))
    got = inv.rescan(swapped, attachments=ATTACHMENTS)
    assert got.outcome == "hashed" and got.manifest.entries == baseline.entries
    assert got.manifest.set_sha256 != baseline.set_sha256
    assert inv.learning_held(got.manifest, baseline=baseline)
    shrunk = dataclasses.replace(saved, paths=tuple(p for p in saved.paths if p != "g6/core/stop.py"))
    assert inv.rescan(shrunk, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "set")
    unchanged = inv.rescan(saved, attachments=ATTACHMENTS)
    assert unchanged.manifest == baseline and not inv.learning_held(unchanged.manifest, baseline=baseline)  # control


# -- bounds: exactly at the value completes, one above does not -------------------------------------------------------

def _listed(installation):
    inv = _inv()
    return list(inv._enumerate(installation, ATTACHMENTS, inv._Scan()))


def test_check_rescan_file_bound_is_above_not_at(installation, monkeypatch):
    inv = _inv()
    saved = _compose(installation)
    count = len(_listed(installation))
    monkeypatch.setattr(inv, "MAX_FILES", count)
    assert inv.rescan(saved, attachments=ATTACHMENTS).outcome == "hashed"
    monkeypatch.setattr(inv, "MAX_FILES", count - 1)
    assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "bounds")


def test_check_rescan_byte_bound_is_above_not_at(installation, monkeypatch):
    inv = _inv()
    saved = _compose(installation)
    total = inv.rescan(saved, attachments=ATTACHMENTS).manifest.bytes
    monkeypatch.setattr(inv, "MAX_BYTES", total)
    assert inv.rescan(saved, attachments=ATTACHMENTS).outcome == "hashed"
    monkeypatch.setattr(inv, "MAX_BYTES", total - 1)
    assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "bounds")


def test_check_composition_file_bound_applies_to_the_enumeration_including_the_attachment(installation, monkeypatch):
    inv = _inv()
    count = len(_listed(installation))                 # package files plus the one file attachment
    monkeypatch.setattr(inv, "MAX_FILES", count)
    assert _compose(installation).status == "complete"
    monkeypatch.setattr(inv, "MAX_FILES", count - 1)
    assert _compose(installation).status == "incomplete"


def test_check_hash_clock_covers_the_factory_in_scan_manifest(installation, monkeypatch):
    from g6.distill import merge_evidence_gate
    from tests.harness.w4_kit import Clock
    inv = _inv()
    saved = _compose(installation)
    policy = merge_evidence_gate.protected_set()
    clock = Clock()
    monkeypatch.setattr(inv.time, "monotonic", clock)

    def factory(step):
        def made():
            clock.now += step
            return policy
        return made
    monkeypatch.setattr(merge_evidence_gate, "protected_set", factory(9.0))
    assert inv.scan_manifest(saved).status == "complete"                # control
    monkeypatch.setattr(merge_evidence_gate, "protected_set", factory(10.0))
    assert inv.scan_manifest(saved).status == "partial"


def test_check_rescan_clock_starts_at_entry(installation, monkeypatch):
    """A rescan whose configuration checks alone use the allowance answers bounds, not hashed."""
    from tests.harness.w4_kit import Clock
    inv = _inv()
    saved = _compose(installation)
    clock = Clock()
    monkeypatch.setattr(inv.time, "monotonic", clock)
    real = inv.resolve_destination

    def slow(root, raw):
        clock.now += 10.0
        return real(root, raw)
    monkeypatch.setattr(inv, "resolve_destination", slow)
    got = inv.rescan(saved, attachments=ATTACHMENTS)
    assert got == inv.Rescan("recompose", None, "bounds"), got


def test_check_rescan_never_raises_on_a_forged_shape(installation):
    inv = _inv()
    saved = _compose(installation)
    for forged in (dataclasses.replace(saved, root="not-a-path"), dataclasses.replace(saved, paths=None),
                   dataclasses.replace(saved, attachments=None), dataclasses.replace(saved, workflow_root=None)):
        got = inv.rescan(forged, attachments=ATTACHMENTS)
        assert got.outcome == "recompose" and got.manifest is None, (forged, got)


def test_check_rescan_does_not_import_the_policy_factory_module(installation, monkeypatch):
    import sys
    inv = _inv()
    saved = _compose(installation)
    monkeypatch.delitem(sys.modules, "g6.distill.merge_evidence_gate")
    got = inv.rescan(saved, attachments=ATTACHMENTS)
    assert got.outcome == "hashed"
    assert "g6.distill.merge_evidence_gate" not in sys.modules


# -- gap tests: each pins a stated rule whose line survived a single-line mutation ------------------------------------

@pytest.fixture
def outside_record(tmp_path_factory, monkeypatch):
    home = tmp_path_factory.mktemp("g6home")
    monkeypatch.setenv("G6_HOME", str(home))
    return home / "workflow"


def test_gap_a_file_reached_by_two_listings_counts_once(installation, outside_record, monkeypatch):
    """Brief R-SD2: a file 'counts once toward the file bound'; contract: counts stop only above their values. A
    directory attachment that holds the package lists g6's files twice; they must count once (kills M03)."""
    inv = _inv()
    root, attachments = installation.parent, ("install",)
    distinct = sum(1 for p in installation.rglob("*") if p.is_file())
    monkeypatch.setattr(inv, "MAX_FILES", distinct)
    saved = inv.compose_protected_set(root, attachments=attachments, workflow_root=outside_record)
    assert saved.status == "complete", saved
    assert inv.rescan(saved, attachments=attachments, workflow_root=outside_record).outcome == "hashed"
    monkeypatch.setattr(inv, "MAX_FILES", distinct - 1)                                     # control
    assert inv.rescan(saved, attachments=attachments, workflow_root=outside_record).reason == "bounds"


def test_gap_a_running_package_outside_the_saved_root_is_configuration(installation, outside_record, tmp_path_factory):
    """Contract rescan step 2: 'Require the running package inside the saved root. Otherwise return configuration,
    before any listing.' (kills M17, which answers unreadable after listing)."""
    inv = _inv()
    saved = _compose(installation, attachments=())
    assert saved.status == "complete" and inv.rescan(saved).outcome == "hashed"            # control
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    forged = dataclasses.replace(saved, root=elsewhere)
    assert inv.rescan(forged, attachments=()) == inv.Rescan("recompose", None, "configuration")


def test_gap_immediate_bytecode_does_not_change_the_rescan_set(installation, outside_record):
    """Contract rescan step 4: '... excluding only immediate generated bytecode' (kills M19)."""
    inv = _inv()
    saved = _compose(installation)
    cache = installation / "g6" / "__pycache__"
    cache.mkdir()
    (cache / "pinned.cpython-312.pyc").write_bytes(b"\x00" * 16)
    got = inv.rescan(saved, attachments=ATTACHMENTS)
    assert got.outcome == "hashed", got
    deeper = cache / "deeper"
    deeper.mkdir()
    (deeper / "x.pyc").write_bytes(b"\x00")                                                  # control: not immediate
    assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "set")


def test_gap_a_removed_empty_directory_attachment_is_a_set_change(installation, outside_record):
    """Contract rescan step 4: 'an attachment neither found nor a directory returns set' (kills M20). Without it a
    rescan hashes a complete manifest equal to the baseline while scan_manifest says partial."""
    inv = _inv()
    attachments = (*ATTACHMENTS, "runtime/empty")
    (installation / "runtime/empty").mkdir()
    saved = _compose(installation, attachments=attachments)
    assert saved.status == "complete"
    (installation / "runtime/empty").rmdir()
    assert inv.scan_manifest(saved).status == "partial"                                     # control
    assert inv.rescan(saved, attachments=attachments) == inv.Rescan("recompose", None, "set")


def test_gap_a_late_return_after_the_last_read_is_bounds(installation, outside_record, monkeypatch):
    """Contract: one clock from entry to return; time stops at its value (kills M21)."""
    from tests.harness.w4_kit import Clock
    inv = _inv()
    saved = _compose(installation)
    clock = Clock()
    monkeypatch.setattr(inv.time, "monotonic", clock)
    real, calls = inv._entry, []

    def late(*args, **kwargs):
        entry = real(*args, **kwargs)
        calls.append(entry.path)
        if len(calls) == len(saved.paths):
            clock.now += 10.0
        return entry
    monkeypatch.setattr(inv, "_entry", late)
    assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "bounds")


def test_gap_a_record_root_enclosing_the_root_is_configuration(installation, outside_record):
    """Contract rescan step 2: the workflow identity must 'not overlap the root' (kills M22)."""
    inv = _inv()
    saved = _compose(installation)
    above = installation.parent
    forged = dataclasses.replace(saved, workflow_root=str(above.absolute()))
    got = inv.rescan(forged, attachments=ATTACHMENTS, workflow_root=above)
    assert got == inv.Rescan("recompose", None, "configuration"), got


def test_check_a_tree_copy_outside_the_root_is_cleaned(tmp_path):
    """Self-check of this file's helpers: a junction removal leaves its target intact."""
    target = tmp_path / "target"
    target.mkdir()
    (target / "keep.txt").write_bytes(b"k")
    link = tmp_path / "link"
    _junction(link, target)
    _unjunction(link)
    assert (target / "keep.txt").read_bytes() == b"k" and not os.path.lexists(link)
    shutil.rmtree(target)
