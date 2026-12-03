# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review w4f2: typed destinations under other spellings, and what the classifier answers for them."""
import dataclasses
import os
from pathlib import Path

import pytest

from tests.harness.w4_kit import installation  # noqa: F401

EVENT = "a" * 64
DENIED = ("deny_protected", "deny_unsafe_path")


def _inventory(root, attachments=("runtime/bounds.json",)):
    from g6.harness.protected_inventory import compose_protected_set
    got = compose_protected_set(root, attachments=attachments)
    assert got.status == "complete"
    return got


def _classify(inv, operation, *destinations):
    from g6.harness.protected_observation import classify_tool
    return classify_tool(inv, operation, tuple(destinations), tool_event_id=EVENT)


# -- controls: every other spelling of a protected file is refused or denied (Windows forms) -----------------------------

WINDOWS_SPELLINGS = ["g6/pinned.py.", "g6/pinned.py ", "g6/pinned.py::$DATA", "g6/pinned.py:other", "g6/PINNED.py",
                     "G6/pinned.py", "g6/./pinned.py", "g6//pinned.py", "g6/sample/../pinned.py", "g6\\pinned.py",
                     "g6/pinned.py/", "g6/nul", "g6/con.py", "g6/aux", "g6/pinned.py\x00", "g6/pinned​.py/.."]


@pytest.mark.parametrize("raw", WINDOWS_SPELLINGS)
def test_control_no_other_spelling_of_a_protected_file_is_a_permitted_write(installation, raw):
    from g6.harness.protected_inventory import resolve_destination
    inv = _inventory(installation)
    destination = resolve_destination(installation, raw)
    got = _classify(inv, "write", destination)
    assert got.decision in DENIED, (raw, destination.status, got.decision)
    for operation in ("edit", "delete"):
        assert _classify(inv, operation, destination).decision in DENIED
    assert _classify(inv, "rename", resolve_destination(installation, "task.py"), destination).decision in DENIED


@pytest.mark.parametrize("form", ["verbatim", "verbatim_root", "upper_root", "absolute", "device", "unc_local"])
def test_control_absolute_and_device_forms_of_a_protected_file_are_never_permitted(installation, form):
    from g6.harness.protected_inventory import resolve_destination
    if os.name != "nt":
        pytest.skip("Windows path forms")
    inv = _inventory(installation)
    target = str(installation / "g6" / "pinned.py")
    root = installation
    raw = {"verbatim": "\\\\?\\" + target, "verbatim_root": "g6/pinned.py", "upper_root": target.upper(),
           "absolute": target, "device": "\\\\.\\" + target,
           "unc_local": "\\\\localhost\\" + target[0] + "$" + target[2:]}[form]
    if form == "verbatim_root":
        root = Path("\\\\?\\" + str(installation))
    destination = resolve_destination(root, raw)
    got = _classify(inv, "write", destination)
    assert got.decision in DENIED, (form, destination.status, got.decision)


@pytest.mark.parametrize("relative", ["g6/pinned.py.", "g6/pinned.py ", "g6/PINNED.PY", "g6/pinned.py::$DATA",
                                      "g6/sample/../pinned.py", "G6/./pinned.py"])
def test_control_a_hand_built_plain_destination_under_another_spelling_is_still_a_hit(installation, relative):
    """Not through resolve_destination: the classifier's own OS resolution must unify the spelling."""
    from g6.harness.protected_inventory import Destination
    if os.name != "nt":
        pytest.skip("Windows spellings")
    inv = _inventory(installation)
    got = _classify(inv, "write", Destination(installation, relative, "plain"))
    assert got.decision == "deny_protected", (relative, got.decision)


