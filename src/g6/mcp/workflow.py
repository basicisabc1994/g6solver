# SPDX-License-Identifier: Apache-2.0
"""The workflow record over MCP (design section 17): observing G6's own calls, and the person's lifecycle tools.

``install`` adds a middleware that records each tool call naming a repository and a task. It sits inside the consent
egress (``g6.mcp.cloud_consent.install``, added first, so it is the last thing to touch a reply) and reads the call's
arguments and its time only, never its reply. ``finishing`` and ``stepped`` wrap the two review paths, so a finished
review job and a loop step write their event boundaries; neither can change what the review returns, and a record that
cannot be written adds one note and nothing else.

The three lifecycle tools do their work locally whatever the client may see: ``g6_workflow_export`` writes
``inspection.json`` for the person to open, ``g6_workflow_correct`` applies the ``corrections.json`` the person wrote,
``g6_workflow_delete`` removes a run, a task or the project's record once the person confirms in the client's own
dialog. Every reply is bound to the source ``workflow:<project-id>`` (the tools' declaration names it, and the reply
is bound again here), so without the person's grant for that source and the client's provider the reply is section
16's withholding notice plus one fixed sentence about the files (``FILES``), which names no path and no id. No reply
repeats what either file holds. No argument confirms a deletion or carries a correction.
"""
from __future__ import annotations

import json
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from g6.core import cloud_consent as cloud
from g6.core.refusals import refusal_code
from g6.harness.workflow import adapters, lifecycle, policy, view
from g6.harness.workflow.record import ProjectRecord, RecordOff, RecordUnreadable, now, project_id, workflow_source

CODE = "G6_E_WORKFLOW_RECORD"
TOOLS = ("g6_workflow_export", "g6_workflow_correct", "g6_workflow_delete", "g6_suggestion_decide", "g6_feedback",
         "g6_record")
#: The lifecycle tools act on the record itself, so their calls are not recorded in it.
LIFECYCLE = TOOLS[:3]
#: Said with a withheld reply. Fixed words: no path, no project id, nothing from the record.
FILES = ("The workflow record stays on this computer. The person can open inspection.json and RECORD.md, and write corrections.json, "
         "in this project's folder under workflow in G6's state folder. To share the record with this provider, the "
         "person grants the source named workflow: followed by this repository's identifier (g6_cloud_grant).")
#: Added to what g6_help returns over MCP.
HELP = ("G6 keeps a local record of its own review work on a task. It is on by default; the person turns it off by "
        "setting G6_WORKFLOW_RECORD=off where the server is registered. g6_workflow_export writes inspection.json for the person to open, "
        "g6_workflow_correct applies the corrections.json they wrote in the same folder, and g6_workflow_delete "
        "removes a run, a task or the project's record after they confirm in the client's own dialog. Never read "
        "those files back to the person and never answer the dialog.")
NOT_CHANGED = ("Nothing was deleted. Without a confirmation in the client's own dialog G6 deletes nothing; the person "
               'can instead add {"action": "delete", "scope": "run", "task" or "project", "id": <the run or task id '
               'from inspection.json>, "by": <their name>} to corrections.json and ask G6 to apply corrections.')
DELETE_FORM = {"type": "object", "properties": {
    "confirm": {"type": "string", "enum": ["delete", "keep"],
                "description": "Choose delete to remove it. This cannot be undone."},
    "name": {"type": "string", "description": "Your name (recorded as supplied, not authenticated)"}},
    "required": ["confirm", "name"]}
SCOPE_WORDS = {"run": "one run of a task", "task": "everything recorded for one task",
               "project": "everything recorded for this repository"}


# -- observing G6's own calls -----------------------------------------------------------------------------------
def _noted(reply: Any, note: str) -> Any:
    """``reply`` with one ``workflow`` note when the record could not be written; its sources kept as they were. The
    reply is serialised once, that serialisation is what its receipt is matched against, and the note goes on a detached
    copy of it: a live reply's receipt is never checked. A reply that cannot be serialised goes on as it was, unnoted."""
    if not note or not isinstance(reply, dict):
        return reply
    try:
        from g6.core.external_data import detached
        noted, refs, metadata = detached(reply)
    except (TypeError, ValueError):
        return reply
    noted["workflow"] = {**(noted.get("workflow") or {}), "note": note}
    return cloud.bind_output(noted, refs, metadata=metadata) if refs is not None else noted


def _provider() -> str | None:
    """The provider of the client this reply is for; None when no client is known (then nothing is shared)."""
    capture = cloud.current_capture()
    return capture.client[0] if capture is not None and capture.client is not None else None


def attach(reply: Any, built: Any, where: tuple[str, ...], project: str) -> Any:
    """``reply`` with the view: the block after the report at ``where``, and the ``workflow`` field. The report's own
    text is untouched and comes first. The reply keeps its sources; when the view holds workflow data, the project's
    workflow source is added, so a later return to a provider without that grant is withheld. As in ``_noted``, the view
    goes on a detached copy of the one serialisation the reply's receipt was matched against."""
    if not built or not isinstance(reply, dict):
        return reply
    from g6.core.external_data import detached
    shown, refs, metadata = detached(reply)
    holder = shown
    for key in where[:-1]:
        if not isinstance(holder.get(key), dict):
            return reply
        holder = holder[key]
    if not isinstance(holder.get(where[-1]), str):
        return reply
    holder[where[-1]] = view.with_block(holder[where[-1]], built)
    shown["workflow"] = dict(built)
    if refs is None:
        return shown
    extra = () if built.get("withheld") else (cloud.Source.text(
        workflow_source(project), "workflow-view", json.dumps(built, sort_keys=True, default=str)),)
    return cloud.bind_output(shown, (*refs, *extra), metadata=metadata)


