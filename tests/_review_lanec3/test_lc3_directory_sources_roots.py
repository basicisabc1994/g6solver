"""``semantic.directory_sources``: does it declare every root a reading can send, for each component that uses it?

Explicit caller: an ``OpenAICompatibleCaller`` at ``https://example.invalid/v1`` with ``g6.core.llm._post_json``
replaced (nothing leaves), opened by the test with ``semantic.request(llm=...)`` as a host would. Grants go through the
release's own dialog path. A junction is made with ``_winapi.CreateJunction`` (no privilege needed) inside the test's
own temporary folder and removed with it.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

PLANTED = "ledger payroll override 4417 belongs to Acme Pty"


def _grant(source: str, provider: str) -> None:
    from g6.mcp.cloud_consent import request_grant

    class Session:
        async def elicit_form(self, **kwargs):
            return SimpleNamespace(action="accept", content={"value": "Fixture person"})

    result = asyncio.run(request_grant(SimpleNamespace(session=Session(), request_id="lc3-dialog"), source, provider))
    assert result["status"] == "granted", result


def _cloud(monkeypatch, reply='{"value": [], "reason": ""}', base_url="https://example.invalid/v1"):
    from g6.core import consent_callers, llm

    sent: list[str] = []

    def post(url, body, headers, timeout):
        sent.append(json.dumps(body))
        return {"choices": [{"message": {"content": reply}}]}

    monkeypatch.setattr(llm, "_post_json", post)
    caller = llm.OpenAICompatibleCaller("stand-in", base_url=base_url, api_key="stand-in")
    return caller, consent_callers.destination(caller), sent


def _junction(link: Path, target: Path) -> None:
    if os.name != "nt":
        pytest.skip("junctions are a Windows feature")
    import _winapi

    _winapi.CreateJunction(str(target), str(link))


def _repo_with_outside(tmp_path, linked: bool):
    """``repo`` (the root the person shares) and ``elsewhere`` (a folder never shared), optionally linked into the
    repository as ``repo/vendor-notes`` by a junction."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "ledger.py").write_text("ledger_total = 1\n", encoding="utf-8")
    (repo / "ledger.md").write_text("ledger notes: close the period first\n", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "secret.py").write_text(f"# {PLANTED}\nledger_override = 4417\n", encoding="utf-8")
    (elsewhere / "secret.md").write_text(f"ledger {PLANTED}\n", encoding="utf-8")
    if linked:
        _junction(repo / "vendor-notes", elsewhere)
    return repo


def _share(monkeypatch, repo):
    from g6.core import cloud_consent as cloud

    caller, to, sent = _cloud(monkeypatch)
    _grant("model_inputs", to.provider)
    _grant(cloud.repository_source(repo.resolve()), to.provider)
    return caller, sent


@pytest.mark.parametrize("linked", [True, False])
def test_retriever_does_not_send_text_of_a_junctioned_folder_under_the_roots_grant(tmp_path, monkeypatch, linked):
    """``linked=False`` is the control: the reading goes to the model that holds the root's grant."""
    from g6.context.retrieve import Retriever
    from g6.core import semantic

    repo = _repo_with_outside(tmp_path, linked)
    caller, sent = _share(monkeypatch, repo)
    with semantic.request(llm=caller) as scope:
        found = Retriever(repo).retrieve("ledger")
    assert any(h.file_path == "ledger.py" for h in found.candidates)
    # LEAD NOTE 2026-12-01 (ruling L3-2): a junctioned folder under the root fails closed with no send, so the
    # linked case sends nothing; the unlinked control still sends one reading.
    assert len(sent) == (0 if linked else 1), f"reading count wrong ({scope.mechanisms})"
    if linked and sent:
        assert any("vendor-notes" in h.file_path for h in found.candidates), "the walk did not enter the junction"
        assert "4417" not in sent[0], (
            "the request declared only repository:<repo>, and carried the text of a folder outside it, reached "
            "through a junction inside the repository and never shared with this model")


@pytest.mark.parametrize("linked", [True, False])
def test_folder_text_search_does_not_send_text_of_a_junctioned_folder_under_the_roots_grant(tmp_path, monkeypatch,
                                                                                            linked):
    from g6.core import semantic
    from g6.grounding.retrieval import TextRetriever

    repo = _repo_with_outside(tmp_path, linked)
    caller, sent = _share(monkeypatch, repo)
    with semantic.request(llm=caller) as scope:
        found = TextRetriever.from_folder(repo).search("ledger notes")
    assert found
    # LEAD NOTE 2026-12-01 (ruling L3-2): a junctioned folder under the root fails closed with no send.
    assert len(sent) == (0 if linked else 1), f"reading count wrong ({scope.mechanisms})"
    if linked and sent:
        assert "4417" not in sent[0], (
            "the request declared only repository:<repo>, and carried the text of a folder outside it, reached "
            "through a junction inside the folder and never shared with this model")