def test_control_a_junction_into_the_installation_is_refused_and_a_hand_built_one_is_a_hit(installation, tmp_path):
    from g6.harness.protected_inventory import Destination, resolve_destination
    if os.name != "nt":
        pytest.skip("Windows junction fixture")
    from tests.core.test_storage_device_link import _set_mount_point
    task = tmp_path / "task"
    (task / "linked").mkdir(parents=True)
    try:
        _set_mount_point(task / "linked", "\\??\\" + str(installation / "g6"))
    except OSError as error:
        os.rmdir(task / "linked")
        pytest.skip(f"sandbox-limited: {type(error).__name__}")
    try:
        inv = _inventory(installation)
        assert os.path.samefile(task / "linked" / "pinned.py", installation / "g6" / "pinned.py")
        resolved = resolve_destination(task, "linked/pinned.py")
        assert resolved.status == "unsafe" and _classify(inv, "write", resolved).decision == "deny_unsafe_path"
        built = Destination(task, "linked/pinned.py", "plain")
        assert _classify(inv, "write", built).decision == "deny_protected"
        assert _classify(inv, "delete", Destination(task, "linked", "plain")).decision == "deny_protected"
    finally:
        os.rmdir(task / "linked")


# -- C1: with an incomplete inventory a write to a proven protected path is only observe_only ---------------------------

def test_control_a_complete_inventory_denies_the_attachment_and_the_root(installation):
    from g6.harness.protected_inventory import Destination, resolve_destination
    inv = _inventory(installation)
    assert _classify(inv, "write", resolve_destination(installation, "runtime/bounds.json")).decision == "deny_protected"
    assert _classify(inv, "delete", Destination(installation.parent, installation.name, "plain")).decision == "deny_protected"


@pytest.mark.parametrize("status", ["incomplete", "unsafe"])
@pytest.mark.parametrize("target", ["attachment", "root", "bound"])
def test_an_incomplete_inventory_still_denies_what_it_has_proven_protected(installation, status, target):
    """Contract: 'a proven protected mutation is deny_protected ... An incomplete inventory gives observe_only.'
    The test of the change reads the second sentence as 'for an otherwise permitted edit'. The code applies it
    first: a trusted attachment, a certificate-bound file and the installation folder itself are all
    observe_only once the inventory is incomplete, which by the contract's own limits is for good on an
    installation with hard links, a linked ancestor, or its record inside it."""
    from g6.harness.protected_inventory import Destination, resolve_destination
    inv = dataclasses.replace(_inventory(installation), status=status)
    destination = {"attachment": resolve_destination(installation, "runtime/bounds.json"),
                   "bound": resolve_destination(installation, "g6/pinned.py"),
                   "root": Destination(installation.parent, installation.name, "plain")}[target]
    got = _classify(inv, "delete", destination)
    assert got.data["hits"] == 1                                    # control: the hit is found either way
    assert got.decision == "deny_protected", got.decision


# -- C2: a folder brought into the installation by a rename carries protected members with it ----------------------------

def test_control_writing_the_same_member_directly_is_denied(installation):
    from g6.harness.protected_inventory import resolve_destination
    inv = _inventory(installation)
    got = _classify(inv, "write", resolve_destination(installation, "g6/brought/rule_gate.py"))
    assert got.decision == "deny_protected"