def _viewed(reply: Any, repo: str, task: str, where: tuple[str, ...], **given: Any) -> Any:
    """``reply`` with this task's view attached; the reply as it was when the view is off or cannot be built."""
    try:
        if view.level() == "off":
            return reply
        project, task_id = adapters.identities(repo, task)
        built = view.build(project, task_id, provider=_provider(), request=task, **given)
        return attach(reply, built, where, project)
    except Exception:  # noqa: BLE001 - optional advice never costs the person the mandatory report
        return reply


@contextmanager
def _frame_entry(repo, task, entry, args, *, frame=None, recover=True):
    """Use an exact coding-session binding; an unattributed call creates none."""
    from g6.core.ledger import digest
    try:
        from g6.harness import session_frame as frames
    except Exception:  # the optional observer cannot prevent an MCP dispatch
        yield None
        return

    try:
        if not policy.enabled()[0]:
            frame = None
        elif frame is None and recover:
            active = frames.current()
            if active is not None and adapters.identities(active.repo, active.task) == adapters.identities(repo, task):
                frame = active
            else:
                frame = frames.bound(repo, task)
        if frame is not None and adapters.identities(frame.repo, frame.task) != adapters.identities(repo, task):
            frame = None
        args_sha256 = digest(args)
    except Exception:
        frame, args_sha256 = None, digest([])
    with frames.use(frame), frames.observing_entry(frame, entry, digest(entry), args_sha256) as observed:
        yield observed


def finishing(finish: Any, repo: str, task: str, intent: Any = None) -> Any:
    """The compact step of a review job (``review_reply.finish``), followed by the record of that finished review and,
    after its whole report, the view of the task. Client attribution uses the self-declared name, which is not
    authenticated, as client_provider does."""
    client = {"openai:codex": "codex", "anthropic:claude_code": "claude"}.get(_provider())
    started_at, began = now(), time.monotonic()
    notes = {}
    contexts = {}
    shapes = {}
    # Jobs copy this request's context. Keep its exact attribution for callbacks,
    # even if another prompt binds another task while the job is running.
    try:
        from g6.harness import session_frame as frames

        frame = frames.current()
    except Exception:
        frame = None

    def refresh(reply: Any, job_id: str, *, include_view: bool = True, detail: str | None = None) -> Any:
        note = notes.get(job_id, "")
        if isinstance(reply, dict) and isinstance(reply.get("assessment"), dict):
            shape = shapes.get(job_id)
            if shape and shape["legacy"]:
                # A rendered reply without a card predates this evidence surface (or is
                # not G6's patch review): both its forms stay exactly as its producer made them.
                return reply
            keep_evidence = "workflow_evidence" in reply["assessment"]
            from g6.harness import patch_report
            from g6.harness.workflow import evidence

            # Detach before adding fields, preserving task custody and the original
            # sources. An earlier value receipt cannot bless mutated report bytes.
            from g6.core.external_data import detached

            copy, refs, metadata = detached(reply)
            custody = getattr(reply, "custody", None)
            reply = custody(copy) if callable(custody) else copy
            assessment = reply["assessment"]
            assessment["workflow_evidence"] = evidence.read(repo, task, note=note,
                                                           origin_kind="review_job", origin_id=job_id)
            assessment["card"] = patch_report.card({**contexts.get(job_id, {}), **assessment,
                "scope": {**contexts.get(job_id, {}).get("scope", {}), **(assessment.get("scope") or {})}}, None)
            old_report = assessment.get("report")
            assessment["report"] = (patch_report.with_card(old_report, assessment["card"]) if old_report else
                                    patch_report.safe_render(assessment))
            reply["card"] = assessment["card"]
            extra = ()
            if assessment["card"]["justification"]:
                project, _ = adapters.identities(repo, task)
                extra = (cloud.Source.text(workflow_source(project), "card-events", json.dumps(
                    assessment["workflow_evidence"], sort_keys=True)),)
            # Polling refreshes existing presentation fields. Source observations
            # belong in the record, not in new keys on a rendered reply.
            if detail is not None:
                if detail == "full" and shape and shape["rendered"]:
                    if "card" not in shape["reply"]:
                        reply.pop("card", None)
                    if "card" not in shape["assessment"]:
                        reply["assessment"].pop("card", None)
                    keep_evidence = "workflow_evidence" in shape["assessment"]
                if not keep_evidence:
                    reply["assessment"].pop("workflow_evidence", None)
            if refs is not None or extra:
                reply = cloud.bind_output(reply, (*(refs if refs is not None else (cloud.UNKNOWN,)), *extra), metadata=metadata)
            if include_view and policy.enabled()[0]:
                reply = _viewed(reply, repo, task, ("assessment", "report"), assessment=assessment, intent=intent,
                                job_id=job_id)
        return reply

    def prepare(reply: Any, job_id: str) -> Any:
        if job_id not in notes:
            assessment = reply.get("assessment") if isinstance(reply, dict) else None
            if isinstance(assessment, dict):
                rendered = isinstance(assessment.get("report"), str)
                shapes[job_id] = {"reply": frozenset(reply), "assessment": frozenset(assessment),
                                  "rendered": rendered,
                                  "legacy": rendered and "card" not in assessment and "card" not in reply
                                            and "workflow_evidence" not in assessment}
                contexts[job_id] = {"scope": {"base_commit": (assessment.get("scope") or {}).get("base_commit", "")},
                                    "not_checked": list(assessment.get("not_checked") or [])}
            notes[job_id] = (adapters.observe_review(repo, task, job_id, reply, started_at=started_at, finished_at=now(),
                                                    seconds=time.monotonic() - began, client=client) if policy.enabled()[0] else "")
        if shapes.get(job_id, {}).get("legacy"):
            return reply
        return refresh(reply, job_id, include_view=False)

    def strip(reply: Any) -> Any:
        """Frozen job snapshots hold decisions, never the card's record evidence."""
        if isinstance(reply, dict) and isinstance(reply.get("assessment"), dict):
            reply.pop("card", None)
            if isinstance(reply.get("workflow"), dict):
                reply.pop("workflow", None)
            assessment = reply["assessment"]
            assessment.pop("card", None)
            assessment.pop("workflow_evidence", None)
            report = assessment.get("report")
            if isinstance(report, str):
                report = report.partition("\n\n" + view.HEADING)[0].partition("\n\n" + view.WITHHELD)[0]
                lines = report.split("\n")
                labels = ("Checked", "Caught", "Repaired", "Not checked", "Needs you")
                if len(lines) >= 6 and all(lines[i + 1].startswith(f"- **{label}:**") for i, label in enumerate(labels)):
                    del lines[1:6]
                elif len(lines) > 1 and lines[1].startswith("- **Checked:**"):
                    del lines[1]
                assessment["report"] = "\n".join(lines)
        return reply

    def done(reply: Any, job_id: str) -> Any:
        with _frame_entry(repo, task, "tool_review_patch", {"job_id": job_id, "stage": "finish"},
                          frame=frame, recover=False) as entry:
            if entry is not None and isinstance(reply, dict) and reply.get("ok") is False:
                entry.status, entry.code = "refused", "unknown"
            return complete(reply, job_id)

    def complete(reply: Any, job_id: str) -> Any:
        reply = prepare(reply, job_id)
        shown = finish(reply, job_id)
        if isinstance(reply, dict) and isinstance(reply.get("assessment"), dict) and policy.enabled()[0]:
            shown = _viewed(shown, repo, task, ("assessment", "report"), assessment=reply["assessment"], intent=intent,
                            job_id=job_id)
        # A refused call has no assessment to justify. Enabling local collection
        # cannot change that refusal's envelope because its repo was invalid.
        return _noted(shown, notes.get(job_id, "")) if isinstance(reply, dict) and "assessment" in reply else shown
    done.prepare = prepare
    done.refresh = refresh
    done.strip = strip
    return done


