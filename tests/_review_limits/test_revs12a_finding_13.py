# SPDX-License-Identifier: Apache-2.0
"""Review revs12a, finding 13: the listing every preview writes (each file's path, size and hash, and each excluded
path) is removed in one case only: the listing of the preview that was committed, on a complete deletion. A dialog
that was declined, cancelled or never shown leaves its listing under ``$G6_HOME/knowledge/previews`` for good, and so
does every earlier preview of a folder that is later deleted completely.

Correct behaviour (design 12.5: "Unavailable, declined, cancelled or invalid forms make no change"; commit message:
after a complete deletion "only the id and its tombstones stay"): a refused dialog leaves no record of the folder's
files, and a complete deletion leaves no listing of them."""
from __future__ import annotations

import asyncio

import pytest
from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from mcp.types import Implementation

from g6.knowledge import _engine as engine
from g6.knowledge._registry import ProjectStore
from tests.knowledge.corpus import SUBJECTS
from tests.knowledge.corpus.rig import make, serve

NAME = f"docs/{SUBJECTS[0]}.md".encode()


def _listings(rig) -> list[str]:
    folder = rig.home / "knowledge" / "previews"
    return sorted(p.name for p in folder.glob("*")) if folder.exists() else []


def _naming_the_file(rig) -> list[str]:
    folder = rig.home / "knowledge" / "previews"
    return sorted(p.name for p in folder.glob("*") if NAME in p.read_bytes()) if folder.exists() else []


def test_control_the_committed_previews_listing_goes_with_a_complete_deletion(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch)
    source = rig.add()["source"]
    assert len(_listings(rig)) == 1 and len(_naming_the_file(rig)) == 1
    engine.delete(rig.local("delete"), source, complete=True, attribution="Person")
    assert _listings(rig) == []


def test_a_complete_deletion_leaves_no_listing_of_the_folders_files(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch)
    engine.preview(rig.binding, str(rig.folder))            # a first preview, whose dialog the person closed
    source = rig.add()["source"]                            # a second one, accepted
    assert len(_listings(rig)) == 2
    engine.delete(rig.local("delete"), source, complete=True, attribution="Person")
    assert _naming_the_file(rig) == [], "a listing of the completely deleted folder's files, sizes and hashes is left"


@pytest.mark.parametrize("answer", ["decline", "cancel"])
def test_over_mcp_a_declined_dialog_leaves_no_listing_of_the_folders_files(tmp_path, monkeypatch, answer):
    from g6.mcp import build_server

    rig = make(tmp_path, monkeypatch)
    serve(rig, monkeypatch)

    async def person(message, response_type, params, context):
        return ElicitResult(action=answer)

    async def run():
        async with Client(build_server(), client_info=Implementation(name="claude-code", version="test"),
                          elicitation_handler=person) as client:
            return (await client.call_tool("g6_knowledge_add", {"path": str(rig.folder)}, raise_on_error=False)).data

    reply = asyncio.run(run())
    assert reply.get("ok") is not True and not ProjectStore(rig.binding).path.exists()      # control: nothing indexed
    assert _naming_the_file(rig) == [], (
        "the person refused the dialog and G6 kept a file naming every file of the folder, with sizes and hashes")