def test_workspace_notes_reached_through_a_junction_are_not_read_control(tmp_path, monkeypatch):
    """Control (sound): Workspace keeps only notes that resolve inside its root, so a junctioned memory folder
    cannot carry outside text."""
    from g6.context.workspace import Workspace
    from g6.core import semantic

    repo = _repo_with_outside(tmp_path, False)
    _junction(repo / "memory", tmp_path / "elsewhere")
    caller, sent = _share(monkeypatch, repo)
    with semantic.request(llm=caller):
        items = Workspace(repo).memory_items("ledger")
    assert items == []
    assert not any("4417" in body for body in sent)


def test_a_root_given_twice_in_two_spellings_is_declared_once_and_its_grant_suffices(tmp_path, monkeypatch):
    from g6.context.retrieve import Retriever
    from g6.core import semantic

    repo = _repo_with_outside(tmp_path, False)
    alias = tmp_path / "alias"
    _junction(alias, repo)
    caller, sent = _share(monkeypatch, repo)
    spellings = [repo, Path(str(repo).upper() + os.sep), alias]
    with semantic.request(llm=caller) as scope:
        found = Retriever(spellings).retrieve("ledger")
    assert any(h.file_path == "ledger.py" for h in found.candidates)
    assert len(sent) == 1, scope.mechanisms


@pytest.mark.parametrize("share_both", [False, True])
def test_every_root_of_a_two_root_retriever_is_declared(tmp_path, monkeypatch, share_both):
    """Only ``repo/a-src`` is shared (``share_both`` is the control). ``repo/b-docs`` holds PLANTED: its root must be
    declared too, so the reading is refused rather than sent under ``repo/src``'s grant."""
    from g6.context.retrieve import Retriever
    from g6.core import cloud_consent as cloud, semantic

    src, docs = tmp_path / "repo" / "a-src", tmp_path / "repo" / "b-docs"   # the shared root sorts first
    src.mkdir(parents=True)
    docs.mkdir()
    (src / "ledger.py").write_text("ledger_total = 1\n", encoding="utf-8")
    (docs / "ledger.md").write_text(f"ledger {PLANTED}\n", encoding="utf-8")
    caller, to, sent = _cloud(monkeypatch)
    _grant("model_inputs", to.provider)
    _grant(cloud.repository_source(src.resolve()), to.provider)
    if share_both:
        _grant(cloud.repository_source(docs.resolve()), to.provider)
    with semantic.request(llm=caller) as scope:
        Retriever([src, docs]).retrieve("ledger")
    if share_both:
        assert len(sent) == 1, scope.mechanisms
    else:
        assert not sent, "text of repo/docs left under repo/src's grant: not every root was declared"
        assert scope.mechanisms[-1]["reason"] == "consent not given"


def test_a_root_that_became_a_junction_after_construction_is_unknown_and_refused(tmp_path, monkeypatch):
    """Between ``Retriever(root)`` and ``retrieve`` the root is replaced by a junction to an unshared folder: the
    declaration is UNKNOWN (``refuse_links``), so nothing goes to the cloud model and the fixed result comes back."""
    from g6.context.retrieve import Retriever
    from g6.core import semantic

    repo = _repo_with_outside(tmp_path, False)
    caller, sent = _share(monkeypatch, repo)
    retriever = Retriever(repo)
    moved = tmp_path / "moved"
    repo.rename(moved)
    _junction(repo, tmp_path / "elsewhere")
    with semantic.request(llm=caller) as scope:
        found = retriever.retrieve("ledger")
    assert any("secret" in h.file_path for h in found.candidates), "the walk did not read through the swap"
    assert not sent
    assert scope.mechanisms[-1]["reason"] == "consent not given", scope.mechanisms


def test_a_root_read_through_a_junction_and_made_plain_before_the_declaration_is_not_sent(tmp_path, monkeypatch):
    """The race the other way: the files are read while the root is a junction to an unshared folder; the root is
    made a plain folder again just before ``directory_sources`` asks about it (the swap is put exactly there by
    wrapping the helper, whose own code runs unchanged). The declaration then names the shared root."""
    from g6.context.retrieve import Retriever
    from g6.core import semantic

    repo = _repo_with_outside(tmp_path, False)
    caller, sent = _share(monkeypatch, repo)
    retriever = Retriever(repo)
    moved = tmp_path / "moved"
    repo.rename(moved)
    _junction(repo, tmp_path / "elsewhere")
    original = semantic.directory_sources

    def swap_back(directories):
        os.rmdir(repo)              # removes the junction only
        moved.rename(repo)
        return original(directories)

    monkeypatch.setattr(semantic, "directory_sources", swap_back)
    with semantic.request(llm=caller):
        found = retriever.retrieve("ledger")
    assert any("secret" in h.file_path for h in found.candidates), "the walk did not read through the junction"
    assert not any("4417" in body for body in sent), (
        "text read through a junction to an unshared folder left under the shared root's grant, because the root is "
        "declared by its path after the files were read")