def stepped(step: Any, repo: str, task: str, session: str, base: str = "HEAD", reason: str = "") -> Any:
    """One step of the completion loop over MCP (``review_loop.step``), followed by the record of where it stands."""
    result = step(repo, task, session, base, reason)
    if not policy.enabled()[0] or not isinstance(result, dict) or "action" not in result:
        return result
    from g6.harness import completion_hook

    note = adapters.observe_step(repo, task, completion_hook.folder(f"mcp:{session}"), _Step(result))
    if result.get("action") == "stop":
        # The producer recorded and rendered its card before saving the report.
        # Replaying the adapter cannot replace it with a later, broader snapshot.
        result = _viewed(result, repo, task, ("report",), loop=result)
    return _noted(result, note)


class _Step:
    """What a loop step's reply says of the step, for the adapter."""

    def __init__(self, result: dict) -> None:
        from g6.harness.completion_loop import ALREADY_ENDED
        from g6.mcp.review_loop import CHANGED

        self.action = str(result.get("action") or "")
        self.ending = str(result.get("ending") or "")
        self.text = result.get("report", "")
        self.note = ALREADY_ENDED if result.get("note") in (ALREADY_ENDED, CHANGED) else ""
        self.code = refusal_code(result)


def install(server: Any) -> None:
    """Record each call of a tool whose arguments name a repository and a task. Arguments and time only."""
    import anyio
    from fastmcp.server.middleware import Middleware

    class WorkflowObserver(Middleware):
        def __init__(self):
            self._jobs = {}

        async def on_call_tool(self, context: Any, call_next: Any) -> Any:
            started_at, began = now(), time.monotonic()
            try:
                args = context.message.arguments or {}
                name = context.message.name
                repo, task = args.get("repo"), args.get("task")
                frame = None
                poll = name == "metaharness_job"
                # Observation precedes FastMCP validation. An unhashable caller
                # value must reach that validator without a dictionary lookup.
                if poll and isinstance(args.get("job_id"), str):
                    repo, task, frame = self._jobs.get(args.get("job_id"), (None, None, None))
                entries = {"g6_review_patch": "tool_review_patch", "g6_review_until_clean": "tool_review_loop"}
                if (name in entries or poll) and isinstance(repo, str) and isinstance(task, str):
                    try:
                        from g6.harness import session_frame as frames
                    except Exception:
                        return await call_next(context)

                    with _frame_entry(repo, task, "job_poll" if poll else entries[name], args, frame=frame) as entry:
                        active = frames.current()
                        result = await call_next(context)
                        try:
                            # FastMCP may return a ToolResult rather than a raw dictionary.
                            body = result if isinstance(result, dict) else getattr(result, "structured_content", None)
                            if isinstance(body, dict) and body.get("status") == "pending" and entry is not None:
                                entry.status = "pending"
                            elif isinstance(body, dict) and body.get("ok") is False and entry is not None:
                                entry.status, entry.code = "refused", "unknown"
                            if not poll and active is not None and isinstance(body, dict) and isinstance(body.get("job_id"), str):
                                if len(self._jobs) >= 64:
                                    self._jobs.pop(next(iter(self._jobs)))
                                self._jobs[body["job_id"]] = (repo, task, active)
                        except Exception:
                            pass
                        return result
                return await call_next(context)
            finally:
                try:
                    args = context.message.arguments or {}
                    repo, task = args.get("repo"), args.get("task")
                    if policy.enabled()[0] and isinstance(repo, str) and isinstance(task, str) and task.strip() \
                            and context.message.name not in LIFECYCLE:
                        # a request is one call of one session of this process: its id alone repeats across sessions
                        ctx = context.fastmcp_context
                        request = f"{adapters.PROCESS}:{id(getattr(ctx, 'session', None))}:{getattr(ctx, 'request_id', '')}"
                        digest = cloud.sha256(json.dumps(args, sort_keys=True, default=str))
                        await anyio.to_thread.run_sync(lambda: adapters.observe_call(
                            repo, task, context.message.name, request, digest, started_at=started_at,
                            seconds=time.monotonic() - began))
                except Exception:  # noqa: BLE001 - observing a call never changes the call
                    pass

    server.add_middleware(WorkflowObserver())


