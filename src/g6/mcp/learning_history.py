# SPDX-License-Identifier: Apache-2.0
"""Repository-local outcome metadata and client-dialog-only forgetting; no model calls."""
import json
from pathlib import Path

from g6.core import cloud_consent as cloud
from g6.core.guidance_builders import blocked_reply, envelope_fields, warning_card
from g6.harness import outcome_history as history
from g6.mcp.consent import request_consent, refusal
from g6.workforce import repo_tests


def _reply(value: dict) -> dict:
    """Flat metadata in the common envelope, with its retained origin bound for MCP egress."""
    if "completion_state" not in value:
        value = {**value, **envelope_fields(reliability_label="qualified-draft", evidence=[],
            warning_card=warning_card("G6_E_LEARNING_HISTORY", "Local check-history metadata only.",
                                      "Read the counts and learning hold; no check source is returned."))}
    value = {**value, "ok": value["completion_state"] != "blocked-escalated"}
    return cloud.bind_output(value, (cloud.Source.text("completion_history", "metadata",
                                                     json.dumps(value, sort_keys=True)),))


def _listed(root: Path, *, repository: str | None = None) -> dict:
    held = history.read(root)
    if repository is not None and held.repository != repository:
        raise ValueError("repository identity changed; nothing removed")
    if not held.repository:
        raise ValueError("no root-commit repository identity; nothing removed")
    reason = history.learning_reason(read_only=True)
    return {"ok": True, "repository": held.repository, "store_path": str(history.store_path(held.repository)),
            "row_count": None if held.unavailable else len(held.rows) + held.rejected, "admitted_count": len(held.rows),
            "retained_count": len(held.retained), "rejected_count": held.rejected,
            "history_unavailable": held.unavailable, "learning_held": bool(reason), "learning_reason": reason,
            "off_switch": "G6_LEARNING=off"}


async def g6_learning_history(repo: str, ctx, action: str = "list") -> dict:
    """Inspect G6's local check history for repo, or forget it after the person accepts the client's own dialog.
    list returns only the store path, counts and learning controls, never check source. forget removes this
    repository's outcome history and disclosure marker; execution receipts remain. No model call is made.
    A decline, cancellation, unavailable dialog or changed store erases nothing; no argument agrees for the person.
    """
    try:
        if action not in ("list", "forget"):
            raise ValueError("action must be list or forget; nothing removed")
        root = repo_tests.checked_repo(repo)
        if action == "list":
            return _reply(_listed(root))
        repository = history.repository_id(root)
        if not repository:
            raise ValueError("no root-commit repository identity; nothing removed")
        # Count and fingerprint describe one snapshot; release the lock before the dialog.
        with history.receipt_store._locked(history.store_path(repository)):
            expected = history.fingerprint(repository)
            listed = _listed(root, repository=repository)
        if listed["history_unavailable"]:
            raise ValueError("outcome history unreadable; count unknown, nothing removed")
        consent = await request_consent(ctx,
            f"Forget G6's {listed['row_count']} local check-result row(s) for repository {root}? "
            f"Store: {listed['store_path']}. This removes the outcome history, retained checks and disclosure marker "
            "for this repository. Execution receipts remain. The next recorded result shows the notice again. "
            "Accept only if you want this deletion; type your name (recorded as supplied, not authenticated).")
        if consent.status != "accepted":
            return _reply({**refusal(consent, nothing="Nothing was erased."), "status": "refused"})
        history.forget(root, repository, expected=expected)
        return _reply({"status": "forgotten", "message": "Local outcome history erased; execution receipts remain."})
    except history.ForgetIncomplete:
        code = "G6_E_LEARNING_HISTORY_PARTIAL_ERASE"
        message = "Local outcome history erased; disclosure marker remains. Execution receipts remain."
        return _reply({**blocked_reply(f"[{code}] {message}"), "status": "partial_erase",
                       "reason": code, "message": message})
    except (OSError, ValueError) as exc:
        code = exc.code if isinstance(exc, repo_tests.RepoRefused) else "G6_E_LEARNING_HISTORY_REFUSED"
        return _reply({**blocked_reply(f"[{code}] {exc}"), "status": "refused",
                       "reason": str(exc), "message": "Nothing was erased."})


def register(server, context_type):
    from g6.core.consent_declarations import TOOLS

    g6_learning_history.__annotations__["ctx"] = context_type
    g6_learning_history._g6_declaration = TOOLS["g6_learning_history"]
    server.tool()(g6_learning_history)
