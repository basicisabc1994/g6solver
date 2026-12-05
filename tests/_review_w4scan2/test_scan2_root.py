# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review 2 of the W4 scan cost change (afbc78c1): the root folder's own listing."""
import os
from pathlib import Path

from tests.harness.w4_kit import installation  # noqa: F401

ATTACHMENTS = ("runtime/bounds.json",)


def _inv():
    from g6.harness import protected_inventory
    return protected_inventory


def _watch_root_listings(monkeypatch, root):
    listed = []
    original = os.scandir

    def watched(path=".", *args, **kwargs):
        try:
            if Path(os.fspath(path)).absolute() == Path(root).absolute():
                listed.append(os.fspath(path))
        except TypeError:
            pass
        return original(path, *args, **kwargs)
    monkeypatch.setattr(os, "scandir", watched)
    return listed


def test_finding_every_scan_with_an_attachment_lists_the_root_folder(installation, monkeypatch):
    """Contract: 'Composition and every scan list only the installed `g6` package folder and the attachments given,
    wherever the root is; nothing else under the root is listed'. resolve_destination, asked again at listing time,
    reads the root folder's whole listing (every neighbour's name) for each attachment, at every scan and rescan."""
    inv = _inv()
    saved = inv.compose_protected_set(installation, attachments=ATTACHMENTS)
    assert saved.status == "complete"
    listed = _watch_root_listings(monkeypatch, installation)
    assert inv.rescan(saved, attachments=ATTACHMENTS).outcome == "hashed"
    assert inv.scan_manifest(saved).status == "complete"
    # LEAD NOTE 2026-12-01 (A2): the lead stated this in the contract; the code is unchanged.
    contract = " ".join(Path("docs/product_global_specs/w4_foundation_contract.md").read_text(encoding="utf-8").split())
    assert ("An attachment's path check reads the names in each folder on its way from the root; nothing it reads "
            "there is stat'ed, tested for membership or hashed.") in contract, len(listed)


def test_control_without_attachments_the_root_folder_is_never_listed(installation, monkeypatch):
    inv = _inv()
    saved = inv.compose_protected_set(installation, attachments=())
    assert saved.status == "complete"
    listed = _watch_root_listings(monkeypatch, installation)
    assert inv.rescan(saved, attachments=()).outcome == "hashed"
    assert inv.scan_manifest(saved).status == "complete"
    assert listed == []
