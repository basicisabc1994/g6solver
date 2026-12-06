# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 The G6 authors

"""The standard a person confirmed for a task, as each review of it reads that standard, and the task custody the
review's reply carries (G6 0.3 design, sections 3.2 and 7.3). ``g6.mcp.behaviour`` names these four functions as its
own; ``g6_review_patch`` and the completion loop's Stop review run ``reviewed``.

``enforced`` is what ``g6_review_patch`` reads: the standard of the expectations the person confirmed for the task, or
None when G6 asked nothing about it; a store it cannot read refuses the review rather than enforcing nothing.
``reviewed`` runs a queued review with the standard read when the review executes, never when it was queued, so an
answer given while it waited is the one enforced; and it binds the reply G6 saves to the task (``task_identity``).

This module never reaches ``g6.mcp.consent``. Its route to the meta-harness is only through
``confirmed_expectation -> patch_review -> library_review_gate -> distill.acceptance_gate -> metaharness.gate``,
using already-allowed edges in the import-layer contract "the meta-harness is a layer on top" (pyproject.toml).
"""
from __future__ import annotations

from typing import Any

from g6.core.guidance_builders import blocked_reply
from g6.harness import question_store as qs
from g6.workforce import repo_tests


def bound(reply: Any, identity: str | None) -> Any:
    """Hold task custody outside the reply's fields; save publishes it in an independent record."""
    from g6.mcp.review_binding import BoundReply

    if identity is None or not isinstance(reply, dict) or not isinstance(reply.get("assessment"), dict):
        return reply
    return BoundReply(reply, identity)


def identity_of(repo: str, task: str) -> str | None:
    """The task's identity (``question_store.task_identity``), or None for a task or repository the review refuses."""
    if not isinstance(task, str) or not task.strip():
        return None
    try:
        return qs.task_identity(repo_tests.checked_repo(repo), task)
    except (repo_tests.RepoRefused, OSError, ValueError):
        return None


def enforced(repo: str, task: str) -> Any:
    """The standard ``g6_review_patch`` enforces for this task: None when G6 asked nothing about it (or the
    repository or task is one the review itself refuses); ``StoreUnreadable`` when its store cannot be read."""
    if not isinstance(task, str) or not task.strip():
        return None
    try:
        root = repo_tests.checked_repo(repo)
    except (repo_tests.RepoRefused, OSError, ValueError):
        return None
    store = qs.TaskQuestions(qs.task_identity(root, task))
    if not store.exists():
        return None
    standard = store.state().standard()
    return standard if standard.expectations else None


def reviewed(review: Any, repo: str, task: str, **kwargs: Any) -> Any:
    """A queued ``g6_review_patch``, as its job runs it: the standard the person confirmed for the task read now, when
    the review executes (``enforced``), so an answer given while it waited is the one enforced; a store G6 cannot read
    refuses the review. The reply is bound to the task (``bound``)."""
    from g6.harness import standard_publication

    try:
        confirmed = enforced(repo, task)
        from g6.harness.confirmed_expectation import ExpectationStandard

        identity = identity_of(repo, task)
        # Even an unconfirmed or absent store has an admitted empty standard. Re-read it under the same guard
        # used for confirmed publication; damage or an intervening answer refuses every successful branch.
        store = qs.TaskQuestions(identity) if identity is not None else None
        admitted = confirmed if confirmed is not None else ExpectationStandard()
        from contextlib import nullcontext

        guard = store.counting if store is not None else lambda _standard: nullcontext()
        with standard_publication.observing(guard):
            reply = review(repo, task=task, **({"confirmed": confirmed} if confirmed is not None else {}), **kwargs)
        with guard(admitted):
            return bound(reply, identity)
    except qs.StoreUnreadable as exc:
        return blocked_reply(str(exc))
    except standard_publication.StandardSuperseded as exc:
        return blocked_reply(str(exc))


__all__ = ["bound", "enforced", "identity_of", "reviewed"]