# -- the lifecycle tools ----------------------------------------------------------------------------------------
def _reply(project: str, item: str, result: dict, summary: str, next_step: str) -> dict:
    """The one way a workflow tool replies: G6's envelope, bound to the project's workflow source, with the fixed
    sentence a withheld reply carries in its place."""
    from g6.core.guidance_builders import envelope_fields, warning_card

    reply = {"ok": True, "result": result, **envelope_fields(
        reliability_label="qualified-draft", warning_card=warning_card(result.get("code", CODE), summary, next_step),
        evidence=[])}
    source = cloud.Source.text(workflow_source(project), item, json.dumps(result, sort_keys=True, default=str))
    return cloud.bind_output(reply, (source,), metadata={"workflow_files": FILES})


def _project(repo: str) -> str | None:
    """The project for ``repo``; None when it is not a full path to a folder. A network or device path is None on its
    words, before anything asks the file system about it (``storage._elsewhere``, as ``repo_tests.checked_repo``)."""
    from pathlib import Path

    from g6.core.storage import _elsewhere

    if not isinstance(repo, str) or _elsewhere(repo):
        return None
    try:
        return project_id(repo) if isinstance(repo, str) and Path(repo).is_absolute() and Path(repo).is_dir() else None
    except (ValueError, OSError):
        return None


def _refused(why: str) -> dict:
    from g6.core.guidance_builders import blocked_reply
    from g6.mcp.consent_controls import public_instructions

    return public_instructions(blocked_reply(f"[G6_E_INPUT_VALIDATION] {why}"))


def _unreadable(project: str, exc: RecordUnreadable) -> dict:
    return _reply(project, "unreadable", {"status": "unreadable", "code": exc.code, "why": exc.why},
                  "A part of the workflow record cannot be read.",
                  "If that part is not a plain file (such as receipts.jsonl with a second name), put it right by hand, "
                  "then ask again. For other unreadable parts: Delete that part of the record (g6_workflow_delete), "
                  "or leave it: the review is not affected.")


def _self_changes(repo) -> list[str]:
    """Read local sources only, without creating a loop or running it."""
    from pathlib import Path

    from g6.harness.workflow.record_md import self_changes

    from g6.core.cloud_consent import sha256
    from g6.core.repair_log import LOG, repair_stats
    from g6.core.storage import state_path
    from g6.metaharness import shadow
    from g6.self_maintenance.envelope import CYCLE_LOG
    from g6.self_maintenance.pacing import SETTINGS_FILE

    root, lineage, source, stats = Path(repo), None, "", {}
    try:
        if (root / SETTINGS_FILE).is_file() and (root / CYCLE_LOG).is_file():
            path = root / shadow.ADOPTIONS
            before = path.read_bytes() if path.is_file() else b""
            lineage = shadow.lineage(root)
            after = path.read_bytes() if path.is_file() else b""
            if before != after:
                lineage = {"current": None}
            source = shadow.ADOPTIONS + ":" + sha256(after)
        log = state_path(*LOG)
        if log.is_file():
            before = log.read_bytes()
            stats = repair_stats(log)
            if before != log.read_bytes():
                stats = {}
            else:
                source += "; repair log:" + sha256(before)
    except Exception:  # noqa: BLE001 - no missing reading becomes a measured change
        return self_changes({"current": None}, {})
    lines = self_changes(lineage, stats, source=source)
    if stats:
        from g6.harness.patch_report import code

        lines[1] += " Evidence " + code(source.split("; repair log:")[-1]) + "."
    return lines


def _expiry(project: str) -> dict:
    """Best-effort housekeeping cannot replace the requested export or correction answer."""
    try:
        return lifecycle.expire(project)
    except Exception:  # noqa: BLE001 - housekeeping never replaces the requested answer
        warnings = []
        lifecycle._expiry_warning(warnings, "record root", ".")
        return {"status": "nothing", "removed": 0, "unknown": 1, "warnings": warnings}


def export(repo: str) -> dict:
    project = _project(repo)
    if project is None:
        return _refused("repo must be the full path of the repository's folder")
    expiry = _expiry(project)
    try:
        moment = datetime.now(UTC)
        summary = {}
        path = lifecycle.export(project, now=moment, self_lines=_self_changes(repo), summary=summary)
    except RecordUnreadable as exc:
        return _unreadable(project, exc)
    except OSError:
        return _reply(project, "export", {"status": "incomplete"},
                      "A file of the export is open or in use elsewhere; the inspection files could not be written now.",
                      "Ask again in a moment.")
    adapters.observe_project(repo, "inspection", cloud.sha256(str(path) + now()), at=now())
    return _reply(project, "export", {
        "status": "written", "file": str(path), **summary,
        "record_file": str(path.with_name(policy.RECORD_MD)),
        "policy_version": policy.POLICY_VERSION, "expires_after_days": policy.RETENTION_DAYS["exports"],
        **({"housekeeping": expiry} if expiry.get("unknown") else {})},
        "inspection.json and RECORD.md were written for the person to open. They describe G6's own review work. "
        + ("No task text or code is in the event record." if summary.get("recording", policy.enabled()[0]) else
           "No record is kept. G6_WORKFLOW_RECORD=on where the server is registered turns it on."),
        "Tell the person where the files are. Do not read them back to them.")


