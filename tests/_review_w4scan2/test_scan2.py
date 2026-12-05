# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review 2 of the W4 scan cost change (afbc78c1). No model, no host program, no network.

Finding tests are named test_finding_*; controls and checks are test_control_* / test_check_*.
"""
import dataclasses
import os
import subprocess
from pathlib import Path

import pytest

# Captured at collection, before any fixture replaces it: the real factory input reader.
from g6.distill.protection_gate import package_sources as REAL_PACKAGE_SOURCES
from tests.harness.w4_kit import installation  # noqa: F401

ATTACHMENTS = ("runtime/bounds.json",)
MIB = 1024 * 1024


def _inv():
    from g6.harness import protected_inventory
    return protected_inventory


def _compose(root, attachments=ATTACHMENTS, **kwargs):
    return _inv().compose_protected_set(root, attachments=attachments, **kwargs)


def _fill(path: Path, size: int):
    line = b"# " + b"x" * 1021 + b"\n"                   # 1 KiB comment lines, a valid Python source
    with open(path, "wb") as handle:
        handle.writelines(line for _ in range(size // len(line)))


def _junction(link: Path, target: Path):
    if os.name != "nt":
        pytest.skip("Windows junction fixture")
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=False,
                          capture_output=True, text=True)
    if done.returncode:
        pytest.skip(f"junction not made: {done.stdout} {done.stderr}")


# -- A: rescan and scan_manifest draw on the byte allowance differently ------------------------------------------------

def test_finding_rescan_hashes_a_manifest_that_scan_manifest_cannot_complete(installation):
    """Contract (rescan paragraph): 'For an unchanged installation whose regular-file set equals the saved members, its
    manifest equals scan_manifest(inventory) as a value, including set digest, entries, status and unsafe names.'
    scan_manifest charges discovery reads (.py and certificate.json) and hashing to one 64 MiB allowance; rescan charges
    only hashing. A package whose sources pass half the allowance composes complete, rescans `hashed`, and is `partial`
    to scan_manifest."""
    inv = _inv()
    _fill(installation / "g6" / "big_gate.py", 34 * MIB)
    saved = _compose(installation)
    assert saved.status == "complete" and "g6/big_gate.py" in saved.paths
    got = inv.rescan(saved, attachments=ATTACHMENTS)
    assert got.outcome == "hashed" and got.manifest.status == "complete"
    scanned = inv.scan_manifest(saved)
    # LEAD NOTE 2026-12-01 (A1): the lead stated this in the contract; the code is unchanged.
    contract = " ".join(Path("docs/product_global_specs/w4_foundation_contract.md").read_text(encoding="utf-8").split())
    assert ("For an unchanged installation whose regular-file set equals the saved members, its manifest equals "
            "`scan_manifest(inventory)` as a value, including set digest, entries, status and unsafe names, when "
            "`scan_manifest` is within its allowances (its discovery reads also draw on the byte allowance, so above "
            "about 32 MiB of sources it is `partial` while `rescan` hashes).") in contract, (scanned.status,
                                                                                      len(scanned.entries))


def test_control_rescan_equals_scan_manifest_below_half_the_byte_allowance(installation):
    inv = _inv()
    _fill(installation / "g6" / "big_gate.py", 1 * MIB)
    saved = _compose(installation)
    got = inv.rescan(saved, attachments=ATTACHMENTS)
    assert got.outcome == "hashed" and got.manifest == inv.scan_manifest(saved)


def test_check_the_divergence_still_holds_learning(installation):
    """The consequence is availability, not a false 'same': a partial baseline holds learning against any rescan."""
    inv = _inv()
    _fill(installation / "g6" / "big_gate.py", 34 * MIB)
    saved = _compose(installation)
    baseline = inv.scan_manifest(saved)
    assert baseline.status == "partial"
    current = inv.rescan(saved, attachments=ATTACHMENTS).manifest
    assert current is not None and inv.learning_held(current, baseline=baseline)


# -- B (pre-existing, Windows): an upper-case source with a second name reaches the factory ----------------------------

def _real_factory_inputs(installation, monkeypatch):
    from g6.distill import protection_gate
    read = []

    def spy():
        sources = REAL_PACKAGE_SOURCES()
        read.extend(sources)
        return sources
    # package_sources lists Path(__file__).resolve().parents[1]: point it at the fixture's package.
    monkeypatch.setattr(protection_gate, "__file__", str(installation / "g6" / "distill" / "protection_gate.py"))
    monkeypatch.setattr(protection_gate, "package_sources", spy)
    return read


def test_finding_preexisting_an_upper_case_source_with_a_second_name_is_read_by_the_factory(installation, tmp_path,
                                                                                            monkeypatch):
    """Contract: 'Secret names are refused before content reads of protected members, attachments and discovery
    inputs' and 'The second-name refusal in composition and scanning applies to ... discovery inputs'. The real
    factory lists `rglob('*.py')`, which matches `.PY` on Windows; the preflight tests `endswith('.py')`."""
    if os.name != "nt":
        pytest.skip("pathlib glob is case-insensitive only on Windows")
    read = _real_factory_inputs(installation, monkeypatch)
    outside = tmp_path / "elsewhere.txt"
    outside.write_bytes(b"x = 1\n")
    os.link(outside, installation / "g6" / "linked.PY")
    got = _compose(installation)
    assert "src/g6/linked.PY" not in read, got.status


def test_control_a_lower_case_source_with_a_second_name_never_reaches_the_factory(installation, tmp_path, monkeypatch):
    read = _real_factory_inputs(installation, monkeypatch)
    outside = tmp_path / "elsewhere.txt"
    outside.write_bytes(b"x = 1\n")
    os.link(outside, installation / "g6" / "linked.py")
    got = _compose(installation)
    assert got.status == "unsafe" and read == []


def test_control_the_real_factory_reader_composes_the_fixture(installation, monkeypatch):
    read = _real_factory_inputs(installation, monkeypatch)
    got = _compose(installation)
    assert got.status == "complete" and "src/g6/sample/rule_gate.py" in read


# -- checks: configuration, set and swap rules that hold ---------------------------------------------------------------

def test_check_attachment_order_duplicates_and_absolute_spelling_still_hash(installation):
    inv = _inv()
    extra = installation / "runtime" / "stop.json"
    extra.write_bytes(b"{}\n")
    attachments = ("runtime/stop.json", "runtime/bounds.json")
    saved = _compose(installation, attachments=attachments)
    assert saved.status == "complete"
    same = ("runtime/bounds.json", str(extra.absolute()), "runtime/bounds.json")
    assert inv.rescan(saved, attachments=same).outcome == "hashed"
    assert inv.rescan(saved, attachments=("runtime/bounds.json",)).reason == "configuration"      # control


def test_check_a_case_variant_attachment_is_configuration(installation):
    if os.name != "nt":
        pytest.skip("case-insensitive volume")
    inv = _inv()
    saved = _compose(installation)
    assert inv.rescan(saved, attachments=ATTACHMENTS).outcome == "hashed"                          # control
    assert inv.rescan(saved, attachments=("Runtime/bounds.json",)).reason == "configuration"


def test_check_a_file_attachment_replaced_by_a_folder_is_a_set_change(installation):
    inv = _inv()
    saved = _compose(installation)
    target = installation / "runtime" / "bounds.json"
    target.unlink()
    target.mkdir()
    (target / "inner.json").write_bytes(b"{}\n")
    assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "set")


def test_check_a_directory_attachment_replaced_by_a_file_is_a_set_change(installation):
    inv = _inv()
    saved = _compose(installation, attachments=("runtime",))
    assert inv.rescan(saved, attachments=("runtime",)).outcome == "hashed"                          # control
    (installation / "runtime" / "bounds.json").unlink()
    (installation / "runtime").rmdir()
    (installation / "runtime").write_bytes(b"{}\n")
    assert inv.rescan(saved, attachments=("runtime",)) == inv.Rescan("recompose", None, "set")


def test_check_a_sourceless_bytecode_file_in_the_package_is_a_set_change(installation):
    """Python imports g6/x.pyc with no source beside it; only immediate __pycache__ bytecode is left out."""
    inv = _inv()
    saved = _compose(installation)
    (installation / "g6" / "evil.pyc").write_bytes(b"\x00" * 16)
    assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "set")


def test_check_a_junction_cache_folder_in_the_package_is_unsafe(installation, tmp_path):
    inv = _inv()
    saved = _compose(installation)
    elsewhere = tmp_path / "cache-elsewhere"
    elsewhere.mkdir()
    link = installation / "g6" / "__pycache__"
    _junction(link, elsewhere)
    try:
        assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "unsafe")
        assert inv.scan_manifest(saved).status != "complete"
        assert _compose(installation).status != "complete"
    finally:
        os.rmdir(link)


def test_check_a_swapped_member_list_cannot_answer_the_baseline(installation):
    """A saved composition whose `paths` were widened to cover a planted non-member answers `hashed`, but its manifest
    carries the planted file, so it differs from the baseline and learning stays held."""
    inv = _inv()
    saved = _compose(installation)
    baseline = inv.scan_manifest(saved)
    (installation / "g6" / "data.bin").write_bytes(b"planted")
    assert inv.rescan(saved, attachments=ATTACHMENTS).reason == "set"                               # control (D-1)
    swapped = dataclasses.replace(saved, paths=tuple(sorted((*saved.paths, "g6/data.bin"))))
    got = inv.rescan(swapped, attachments=ATTACHMENTS)
    assert got.outcome == "hashed"
    assert "addition" in inv.compare_manifests(baseline, got.manifest).kinds
    assert inv.learning_held(got.manifest, baseline=baseline)


def test_check_a_swapped_policy_changes_the_set_digest(installation):
    inv = _inv()
    from g6.self_training.merge_gate import ProtectedSet
    saved = _compose(installation)
    baseline = inv.scan_manifest(saved)
    policy = ProtectedSet(saved.policy.patterns[1:], saved.policy.bound, complete=True)
    got = inv.rescan(dataclasses.replace(saved, policy=policy), attachments=ATTACHMENTS)
    assert got.outcome == "hashed" and got.manifest.entries == baseline.entries
    assert got.manifest.set_sha256 != baseline.set_sha256 and inv.learning_held(got.manifest, baseline=baseline)


def test_check_a_hard_link_beside_the_package_to_a_member_is_unsafe(installation):
    inv = _inv()
    saved = _compose(installation)
    os.link(installation / "g6" / "pinned.py", installation / "beside.py")
    assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "unsafe")
    assert inv.scan_manifest(saved).status != "complete"


def test_check_the_listing_identity_is_compared_before_the_hash(installation, monkeypatch):
    """Step 5: '_entry, retaining every listing/open/read identity checkpoint'. A member replaced after its listing by
    a same-size copy is refused, not hashed."""
    inv = _inv()
    saved = _compose(installation)
    real = inv._enumerate
    member = installation / "g6" / "pinned.py"

    def swapped(*args, **kwargs):
        yield from real(*args, **kwargs)
        data = member.read_bytes()
        member.unlink()
        member.write_bytes(data)                         # a new file: another creation time and index
    monkeypatch.setattr(inv, "_enumerate", swapped)
    assert inv.rescan(saved, attachments=ATTACHMENTS) == inv.Rescan("recompose", None, "unreadable")