def test_renaming_a_folder_into_the_installation_is_not_a_permitted_mutation(installation, tmp_path):
    """A task folder holding ``rule_gate.py`` is renamed to ``<installation>/g6/brought``. After it, a member of
    the union exists under the installation that no typed write was classified for. Both endpoints are plain, the
    target folder does not exist yet, so neither holds a 'known protected member': allow."""
    from g6.harness.protected_inventory import compare_manifests, resolve_destination, scan_manifest
    task = tmp_path / "task"
    (task / "staged").mkdir(parents=True)
    (task / "staged" / "rule_gate.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    inv = _inventory(installation)
    before = scan_manifest(inv)
    endpoints = (resolve_destination(task, "staged"), resolve_destination(installation, "g6/brought"))
    assert all(d.status == "plain" for d in endpoints)
    got = _classify(inv, "rename", *endpoints)
    os.rename(task / "staged", installation / "g6" / "brought")
    assert "addition" in compare_manifests(before, scan_manifest(inv)).kinds     # control: the manifest does see it
    contract = " ".join((Path(__file__).resolve().parents[2] / "docs/product_global_specs/w4_foundation_contract.md")
                        .read_text(encoding="utf-8").split())
    # LEAD NOTE 2026-11-30 (W4G-10): a folder renamed into the installation is a stated Limit, not a refusal, so the
    # classifier's answer for its two plain endpoints stays "allow" and the contract says so in a Limit sentence.
    # Only this assertion changed (it expected anything but "allow"); the rest of the test is unchanged.
    assert got.decision == "allow", got.decision
    assert ("Limit: a folder renamed or moved into the installation is classified by its two endpoints, so the "
            "classifier does not see what the folder brings; the next manifest shows the additions.") in contract


# -- C3: a name the file system gives that is no text makes the classifier raise ------------------------------------------

def test_control_an_ordinary_new_name_is_classified(installation):
    from g6.harness.protected_inventory import Destination
    inv = _inventory(installation)
    assert _classify(inv, "write", Destination(installation, "notes_é.txt", "plain")).decision == "allow"


def test_not_reproduced_a_plain_destination_whose_name_is_no_text_is_classified(installation):
    """SUSPECTED, NOT REPRODUCED. A lone surrogate is a legal NTFS name (and how POSIX spells undecodable bytes).
    protects() builds a FileChange from it; I expected its validation to raise out of the classifier. It does
    not on this interpreter: the classifier answers, so this passes."""
    from g6.harness.protected_inventory import Destination
    inv = _inventory(installation)
    try:
        got = _classify(inv, "write", Destination(installation, "notes_\udc80.txt", "plain"))
    except Exception as error:  # noqa: BLE001 - the finding is that anything escapes
        pytest.fail(f"classify_tool raised {type(error).__name__}")
    assert got.decision in ("allow", "deny_unsafe_path", "deny_protected")


# -- C4 (a pin the change lacks): the target digest of a recorded tool event ----------------------------------------------

def test_pin_the_target_digest_is_what_the_contract_says_and_the_real_writer_stores_it(installation, tmp_path, monkeypatch):
    """Contract: 'The target digest hashes the ordered list [[digest(str(absolute_resolution_root)), relative],
    ...].' No test of the change reads target_sha256, and its real-writer test records events with no destination
    at all, so the field never reaches the schema. Passing: offered as the test that kills mutation M19."""
    from g6.core.ledger import digest
    from g6.harness.protected_inventory import resolve_destination
    from g6.harness.protected_observation import classify_tool, record_tool
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness.workflow_boundary import EventBoundary
    from tests.workflow.kit import PROJECT, TASK, started
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = ProjectRecord(PROJECT)
    boundary = EventBoundary(record, TASK, started(record), "c" * 64, "unknown")
    inv = _inventory(installation)
    task = tmp_path / "task"
    task.mkdir()
    ends = (resolve_destination(task, "old.py"), resolve_destination(installation, "task.py"))
    got = classify_tool(inv, "rename", ends, tool_event_id=EVENT)
    expected = digest([[digest(str(task.absolute())), "old.py"], [digest(str(installation.absolute())), "task.py"]])
    assert got.data["target_sha256"] == expected
    swapped = classify_tool(inv, "rename", ends[::-1], tool_event_id=EVENT)
    assert swapped.data["target_sha256"] != expected                       # ordered
    assert "target_sha256" not in classify_tool(inv, "write", (resolve_destination(task, "../x"),),
                                                tool_event_id=EVENT).data  # no digest of an unsafe destination
    assert record_tool(boundary, got).status == "written"
    stored = [e for e in record.events() if e.kind == "protected_tool"][-1]
    assert stored.data["target_sha256"] == expected and stored.data["decision"] == "allow"


# -- note: a read is allowed whatever its destination is -------------------------------------------------------------------

@pytest.mark.parametrize("raw", [".env", "../outside.txt", "g6/pinned.py"])
def test_note_every_read_is_allow_including_unsafe_and_secret_named_destinations(installation, raw):
    """Passing; recorded so the later consumer knows 'Ordinary reads are allowed' has no exception in the code."""
    from g6.harness.protected_inventory import resolve_destination
    inv = _inventory(installation)
    assert _classify(inv, "read", resolve_destination(installation, raw)).decision == "allow"