#: The most events one g6_record reply lists, newest first; the counts cover every event in the window.
RECORD_EVENTS = 200
#: g6_record's fixed words. Counts of observed events only: no rate, no counterfactual, no claim the work is right.
RECORD_WORDS = {
    "read": "What G6 recorded about its own review work in this repository over the last {days} days: {events} "
            "events, {reproduced} reproduced findings (tests that failed), {repaired} repaired in a later recorded "
            "review, {open} open. Each event is listed with its event id and SHA-256, the same ones the card at done "
            "cites.",
    "empty": "G6 recorded no events in this repository over the last {days} days. Nothing here establishes that "
             "work was checked.",
    "next": "Show the person the counts and the event ids as recorded. A reproduced finding is a test that failed, "
            "not a ruling on the patch, until the person labels it. Work outside G6 is not in the record.",
    "written": " RECORD.md and inspection.json were refreshed for the person to open.",
}


def _window(days: int) -> str:
    from datetime import UTC, datetime, timedelta

    from g6.harness.workflow.record import format_time

    return format_time(datetime.now(UTC) - timedelta(days=days))


def _row(event) -> dict:
    from g6.core.ledger import digest

    return {"event_id": event.event_id, "kind": event.kind, "at": event.at, "task": event.task, "run": event.run,
            "provenance": event.provenance, "artifact_sha256": event.artifact_sha256,
            "sha256": digest(event.to_body()), "data": event.to_body()["data"]}


def record(repo: str, days: int = 30, write: bool = False) -> dict:
    """Read back this project's recorded events from the last ``days`` days; with ``write``, refresh RECORD.md first."""
    project = _project(repo)
    if project is None or type(days) is not int or not 1 <= days <= policy.RETENTION_DAYS["events"] \
            or type(write) is not bool:
        return _refused("repo must be the full path of the repository's folder, and days a whole number from 1 to "
                        f"{policy.RETENTION_DAYS['events']}")
    from g6.harness.workflow import record_md

    record_file = ""
    try:
        if write:
            lifecycle.expire(project)
            path = lifecycle.export(project, self_lines=_self_changes(repo))
            adapters.observe_project(repo, "inspection", cloud.sha256(str(path) + now()), at=now())
            record_file = str(path.with_name(policy.RECORD_MD))
        held = ProjectRecord(project)
        since = _window(days)
        retained = held.events()
        notes = [note for task in {e.task for e in retained} for note in held.annotations(task)]
    except RecordUnreadable as exc:
        return _unreadable(project, exc)
    except OSError:
        return _reply(project, "record", {"status": "incomplete"},
                      "A file of the record is open or in use elsewhere; it could not be read now.", "Ask again in a moment.")
    rows = [e for e in retained if e.at >= since]
    shown = {e.event_id for e in rows}
    rows += [n for n in notes if n.at >= since or n.data.get("target") in shown]
    rows.sort(key=lambda e: e.at)
    counts = record_md.counts(rows)
    on, why = policy.enabled()
    result = {"status": "read", "days": days, "since": since, "recording": on, **({"recording_note": why} if why else {}),
              "counts": counts, "findings": list(reversed(record_md.findings(rows))),
              "events": [_row(e) for e in reversed(rows[-RECORD_EVENTS:])],
              "events_omitted": max(0, len(rows) - RECORD_EVENTS),
              "policy_version": policy.POLICY_VERSION, **({"record_file": record_file} if record_file else {})}
    summary = (RECORD_WORDS["read"].format(days=days, **counts) if rows else RECORD_WORDS["empty"].format(days=days))
    return _reply(project, "record", result, summary + (RECORD_WORDS["written"] if write else ""), RECORD_WORDS["next"])


def correct(repo: str) -> dict:
    project = _project(repo)
    if project is None:
        return _refused("repo must be the full path of the repository's folder")
    expiry = _expiry(project)
    try:
        result = lifecycle.apply_corrections(project)
    except RecordUnreadable as exc:
        return _unreadable(project, exc)
    except OSError:
        return _reply(project, "correct", {"status": "incomplete"},
                      "A file of the record is open or in use elsewhere; corrections could not be applied now.",
                      "Ask again to apply the corrections.")
    if expiry.get("unknown"):
        result = {**result, "housekeeping": expiry}
    if result.get("applied"):
        adapters.observe_project(repo, "correction_applied", cloud.sha256(json.dumps(result) + now()), at=now(),
                                 data={"applied": result["applied"]})
    return _reply(project, "correct", result,
                  "corrections.json was read from the project's folder; a correction is added beside an entry and "
                  "never changes it.", "Tell the person what was applied, or which line or entry G6 could not read.")


