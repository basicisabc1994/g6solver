"""A retained premortem never promotes its suggestions into confirmed requirements."""
from g6.harness import patch_review, premortem_store


def test_proposal_intent_does_not_merge_into_a_stated_requirement():
    intent = premortem_store.ProposalIntent(goal="task", success_criteria=["same text"],
                                          non_goals=["preserve this"], failure_criteria=["avoid that"],
                                          assumptions=[{"statement": "assumed", "source": "explicit"}])
    stated, assumed, _, _, _, _ = patch_review._inputs(
        "task", "", [], None, 60, [{"id": "R", "text": "same text", "checks": []}], intent)
    assert len(stated) == 4 and stated[0].provenance == "stated"
    assert all(r.provenance == "model_hypothesis" and not r.checks for r in stated[1:])
    assert all(a["normative"] is False for a in assumed)


def test_plain_intent_keeps_existing_caller_stated_authority():
    stated, *_ = patch_review._inputs("task", "", [], None, 60, [],
                                      {"goal": "task", "success_criteria": ["criterion"]})
    assert stated[0].provenance == "stated"


def test_store_is_exact_task_and_damaged_bytes_are_not_admitted(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    proposal = premortem_store.ProposalIntent(goal="task", success_criteria=["criterion"])
    premortem_store.save(tmp_path, "task", proposal)
    assert isinstance(premortem_store.load(tmp_path, "task"), premortem_store.ProposalIntent)
    assert premortem_store.load(tmp_path, "task ") is None
    premortem_store._path(tmp_path, "task").write_text('{"goal":"tampered"}', encoding="utf-8")
    assert premortem_store.load(tmp_path, "task") is None
