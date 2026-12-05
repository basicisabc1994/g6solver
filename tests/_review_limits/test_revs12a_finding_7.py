# SPDX-License-Identifier: Apache-2.0
"""Review revs12a, finding 7: the walker's "nothing is read under" folders (``.git``, ``.ssh``, ``.aws``, ``.g6``,
``.codex``, ``.claude``) are checked only as entries met on the way down. Named as the folder to add, or as one of its
parents, such a folder is walked like any other: its files are opened and hashed for the preview before any dialog,
and are indexed when the dialog is accepted. The ``path`` argument of ``g6_knowledge_add`` is the agent's.

Correct behaviour (plan, walker rules: the closed credential list includes "anything under ``.git``, ``.ssh``,
``.aws``, ``.g6``, ``.codex``, ``.claude``"): no file under such a folder is opened or listed, whichever folder the
walk starts in."""
from __future__ import annotations

import os

import pytest

from g6.knowledge import _engine as engine
from g6.knowledge import _walk
from g6.knowledge._registry import Refused
from g6.knowledge._scope import ScopeDenied
from g6.knowledge._walk import CREDENTIAL_FOLDERS, walk
from tests.knowledge.corpus.rig import make


def _spy(monkeypatch) -> list[str]:
    opened: list[str] = []
    real = _walk.read_file

    def recording(path, limit, expected=None):
        opened.append(os.path.basename(path))
        return real(path, limit, expected)

    monkeypatch.setattr(_walk, "read_file", recording)
    return opened


def _planted(tmp_path, monkeypatch, name):
    rig = make(tmp_path, monkeypatch, build=False)
    inner = rig.project / name / "projects" / "memory"
    inner.mkdir(parents=True)
    (inner / "memo.md").write_text("# The pangolin memo\n\nThe pangolin memo is private.\n", encoding="utf-8")
    return rig, inner


@pytest.mark.parametrize("name", sorted(CREDENTIAL_FOLDERS))
def test_control_walked_from_above_the_folder_is_excluded_and_nothing_under_it_is_opened(tmp_path, monkeypatch, name):
    rig, _ = _planted(tmp_path, monkeypatch, name)
    (rig.project / "readme.md").write_text("# readme\n", encoding="utf-8")
    monkeypatch.setattr(_walk, "tracked", lambda binding, root: (None, "git is not asked in this case"))
    opened = _spy(monkeypatch)
    walked = walk(rig.binding, rig.project)
    assert {e.relative: e.why for e in walked.excluded}[f"{name}/"] == "credential"
    assert opened == ["readme.md"] and [f.relative for f in walked.files] == ["readme.md"]


@pytest.mark.parametrize("name", sorted(CREDENTIAL_FOLDERS))
@pytest.mark.parametrize("where", ["the folder itself", "a folder under it"])
def test_nothing_under_a_credential_folder_is_opened_when_it_is_the_folder_to_add(tmp_path, monkeypatch, name, where):
    rig, inner = _planted(tmp_path, monkeypatch, name)
    monkeypatch.setattr(_walk, "tracked", lambda binding, root: (None, "git is not asked in this case"))
    opened = _spy(monkeypatch)
    target = rig.project / name if where == "the folder itself" else inner
    try:
        listed = [f.relative for f in engine.preview(rig.binding, str(target)).files]
    except (ScopeDenied, Refused):
        listed = []                      # refusing the folder is correct too
    assert opened == [] and listed == [], (
        f"a file under {name}/ was opened ({opened}) and offered for indexing ({listed})")
