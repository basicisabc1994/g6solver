# SPDX-License-Identifier: Apache-2.0
"""The premortem's pure reading, shared by the prompt hook and the MCP mission tool.

``g6.mcp.mission`` re-exports ``premortem_body``. The hook imports it here so reading a task never reaches the
MCP behaviour dialog, consent or the meta-harness (the import-layer contract in pyproject.toml).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from g6.harness import verification_search
from g6.intent_engine import IntentElicitor
from g6.reliability_pipeline import premortem as checklist
from g6.workforce import repo_tests


def premortem_body(root: Path, task: str, given: Any = None) -> dict:
    """The premortem's own work, shared by the tool and the prompt hook (``g6.harness.precoding``): no model, no
    transport, no envelope, and nothing saved. ``contract``: the elicited intent contract; ``mapped``: its items as
    requirements; ``standard`` (the intent's own items, the tool's ``intent_standard``), ``questions``, ``tests`` and
    ``hypotheses``. The tool adds the candidate behaviours (``candidate_standard``) and puts its behaviour question
    first; the prompt hook reads this body alone."""
    from g6.intent_engine.interpret import interpret

    session = IntentElicitor().elicit(task, prior=given)
    listed = repo_tests._git(root, "ls-files", "-z").decode("utf-8", "replace").split("\0")
    tests = [rel for rel in listed if rel and repo_tests.is_test_related(rel)]
    mapped = verification_search.requirements_from_intent(session.contract, [])
    standard = [{"id": found.id, "text": found.text, "kind": found.kind,
                 "checks": (named := [rel for rel in tests if rel in found.text]),
                 "status": "stated_checks" if named else "not_established"} for found in mapped.requirements]
    questions = list(dict.fromkeys([*(q.question for q in session.questions),
                                   *interpret(task, session.contract)["questions"]]))[:verification_search.MAX_QUESTIONS]
    return {"contract": session.contract, "mapped": mapped, "standard": standard, "questions": questions,
            "tests": tests, "hypotheses": checklist.hypotheses()}


__all__ = ["premortem_body"]
