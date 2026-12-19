# SPDX-License-Identifier: Apache-2.0
"""The workflow record's storage policy (design 17.3): what is stored, for how long, and the switch that turns
collection on. Published as docs/product_global_specs/workflow_storage_policy.md; a change here is a new version.

Every file name the record uses is written in this module and nowhere else in the package, so the inventory test can
hold each one to a period.
"""
from __future__ import annotations

import os
from datetime import UTC, datetime

POLICY_VERSION = "workflow-storage.v6"
#: Days a file is kept after its newest entry; public readers apply the same period per entry. Exports are
#: snapshots dated when made with their own 30-day life: an event may remain there up to 30 days after it expires.
RETENTION_DAYS = {"events": 180, "annotations": 180, "decisions": 365, "feedback": 180, "exports": 30,
                  "receipts": 365, "sessions": 180}
#: What a deletion or expiry receipt holds, and nothing else.
RECEIPT_FIELDS = ("policy_version", "scope", "scope_id_sha256", "removed", "at", "reason")

RUN_SUFFIX = ".jsonl"                       # tasks/<task>/runs/<run>.jsonl
ANNOTATIONS = "annotations.jsonl"           # tasks/<task>/annotations.jsonl
DECISIONS = "decisions.jsonl"               # tasks/<task>/decisions.jsonl and the project's own
FEEDBACK = "feedback.jsonl"
RECEIPTS = "receipts.jsonl"
INSPECTION = "inspection.json"              # written on request, for the person to open
RECORD_MD = "RECORD.md"                     # readable export, with inspection's lifetime
CORRECTIONS = "corrections.json"            # written by the person; G6 reads it on request and never writes it
SESSIONS = "sessions"
SESSION_SUFFIX = ".json"                    # sessions/<session-id>.json, five-field sequence index
SESSION_ACCOUNTING = ".usage.json"          # sessions/<session-id>.usage.json, counters and run identities
SESSION_STATE = ".state.json"               # one versioned index + accounting document; replaces the legacy pair
SESSION_WRITER = "writer"                   # short writer gate, a lock only, never a second ledger
HEAD, LOCK, PART = ".head", ".lock", ".part"
SIDECARS = (HEAD, LOCK, PART)               # kept beside a file and removed with it
# CORRECTIONS + HEAD holds digest-only replay checkpoints, including uncertain writes. It shares the
# person's corrections file's lifetime, so expiry of a decision or feedback store cannot renew its choices.
PERSON_FILES = (CORRECTIONS,)
#: Each file name and the period it falls under: a RETENTION_DAYS key, "sidecar", or "person".
FILES = {RUN_SUFFIX: "events", ANNOTATIONS: "annotations", DECISIONS: "decisions", FEEDBACK: "feedback",
         RECEIPTS: "receipts", INSPECTION: "exports", CORRECTIONS: "person", HEAD: "sidecar", LOCK: "sidecar",
         PART: "sidecar", RECORD_MD: "exports", SESSION_SUFFIX: "sessions", SESSION_ACCOUNTING: "sessions",
         SESSION_STATE: "sessions"}
#: How deleting a run or a task reaches each file. "file": the file is one run's, removed whole (and with its task's
#: folder). "entries": each entry names the run or task it is about, and those entries are removed wherever the file
#: is kept. "rebuilt": made from the others on request, removed with any deletion. "kept": kept by design (a receipt
#: holds a digest, never an entry), and named in the reply. "person": the person's own file, never changed by G6,
#: removed only with the whole project record, and named in the reply. "sidecar": removed with the file it serves.
DELETION = {RUN_SUFFIX: "file", ANNOTATIONS: "entries", DECISIONS: "entries", FEEDBACK: "entries", RECEIPTS: "kept",
            INSPECTION: "rebuilt", CORRECTIONS: "person", HEAD: "sidecar", LOCK: "sidecar", PART: "sidecar",
            RECORD_MD: "rebuilt", SESSION_SUFFIX: "file", SESSION_ACCOUNTING: "file", SESSION_STATE: "file"}
# Session indexes are project-owned. Task/run deletion scrubs touched identities and removes an affected pair
# when no retained event refers to it. Accounting and its parts have exactly the index's lifetime.
# A current task retains an orphan index
# only while the index itself is younger than the session period.
SESSION_DELETION = "unreferenced_after_task_or_run_deletion"
#: Files written whether or not the record is on: each is written at the person's own request (to look at the
#: record, or to show that something was removed) and holds nothing a tool call carried.
WRITTEN_WHEN_OFF = (INSPECTION, RECORD_MD, RECEIPTS)

RECORD_ENV = "G6_WORKFLOW_RECORD"
#: Owner ruling, 2026-11-25: the record is on by default; the person turns it off with G6_WORKFLOW_RECORD=off.
ON_BY_DEFAULT = True


def retained(at: str, kind: str, *, now: datetime | None = None) -> bool:
    """Whether a dated entry is within its period; an unreadable time grants no retention."""
    from g6.harness.confirmed_expectation import TIME_FORMAT

    try:
        age = ((now or datetime.now(UTC)).astimezone(UTC)
               - datetime.strptime(at, TIME_FORMAT).replace(tzinfo=UTC)).total_seconds()
    except (TypeError, ValueError):
        return False
    return age <= RETENTION_DAYS[kind] * 86400


def enabled() -> tuple[bool, str]:
    """Whether G6 records workflow events, and why not when it does not. The switch is read from the server's own
    environment (``G6_WORKFLOW_RECORD``: ``on`` or ``off``; unset is ``ON_BY_DEFAULT``), which an agent cannot set; a
    value G6 cannot read turns collection off, and is not repeated."""
    raw = os.environ.get(RECORD_ENV)
    if raw == "on" or raw is None and ON_BY_DEFAULT:
        return True, ""
    if raw is None:
        return False, f"the workflow record is off until {RECORD_ENV}=on is set where the G6 server is registered"
    if raw == "off":
        return False, f"the workflow record is off ({RECORD_ENV}=off)"
    return False, f"{RECORD_ENV} holds a value G6 cannot read (it takes on or off), so nothing is recorded"


__all__ = ["ANNOTATIONS", "CORRECTIONS", "DECISIONS", "DELETION", "FEEDBACK", "FILES", "HEAD", "INSPECTION", "LOCK",
           "ON_BY_DEFAULT", "PART", "PERSON_FILES", "POLICY_VERSION", "RECEIPTS", "RECEIPT_FIELDS", "RECORD_ENV",
           "RETENTION_DAYS", "RECORD_MD", "RUN_SUFFIX", "SIDECARS", "WRITTEN_WHEN_OFF", "enabled",
           "SESSIONS", "SESSION_SUFFIX", "SESSION_WRITER", "SESSION_DELETION", "SESSION_ACCOUNTING", "SESSION_STATE"]
