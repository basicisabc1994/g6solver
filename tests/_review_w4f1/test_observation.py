# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review w4f1: what record_snapshot stores, and returns, for each kind of comparison."""
import dataclasses
import os

import pytest

from tests.harness.w4_kit import boundary, installation, skip_limited, typed_events  # noqa: F401


def _scan(root):
    from g6.harness.protected_inventory import compose_protected_set, scan_manifest
    inv = compose_protected_set(root, attachments=("runtime/bounds.json",))
    return inv, scan_manifest(inv)


# -- controls ---------------------------------------------------------------------------------------------------------

def test_control_no_difference_writes_two_snapshots_and_no_breach(installation, boundary):
    from g6.harness.protected_inventory import scan_manifest
    from g6.harness.protected_observation import record_snapshot
    inv, before = _scan(installation)
    first = record_snapshot(boundary, before, moment="before")
    last = record_snapshot(boundary, scan_manifest(inv), moment="after", previous=(before, first.snapshot))
    assert first.snapshot.status == last.snapshot.status == "written" and last.breach is None
    events = typed_events(boundary)
    assert [e.kind for e in events] == ["protected_snapshot", "protected_snapshot"]
    assert [e.data["status"] for e in events] == ["complete", "complete"]


def test_control_a_stored_pair_that_differs_writes_exactly_one_breach(installation, boundary):
    from g6.harness.protected_inventory import scan_manifest
    from g6.harness.protected_observation import record_snapshot
    inv, before = _scan(installation)
    first = record_snapshot(boundary, before, moment="before")
    (installation / "g6/pinned.py").write_bytes(b"x = 2\n")
    last = record_snapshot(boundary, scan_manifest(inv), moment="after", previous=(before, first.snapshot))
    assert last.breach is not None and last.breach.status == "written"
    breaches = [e for e in typed_events(boundary) if e.kind == "protected_breach"]
    assert len(breaches) == 1 and breaches[0].data["action"] == "stop_improvement"
    assert breaches[0].data["after_event"] == last.snapshot.event_id


# -- finding O1: a difference found against a snapshot that was not stored is returned as "no breach" -------------------

@pytest.mark.parametrize("why", ["record_was_off", "monitor_was_off", "write_failed"])
def test_a_detected_difference_is_never_returned_as_no_breach(installation, boundary, monkeypatch, why):
    """The before-snapshot did not reach the record; the after-scan finds changed protected bytes. The observation
    returned has breach None and a written snapshot: the same shape a clean comparison returns."""
    from g6.harness.protected_inventory import compare_manifests, scan_manifest
    from g6.harness.protected_observation import record_snapshot
    from g6.harness.workflow.typed_writer import WriteResult
    inv, before = _scan(installation)
    if why == "record_was_off":
        monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
        first = record_snapshot(boundary, before, moment="before").snapshot
        monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    elif why == "monitor_was_off":
        monkeypatch.setenv("G6_PROTECTED_MONITOR", "off")
        first = record_snapshot(boundary, before, moment="before").snapshot
        monkeypatch.delenv("G6_PROTECTED_MONITOR")
    else:
        first = WriteResult("missing", missing=("lock_failed",))
    assert first.status in ("off", "missing")
    (installation / "g6/pinned.py").write_bytes(b"x = 2\n")
    after = scan_manifest(inv)
    assert "bytes" in compare_manifests(before, after).kinds
    got = record_snapshot(boundary, after, moment="after", previous=(before, first))
    clean = record_snapshot(boundary, before, moment="after", previous=(before, first))
    assert got.snapshot.status == "written"
    # LEAD NOTE 2026-11-30 (ruling W4F-7): a breach event names a stored before-snapshot, which does not exist
    # here, so `breach` stays None. The reviewer asserted a breach; the ruling returns what the comparison found
    # in the new `difference` field instead, whatever was stored. The test now pins that the two shapes differ.
    assert got.breach is None and clean.breach is None
    assert got.difference is not None and "bytes" in got.difference.kinds, got
    assert clean.difference is not None and not clean.difference.kinds, clean
    assert bool(got.difference.kinds) != bool(clean.difference.kinds)


# -- finding O2: a name that was unsafe before and is unsafe after, unchanged, is recorded as path drift --------------------

def test_an_unchanged_unsafe_name_is_a_missing_attestation_not_observed_drift(installation, boundary):
    """A hard-linked file (as an installer that links from a package store leaves every file) makes both
    manifests unsafe. Nothing moved between them, yet the breach says kind path, action stop_improvement."""
    from g6.harness.protected_inventory import scan_manifest
    from g6.harness.protected_observation import record_snapshot
    try:
        os.link(installation / "g6/pinned.py", installation.parent / "package_store_copy.py")
    except OSError as error:
        skip_limited(error)
    inv, before = _scan(installation)
    after = scan_manifest(inv)
    assert before.unsafe and before.unsafe == after.unsafe and before == after
    first = record_snapshot(boundary, before, moment="before")
    last = record_snapshot(boundary, after, moment="after", previous=(before, first.snapshot))
    assert last.breach is not None
    breach = [e for e in typed_events(boundary) if e.kind == "protected_breach"][-1]
    assert (breach.data["kind"], breach.data["action"]) == ("missing_manifest", "hold_learning"), breach.data


# -- finding O3: a complete manifest compared with a partial one is stored as "changed" with no change counted -------------

def test_a_complete_manifest_after_a_partial_one_is_not_stored_as_changed(installation, boundary):
    from g6.harness.protected_observation import record_snapshot
    inv, current = _scan(installation)
    earlier = dataclasses.replace(current, status="partial")
    first = record_snapshot(boundary, earlier, moment="before")
    last = record_snapshot(boundary, current, moment="after", previous=(earlier, first.snapshot))
    assert last.breach is not None                                  # the missing attestation is recorded, rightly
    stored = [e for e in typed_events(boundary) if e.kind == "protected_snapshot"][-1].data
    assert (stored["additions"], stored["deletions"], stored["changed"]) == (0, 0, 0)
    assert stored["status"] == "complete", stored["status"]