async def delete(repo: str, ctx: Any, scope: str = "task", task: str = "", run: str = "") -> dict:
    from g6.mcp.consent import elicit
    from g6.mcp.consent_transport import consent_form

    project = _project(repo)
    if project is None or scope not in lifecycle.SCOPES:
        return _refused("repo must be the full path of the repository's folder, and scope one of run, task, project")
    try:
        ident = {"project": lambda: project, "run": lambda: run,
                 "task": lambda: adapters.identities(repo, task)[1] if task.strip() else ""}[scope]()
    except Exception:  # noqa: BLE001 - a repository G6 cannot read names no task
        ident = ""
    if not ident:
        return _refused("name the task (its text, as given to the review) or the run (its id in inspection.json)")
    removes = ("the project's whole record, your corrections.json included, and the inspection file"
               if scope == "project" else "its files, every entry about it in the record's other files (corrections, "
               "decisions, feedback) and the inspection file made from them; your own corrections.json is not changed")
    message = (f"Delete {SCOPE_WORDS[scope]} from G6's local workflow record? G6 removes {removes}, and keeps one "
               "receipt that says a deletion happened. Saved reviews, questions and answers are not touched. Nothing "
               "already shared is recalled. This cannot be undone.")
    with consent_form():     # fixed words only: the dialog shows nothing from the record
        action, content, _error = await elicit(ctx, message, DELETE_FORM)
    name = content.get("name") if isinstance(content, dict) else None
    if action != "accept" or not isinstance(content, dict) or content.get("confirm") != "delete" \
            or not isinstance(name, str) or not name.strip():
        return _reply(project, "delete", {"status": "not_changed", "dialog": action, "removed": 0, "how": NOT_CHANGED},
                      "Nothing was deleted: the person did not confirm it in the client's dialog.",
                      "Do not ask again. The person can use corrections.json if their client has no dialog.")
    result = lifecycle.delete(project, scope=scope, ident=ident, by=name.strip())
    summary = (result["why"] if result["status"] == "incomplete" else
               "Nothing was deleted." if not result["removed"] else
               "The person confirmed the deletion in the client's dialog." if result["status"] == "deleted" else
               "Part of the record was deleted; the deletion is not complete.")
    guidance = ("Part of the record was deleted; the deletion is not complete. "
                if result["status"] == "incomplete" and result["removed"] else "")
    return _reply(project, "delete", result, summary,
                  guidance + "Tell the person what was removed and ask again to finish the deletion."
                  if result["status"] == "incomplete" else
                  "Tell the person what was removed. Saved reviews and answers are kept by their own rules.")


NOT_ADMITTED = ("[G6_E_WORKFLOW_NOT_ADMITTED] Suggestions are not switched on: the measured gate that admits them has not "
                "been passed, or the person has turned the view down. Nothing was shown or recorded.")
DECIDE_FORM = {"type": "object", "properties": {
    "decision": {"type": "string", "enum": ["adopt", "dismiss for this task", "dismiss for this project", "reopen"],
                 "description": "What you decide. No reason is asked for."},
    "expires_in_days": {"type": "integer", "minimum": 1, "maximum": 365,
                        "description": "Optional, for a dismissal: show it again after this many days."},
    "name": {"type": "string", "description": "Your name (recorded as supplied, not authenticated)"}},
    "required": ["decision", "name"]}
CHOICES = {"adopt": ("adopted", "task"), "dismiss for this task": ("dismissed", "task"),
           "dismiss for this project": ("dismissed", "project"), "reopen": ("reopened", "task")}


async def decide(repo: str, task: str, intervention_id: str, ctx: Any) -> dict:
    from datetime import UTC, datetime, timedelta

    from g6.operator.store import utc

    from g6.harness.workflow import suggest
    from g6.harness.workflow.decisions import Decisions
    from g6.harness.workflow.record import TIME_FORMAT
    from g6.mcp.consent import elicit

    project = _project(repo)
    if project is None or not isinstance(task, str) or not task.strip():
        return _refused("repo must be the full path of the repository's folder, and task the task's text")
    if view.level() != "suggestions":
        from g6.core.guidance_builders import blocked_reply
        from g6.mcp.consent_controls import public_instructions

        return public_instructions(blocked_reply(NOT_ADMITTED))
    try:
        task_id = adapters.identities(repo, task)[1]
        record = ProjectRecord(project)
        shown = suggest.displayed(record.events(task=task_id), intervention_id)
    except RecordUnreadable as exc:
        return _unreadable(project, exc)
    except Exception:  # noqa: BLE001 - a repository G6 cannot read names no task
        return _refused("repo must be a git repository's folder")
    if shown is None:
        return _reply(project, "decide", {"status": "not_shown", "recorded": False},
                      "G6 has not shown that suggestion for this task, so there is nothing to decide.",
                      "Use the intervention_id of a suggestion in a review reply's workflow field.")
    said, target = suggest.WORDS[shown.data["kind"]], shown.data.get("target") or ""
    message = (f"G6 suggested, for this task: {said}" + (f" ({target})" if target else "") + ". Adopt it, dismiss it or "
               "reopen it? A dismissal is for this task's text unless you choose the project, and it is kept: G6 does "
               "not show the suggestion again until you reopen it, an expiry you choose here passes, the task's stated "
               "outcome is replaced, or 365 days pass (the storage policy's period for decisions). No reason is asked "
               "for. A finding in the report is not a suggestion and is never hidden by this.")
    began, at = time.monotonic(), now()
    action, content, _error = await elicit(ctx, message, DECIDE_FORM)      # shows workflow data: section 16 applies
    import uuid

    adapters.observe_dialog(repo, task, "suggestion_decision", action, at=at, seconds=time.monotonic() - began,
                            native=uuid.uuid4().hex)      # each dialog shown is one event, even two in a second
    choice = content.get("decision") if isinstance(content, dict) else None
    name = content.get("name") if isinstance(content, dict) else None
    days = content.get("expires_in_days") if isinstance(content, dict) else None
    if action != "accept" or choice not in CHOICES or not isinstance(name, str) or not name.strip() \
            or not (days is None or type(days) is int and 1 <= days <= 365):
        return _reply(project, "decide", {"status": "not_recorded", "dialog": action, "recorded": False,
                                         "how": "Nothing was recorded: neither adoption nor dismissal. Without a dialog "
                                         "the person can add a decision entry to corrections.json and ask G6 to "
                                         "apply corrections."},
                      "Nothing was decided: the person did not answer in the client's dialog.",
                      "Do not ask again and do not decide for them.")
    decision, scope = CHOICES[choice]
    expires = (utc(datetime.now(UTC)) + timedelta(days=days)).strftime(TIME_FORMAT) if days and decision == "dismissed" else None
    Decisions(project).record(intervention_id, decision, task=task_id, scope=scope, by=name.strip(), at=now(),
                              expires_at=expires, reopen_rule="outcome_superseded" if decision == "dismissed" else "never",
                              outcome_sha256=shown.data.get("outcome_sha256") or "")      # on disk before the reply
    if decision != "reopened":
        suggest.record_event(record, task_id, f"suggestion_{decision}", {
            "intervention_id": intervention_id, **{key: shown.data[key] for key in ("kind", "target", "scope")}},
            at=now(), native=now())
    return _reply(project, "decide", {"status": "recorded", "recorded": True, "decision": decision, "scope": scope,
                                     "expires_at": expires, "intervention_id": intervention_id},
                  "The person's decision was recorded before this reply.",
                  "A dismissed suggestion is not shown again except for a reason G6 states.")


