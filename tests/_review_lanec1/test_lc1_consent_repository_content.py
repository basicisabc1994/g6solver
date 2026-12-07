"""Content of a repository leaves for a cloud model on a grant that does not name the repository.

The release's rule: a send is admitted only when every source of what it carries is shared with its recipient, and a
grant names one source ("Share data from source <scope> with <provider>? This covers files, passages and anything
derived from that source", ``g6.mcp.cloud_consent.request_grant``). A caller that puts a repository's text into a
model request declares that repository (``run_critic``: ``cloud.repository_source(change.repo)``; the planner: "it is
sent under those sources' consent").

Here the person has a cloud model configured and has shared ``model_inputs`` with it and nothing else. The keyword
retriever of ``g6.context`` is then asked for candidates in a folder. Nothing about that folder is shared.

The endpoint is ``https://example.invalid/v1`` and ``g6.core.llm._post_json`` is replaced, so nothing can be sent.
"""
from __future__ import annotations

import json

from lc1_support import grant

PLANTED = "customer ledger row 7781 belongs to Acme Pty"


def _cloud_model(monkeypatch):
    from g6.core import consent_callers, llm

    sent: list[str] = []

    def post(url, body, headers, timeout):
        sent.append(json.dumps(body))
        return {"choices": [{"message": {"content": '{"value": [], "reason": ""}'}}]}

    monkeypatch.setattr(llm, "_post_json", post)
    caller = llm.OpenAICompatibleCaller("stand-in", base_url="https://example.invalid/v1", api_key="stand-in")
    monkeypatch.setattr(llm, "provider_from_env", lambda *args, **kwargs: llm.EmptyRetry(caller))
    return consent_callers.destination(caller).provider, sent


def test_repository_lines_are_not_sent_on_a_model_inputs_grant_alone(tmp_path, monkeypatch):
    from g6.context.retrieve import Retriever
    from g6.core.cloud_consent import is_granted, repository_source

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "ledger.py").write_text(f"NOTE = '{PLANTED}'\n", encoding="utf-8")
    (repo / "unrelated.md").write_text("payroll run for March is held in vault B\n", encoding="utf-8")
    provider, sent = _cloud_model(monkeypatch)
    assert provider.startswith("endpoint:")
    grant("model_inputs", provider)
    assert is_granted("model_inputs", provider)
    assert not is_granted(repository_source(repo), provider)      # the folder itself was never shared

    Retriever(repo).retrieve("ledger")

    leaked = [text for text in (PLANTED, "payroll run for March") if any(text in body for body in sent)]
    assert not leaked, (f"{len(sent)} request(s) left for {provider} carrying lines of a folder that was never shared "
                        f"with it: {leaked}")


def test_what_the_disclosure_record_says_left_names_the_folder(tmp_path, monkeypatch):
    """``g6_disclosures`` is the person's record of what was sent where. Every request recorded for this recipient
    after the retrieval must name the folder among its sources; the one recorded names ``model_inputs`` only."""
    from g6.context.retrieve import Retriever
    from g6.core import cloud_consent as cloud

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "ledger.py").write_text(f"NOTE = '{PLANTED}'\n", encoding="utf-8")
    provider, sent = _cloud_model(monkeypatch)
    grant("model_inputs", provider)

    Retriever(repo).retrieve("ledger")

    folder = cloud.repository_source(repo)
    rows = [row for row in cloud.disclosures() if row["provider"] == provider]
    unnamed = [sorted({s["source"] for s in row["sources"]}) for row in rows
               if folder not in {s["source"] for s in row["sources"]}]
    assert not unnamed, f"{len(sent)} request(s) left; recorded with sources {unnamed}, never {folder}"


def test_workspace_notes_are_not_sent_on_a_model_inputs_grant_alone(tmp_path, monkeypatch):
    """The same for the memory notes a ``Workspace`` reads for a task: a note that does not even match the task is
    offered to the model as a candidate."""
    from g6.context.workspace import Workspace

    root = tmp_path / "workspace"
    (root / "memory").mkdir(parents=True)
    (root / "memory" / "match.md").write_text("ledger migration: " + PLANTED + "\n", encoding="utf-8")
    (root / "memory" / "other.md").write_text("payroll run for March is held in vault B\n", encoding="utf-8")
    provider, sent = _cloud_model(monkeypatch)
    grant("model_inputs", provider)

    Workspace(root).memory_items("ledger")

    leaked = [text for text in (PLANTED, "payroll run for March") if any(text in body for body in sent)]
    assert not leaked, f"{len(sent)} request(s) left for {provider} carrying workspace notes: {leaked}"
