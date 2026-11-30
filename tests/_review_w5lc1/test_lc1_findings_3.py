"""Lifecycle follow-up review 1 (at c0e8ed2c), third file: what a writer can leave behind a deletion."""
import json

from g6.harness.workflow import lifecycle, policy, typed_writer

from tests._review_w5lc1.lc1kit import (OTHER_SESSION, OTHER_TASK, PROJECT, TASK, index_path, names_anywhere,
                                        new_record, read, send, start, usage_path)


def _delete(scope="task", ident=TASK, **kwargs):
    return lifecycle.delete(PROJECT, scope=scope, ident=ident, by="reviewer", **kwargs)


# -- L-12: "new sessions can only refer to retained runs" is not so: a session that starts during a deletion ----------
def test_l12_a_session_that_starts_during_a_task_deletion_does_not_leave_the_task_named(home, monkeypatch):
    record = new_record()
    run = start(record)
    real, replies = typed_writer.reserve_sequence, []

    def preempted(*args, **kwargs):
        # The writer has seen the run and read it. Before it reserves, another G6 server deletes the task: this
        # session has no file yet, so the deletion found no gate to freeze and no pair to scrub.
        if not replies:
            replies.append(_delete())
        return real(*args, **kwargs)
    monkeypatch.setattr(typed_writer, "reserve_sequence", preempted)
    written = send(record, run)                     # the first typed event of a new coding session
    assert replies[0]["status"] == "deleted" and written.status == "missing"
    named = names_anywhere(record.root, TASK, run, str(int(run, 16)))
    assert named == [], (f"after the reply 'deleted' these files name the task or its run: {named}; "
                         f"index: {read(index_path(record))}; accounting: {read(usage_path(record))}")


# -- L-13: a session whose accounting was lost (a state the contract admits) makes a task deletion unfinishable --------
def test_l13_a_task_deletion_finishes_when_a_sessions_accounting_no_longer_lists_its_other_task(home):
    record = new_record()
    other = start(record, "origin-b", task=OTHER_TASK)
    assert send(record, other, task=OTHER_TASK).status == "written"         # SESSION has an event in OTHER_TASK
    usage_path(record).unlink()                                             # "an index ahead of ... missing accounting"
    run = start(record)
    assert send(record, run).status == "written"                            # then SESSION writes in TASK
    assert read(usage_path(record))["runs"] == [[TASK, int(run, 16)]]       # the writer lists only what it touched since
    replies = [_delete()["status"] for _ in range(3)]
    assert replies[-1] in ("deleted", "refused"), (
        f"three requests in a row: {replies}; the index still names the task: "
        f"{read(index_path(record))['current_task'] == TASK}")


# -- L-1, over MCP: the tool raises instead of replying ----------------------------------------------------------------
def test_l1_the_mcp_tool_replies_when_a_session_file_cannot_be_read(home, monkeypatch):
    import asyncio
    from contextlib import nullcontext

    from g6.mcp import consent, consent_transport, workflow

    record = new_record()
    other = start(record, "origin-b", task=OTHER_TASK)
    assert send(record, other, task=OTHER_TASK, session=OTHER_SESSION).status == "written"
    usage = usage_path(record, OTHER_SESSION)
    usage.with_name(usage.name + policy.PART).write_bytes(b"")        # a write of that session's accounting failed

    async def accepted(*args):
        return "accept", {"confirm": "delete", "name": "person"}, None
    monkeypatch.setattr(workflow, "_project", lambda repo: PROJECT)
    monkeypatch.setattr(consent, "elicit", accepted)
    monkeypatch.setattr(consent_transport, "consent_form", nullcontext)
    try:
        reply = asyncio.run(workflow.delete("synthetic", None, scope="run", run="9" * 32))
    except Exception as raised:                     # noqa: BLE001
        raise AssertionError(f"g6_workflow_delete raised {type(raised).__name__} to the client") from None
    assert reply["result"]["status"] == "refused"


# -- L-1, corrections path: the person's entry is blamed, in a decoder's words, for a session file G6 cannot read ------
def test_l1_a_corrections_entry_for_an_unknown_task_gets_the_fixed_words_beside_a_damaged_session_file(home):
    record = new_record()
    other = start(record, "origin-b", task=OTHER_TASK)
    assert send(record, other, task=OTHER_TASK, session=OTHER_SESSION).status == "written"
    index_path(record, OTHER_SESSION).write_bytes(b"\xff\xfe{not json")
    (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"action": "delete", "scope": "task", "id": "9" * 64, "by": "person"}]}), encoding="utf-8")
    result = lifecycle.apply_corrections(PROJECT)
    assert result["problems"] == ["entry 1: its scope is run, task or project, and its id is that run's or task's id, "
                                  "as the inspection file gives it"], result["problems"]