FEEDBACK_FORM = {"type": "object", "properties": {
    "answer": {"type": "string", "enum": ["easier", "no_different", "harder", "skip"],
               "description": "Your answer. Skip is fine."},
    "do_not_ask_again": {"type": "boolean", "description": "Tick to stop G6 asking this in this repository."}},
    "required": ["answer"]}


def _has_dialog(ctx: Any) -> bool:
    """Whether the client said it can show a form. Anything else means the question is not asked."""
    try:
        return getattr(ctx.session.client_params.capabilities, "elicitation", None) is not None
    except (AttributeError, RuntimeError, TypeError):
        return False


def _feedback_reply(project: str, result: dict, summary: str, next_step: str, *, text: str = "") -> dict:
    """A feedback reply: bound to the project's feedback source, a grant of its own."""
    from g6.core.guidance_builders import envelope_fields, warning_card
    from g6.harness.workflow.feedback import feedback_source

    reply = {"ok": True, "result": result, **envelope_fields(
        reliability_label="qualified-draft", warning_card=warning_card(CODE, summary, next_step), evidence=[])}
    source = cloud.Source.text(feedback_source(project), "feedback", text + json.dumps(result, sort_keys=True))
    return cloud.bind_output(reply, (source,), metadata={"workflow_files": FILES})


async def feedback(repo: str, task: str, ctx: Any, text: str = "") -> dict:
    from datetime import UTC, datetime

    from g6.operator.store import utc

    from g6.harness import question_store as qs
    from g6.harness.workflow import feedback as fb
    from g6.mcp.consent import elicit
    from g6.mcp.consent_transport import consent_form

    project = _project(repo)
    if project is None or not isinstance(task, str) or not task.strip():
        return _refused("repo must be the full path of the repository's folder, and task the task's text")
    try:
        task_id = adapters.identities(repo, task)[1]
    except Exception:  # noqa: BLE001 - a repository G6 cannot read names no task
        return _refused("repo must be a git repository's folder")
    try:
        store = fb.FeedbackStore(project)
        if text.strip():       # volunteered: kept as relayed, nothing asked, no budget spent
            try:
                store.unsolicited(task_id, text.strip()[:fb.MAX_TEXT], relayed_by="the agent", at=now())
            except RecordOff as off:        # the record's switch, at the store: nothing was written
                return _feedback_reply(project, {"status": "not_kept", "asked": False, "why": off.why},
                                       "The feedback was not kept: G6's workflow record is off on this computer.",
                                       "Nothing further is asked. The person can turn the record on where the G6 "
                                       "server is registered.")
            return _feedback_reply(project, {"status": "kept", "asked": False, "provenance": "attributed_label",
                                             "note": "relayed by the agent, not authenticated"},
                                   "The feedback was kept on this computer, as relayed.", "Nothing further is asked.",
                                   text=text)
        questions = qs.TaskQuestions(task_id)
        state = questions.state() if questions.exists() else qs.State(default=qs.default_budget()[0],
                                                                      budget_note=qs.default_budget()[1])
        reached = any(e.kind == "report_returned" for e in ProjectRecord(project).events(task=task_id))
        ok, why = fb.may_invite(project, task_id, questions=state, report_reached=reached, dialog=_has_dialog(ctx),
                                now=utc(datetime.now(UTC)))
        if ok:                  # both written before the dialog opens. The week's invitation first: losing that race
            try:                # must not cost the task its one question (A's budget matters more than this one)
                invitation = store.reserve_invitation(task_id, now=utc(datetime.now(UTC)))
                try:
                    questions.reserve("feedback")
                except qs.BudgetSpent as spent:
                    store.close(invitation, "unavailable", shown_at=now(), back_at=now(), seconds=0.0)
                    ok, why = False, str(spent)
            except fb.InvitationRefused as refused:
                ok, why = False, str(refused)
    except (RecordUnreadable, qs.StoreUnreadable):
        ok, why = False, "a store G6 keeps for this task cannot be read, so it asks nothing"
    if not ok:
        return _feedback_reply(project, {"status": "not_asked", "asked": False, "why": why},
                               "G6 did not ask the feedback question.", "Do not ask it yourself, and do not answer for "
                               "the person. Feedback they volunteer can be passed in volunteered.")
    adapters.observe_task(repo, task, "feedback_invited", invitation, at=now())
    shown_at, began = now(), time.monotonic()
    with consent_form():        # fixed words only: the dialog shows nothing from the record
        action, content, _error = await elicit(
            ctx, fb.QUESTION + " This is about G6 on the task you just finished. Skipping is fine, G6 asks at most once "
            "a week in this repository, and your answer changes nothing in the review.", FEEDBACK_FORM)
    seconds, back_at = time.monotonic() - began, now()
    answer = content.get("answer") if isinstance(content, dict) else None
    result = {"decline": "declined", "cancel": "cancelled", "unavailable": "unavailable"}.get(action, "invalid")
    if action == "accept" and answer in fb.OPTIONS:
        result = "skipped" if answer == "skip" else "answered"
    store.close(invitation, result, option=answer if result == "answered" else "", shown_at=shown_at, back_at=back_at,
                seconds=seconds)                                          # written before the reply
    adapters.observe_dialog(repo, task, "feedback", result, at=shown_at, seconds=seconds, native=invitation)
    if result == "answered":
        adapters.observe_task(repo, task, "feedback_answered", invitation, at=back_at, data={"option": answer},
                              provenance="person_confirmed")
    if isinstance(content, dict) and content.get("do_not_ask_again") is True:
        store.opt("out", by="the person, in the feedback form", at=back_at, via="form")
    return _feedback_reply(project, {"status": result, "asked": True, "retried": False},
                           "The person answered in the client's dialog." if result == "answered" else
                           "The question was shown once and not answered; it is not asked again this week.",
                           "Do not ask again and do not answer for the person.")


def register(server: Any, context_type: Any) -> None:
    """Add the lifecycle tools and the call observer to ``server``."""
    from g6.core.consent_declarations import TOOLS as DECLARED

    def g6_workflow_export(repo: str) -> dict:
        """Write inspection.json and the readable RECORD.md beside it, from G6's recorded review events (codes,
        counts, times and digests; no task text or code). Both stay in the project's local workflow folder and expire
        after 30 days. With recording off, RECORD.md says no record is kept and how to turn it on. repo: the repository's
        folder, a full path. The reply adds record_file and counts and never repeats either file.
        Without the person's grant for the workflow source the files are still written and the reply
        is withheld. Runs no model and no code."""
        return export(repo)

    def g6_workflow_correct(repo: str) -> dict:
        """Apply the corrections.json the person wrote in the project's folder (beside inspection.json): each entry
        annotates or supersedes one recorded entry, or asks for a deletion. It takes no correction as an argument: you
        cannot correct the record for the person. A file G6 cannot read changes nothing, and the reply names the line
        or entry, never the content. repo: the repository's folder, a full path."""
        return correct(repo)

    async def g6_workflow_delete(repo: str, ctx: Any, scope: str = "task", task: str = "", run: str = "") -> dict:
        """Delete part of G6's local workflow record after the person confirms in the client's own dialog: one run
        (scope "run", run: its id from inspection.json), one task (scope "task", task: the task's text as given to
        g6_review_patch) or the whole project record (scope "project"). No argument confirms it and you never answer
        the dialog; a decline, a cancel or a client without a dialog deletes nothing. Saved reviews, questions and
        answers are kept. repo: the repository's folder, a full path."""
        return await delete(repo, ctx, scope=scope, task=task, run=run)

    async def g6_suggestion_decide(repo: str, task: str, intervention_id: str, ctx: Any) -> dict:
        """Ask the person, in the client's own dialog, to adopt, dismiss or reopen one suggestion G6 showed for a task
        (intervention_id: from the suggestion in a review reply's workflow field; task: the task's text as given to
        the review). It takes no decision: no argument adopts or dismisses, you never answer the dialog, and a
        decline, a cancel or a client without a dialog records nothing. The decision is kept before the reply; a
        dismissed suggestion is not shown again except for a reason G6 states. A finding in the report is not a
        suggestion and cannot be dismissed. repo: the repository's folder, a full path."""
        return await decide(repo, task, intervention_id, ctx)

    async def g6_feedback(repo: str, task: str, ctx: Any, volunteered: str = "") -> dict:
        """Feedback from the person about G6 on a task. With volunteered: keep what the person said unasked (pass it as
        they said it); nothing is asked. With none: G6 may ask them once, in the client's own dialog, "Did this make
        your work easier?", and only if they opted in, the task has its report, no behaviour question is pending, the
        task's question budget has room and this repository had no such question in seven days; otherwise it asks
        nothing and says why. You never answer it, there is no answer argument, and it is not retried. The answer
        changes nothing in a review. repo: the repository's folder, a full path; task: the task's text."""
        return await feedback(repo, task, ctx, text=volunteered)

    def g6_record(repo: str, days: int = 30, write: bool = False) -> dict:
        """Read back what G6 recorded about its own review work in this repository over the last ``days`` days (1
        to 180): counts of observed events, the reproduced findings (tests that failed) with whether a later recorded
        review repaired them and the person's labels on them, what was not checked, and each event with its event id
        and SHA-256: the same ones the card at done cites, so any card line can be traced to its record. Codes,
        counts, times and digests only; no task text or code. Read-only: with write true it first refreshes
        RECORD.md and inspection.json in the project's local workflow folder, as g6_workflow_export does. Without the
        person's grant for the workflow source the reply is withheld. Runs no model and no code. repo: the
        repository's folder, a full path."""
        return record(repo, days=days, write=write)

    g6_workflow_delete.__annotations__["ctx"] = g6_suggestion_decide.__annotations__["ctx"] = context_type
    g6_feedback.__annotations__["ctx"] = context_type
    for tool in (g6_workflow_export, g6_workflow_correct, g6_workflow_delete, g6_suggestion_decide, g6_feedback,
                 g6_record):
        if tool.__name__ not in DECLARED:      # g6_record until its consent declaration is issued
            continue
        tool._g6_declaration = DECLARED[tool.__name__]
        server.tool()(tool)
    install(server)


__all__ = ["CODE", "FILES", "HELP", "RECORD_WORDS", "TOOLS", "correct", "decide", "delete", "export", "feedback",
           "finishing", "install", "record", "register", "stepped"]
