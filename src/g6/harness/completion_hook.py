# SPDX-License-Identifier: Apache-2.0
"""The completion loop's hooks for Claude Code (``plugins/g6``): ``python -P -m g6.harness.completion_hook prompt`` runs on
``UserPromptSubmit`` and ``... stop`` on ``Stop``, each reading the hook's JSON on its standard input. -P keeps the
project's folder off the import path, so nothing in it runs in G6's process.

``prompt``: what the person asks before the loop starts testing is the task, and HEAD at their first prompt the base commit,
so a commit the agent makes later cannot move it. With ``G6_LOOP_SCOUTS=before_fix`` in the person's key file, the first
prompt also runs the scouts (``completion_loop.prepare``) and gives the agent what they found as ``additionalContext``.
Nothing heavy is imported until a hook has work to do. A prompt retry with the same repository/task/base repeats its finish
record and keeps its run. A new task receives the previous task's report, then arms another loop (``_again``).
Its base is HEAD at that prompt, and it has a folder of its own
(``current``). A session's prompts take turns (``_one_prompt``). When a task starts (a session's first prompt, or one that
arms a new loop) the agent is also told, after anything the scouts found, which G6 calls may fit the task and when to call
G6 (``_hint``): at most 60 words, never the prompt's own, off where the person's key file says ``G6_HINTS=off``.

``stop`` checks each Python change after the boundary check. The calling client's installed host generates tool-less
scout probes by default. The other model family reviews only shared sources; missing consent is reported. Reproduced
defects go back to the agent within the repair limit. ``G6_LOOP_BLOCK=off`` in the key file disables blocking.
``completion_loop.advance``, for a session with a task; with none, because no prompt hook saw it, the task is read
from the transcript and HEAD is the base. ``{"decision": "block", "reason": ...}`` hands the repair text back to the agent;
when the stop rule fires the turn ends and ``systemMessage`` shows the report. What the agent said as it stopped goes with
each call, from the hook's ``last_assistant_message`` where Claude Code gives one and else from the transcript, as it is the
agent's reason if it left the code as it was. Where the reviewer loop did not run, ``systemMessage`` shows the model-free
review and how to opt in, or the guard that prevented any check: a turn never ends with the work silently untested.

``tool``: on ``PostToolUse`` after a G6 tool, one line of ``additionalContext`` when the reply's ``repair`` block is the
agent's to make (``g6.mcp.repair``), once per code in a session; off with ``G6_HINTS=off``.

The hooks are a convenience, not a security boundary. A failure never holds the person's turn or the agent's: it ends with
one line on standard error, and only exit 2 would block, which these never give. A session's folder is named by a digest,
so nothing in a hook's input can name a path. Inside a scout's session (``CHILD``) they do nothing, whatever settings that
session reads.
"""
from __future__ import annotations

from g6.core.decoder_limits import json_value as _decode_json

import hashlib
import json
import os
import re
import sys
import time
from contextlib import ExitStack, contextmanager
from functools import wraps
from pathlib import Path
from typing import Any

from g6.core.storage import state_path
from g6.core import cloud_consent as cloud
from g6.harness import completion_record

#: Set in a scout's session.
CHILD = "G6_COMPLETION_LOOP_CHILD"
#: What a stop says with no repository to test in.
NO_REPOSITORY = ("G6's completion loop did not run: this folder is not a git repository with a commit, so there is no base to "
                 "test the work against. Nothing was tested.")
#: How long a prompt waits for another of its session: past this the hook fails, says so, and the prompt goes ahead.
PROMPT_WAIT = 30.0
#: A file in a run's folder: a turn ended there with no loop run, which nothing in its state can say (``on_stop``).
TURN_ENDED = ".turn_ended"
#: The line in the person's key file that turns off the hint a task starts with: ``G6_HINTS=off``.
HINTS_LINE = "G6_HINTS"
#: Larger values came from repair 2's boot-relative clock, not durable session order.
_HOOK_ORDER_LIMIT = 10**12
#: This call did durable work even though its review step could not run.
_STEP_DEFERRED = "Another review step is running; this review step is deferred to a later call."


def folder(session_id: str) -> Path:
    """A session's state folder."""
    return state_path("completion_loop", hashlib.sha256(str(session_id).encode("utf-8")).hexdigest()[:32])


def current(session_id: str, asked: dict) -> Path:
    """The folder of the session's current loop. Its first keeps the session's own, which also holds ``task.json``. One a later
    prompt armed has its own, named by the session, the base at that prompt and its place in the session: two loops on one
    base, with nothing committed between them, are two runs, and each keeps its rounds and its row."""
    run = asked.get("run", 0)
    return folder(f"{session_id}:{asked['base']}:{run}") if run else folder(session_id)


def _one_prompt(session: Path) -> Any:
    """One prompt hook of a session at a time, held from before it reads ``task.json`` until after it writes: what a prompt does
    depends on what it reads, so a prompt acting on an earlier read could arm a run another prompt had armed, and wipe what that
    run found. The lock is the operating system's, so it dies with its process. The scouts run outside it."""
    from g6.workspace._coordination import Coordination

    session.mkdir(parents=True, exist_ok=True, mode=0o700)
    return Coordination(session / ".prompt").mutex(wait=PROMPT_WAIT)


def _here(cwd: str) -> tuple[Path, str] | None:
    """The repository at ``cwd`` and its HEAD; None outside a repository with a commit, where there is nothing to test the
    work against."""
    from g6.core.storage import _elsewhere
    from g6.workforce import repo_tests

    if _elsewhere(str(cwd)):   # a network or device folder is never asked about (``repo_tests.checked_repo``)
        return None
    try:
        top = repo_tests._git(Path(cwd), "rev-parse", "--show-toplevel").decode("utf-8", "replace").strip()
        repo = repo_tests.checked_repo(top)
        return repo, repo_tests._git(repo, "rev-parse", "--verify", "-q", "HEAD").decode().strip()
    except repo_tests.RepoRefused:
        return None


def _record(session: Path, cwd: str, task: str) -> dict | None:
    """The task, and HEAD now as its base commit, in the session's folder; None outside a repository with a commit."""
    here = _here(cwd)
    if here is None:
        return None
    session.mkdir(parents=True, exist_ok=True, mode=0o700)
    asked = {"repo": str(here[0]), "task": task, "base": here[1]}
    completion_record.write_retained(session / 'task.json', json.dumps(asked).encode('utf-8'))
    return asked


def _task(session: Path) -> dict:
    """Read the task binding from exactly the bytes its producer completed, in its shape: its repository, task and base
    strings and its run number (``completion_records.read_task``)."""
    from g6.harness import completion_records as records

    try:
        expected = (session / 'task.sha256').read_text(encoding='ascii')
        return records.read_task(cloud.read_retained(session / 'task.json', expected), exact=False)
    except (OSError, TypeError, ValueError, RecursionError, MemoryError):
        cloud.record_sources((cloud.UNKNOWN,))
        raise ValueError(f'{cloud.REQUIRED}: {cloud.WITHHELD}') from None


def _joined(earlier: str, task: str) -> str:
    """Keep the task's identity when a previous Stop had no task."""
    return f"{earlier}\n\n{task}" if earlier.strip() else task


def _join_read(path: Path, default):
    """Single-file checked journals survive an interrupted projection write."""
    if not path.exists():
        return default
    try:
        envelope = _decode_json(path.read_bytes())
        payload = envelope['payload']
        if envelope['sha256'] != cloud.sha256(completion_record.canonical(payload)):
            raise ValueError('prompt join checksum mismatch')
        return payload
    except (OSError, TypeError, ValueError, KeyError, RecursionError, MemoryError):
        cloud.record_sources((cloud.UNKNOWN,))
        raise ValueError(f'{cloud.REQUIRED}: {cloud.WITHHELD}') from None


def _join_write(path: Path, payload) -> None:
    completion_record.replace_bytes(path, completion_record.canonical(
        dict(payload=payload, sha256=cloud.sha256(completion_record.canonical(payload)))))


def _recover_join_task(session: Path) -> bool:
    """Replay this journal's task and input receipt under the prompt lock."""
    path = session / 'prompt_join_task.json'
    update = _join_read(path, None)
    if update is None:
        return False
    target = session / 'task.json'
    body = completion_record.canonical(update['next'])
    present = cloud.sha256(target.read_bytes()) if target.exists() else None
    if present not in (update['before'], cloud.sha256(body)):
        raise ValueError(f'{cloud.REQUIRED}: {cloud.WITHHELD}')
    if 'input' in update:
        receipt = session / 'prompt_input.json'
        receipt_body = completion_record.canonical(update['input'])
        present_input = cloud.sha256(receipt.read_bytes()) if receipt.exists() else None
        if present_input not in (update['input_before'], cloud.sha256(receipt_body)):
            raise ValueError(f'{cloud.REQUIRED}: {cloud.WITHHELD}')
        completion_record.write_retained(receipt, receipt_body)
    completion_record.write_retained(target, body)
    path.unlink()
    return True


def _write_join_task(session: Path, asked: dict, *, prompt: str | None = None) -> None:
    target = session / 'task.json'
    before = cloud.sha256(target.read_bytes()) if target.exists() else None
    update = dict(before=before, next=asked)
    if prompt is not None:
        receipt = session / 'prompt_input.json'
        update.update(input=dict(binding=asked, prompt=prompt),
                      input_before=cloud.sha256(receipt.read_bytes()) if receipt.exists() else None)
    # Publish the intent before either two-file projection can be interrupted.
    _join_write(session / 'prompt_join_task.json', update)
    _recover_join_task(session)


def _pending_joins(session: Path) -> list[dict]:
    pending = _join_read(session / 'prompt_pending.json', [])
    if (not isinstance(pending, list) or any(not isinstance(one, dict)
            or type(one.get('sequence')) is not int or one['sequence'] < 1
            or not isinstance(one.get('prompt'), str) for one in pending)):
        raise ValueError(f'{cloud.REQUIRED}: {cloud.WITHHELD}')
    if len({one['sequence'] for one in pending}) != len(pending):
        raise ValueError(f'{cloud.REQUIRED}: {cloud.WITHHELD}')
    return sorted(pending, key=lambda one: one['sequence'])


def _queue_join(session: Path, asked: dict, task: str, sequence: int) -> None:
    pending = _pending_joins(session)
    # A retry repeats the last accepted input, including one not yet applied.
    same = _same_prompt(session, asked, task) or (pending and pending[-1]['prompt'] == task)
    if not same:
        pending.append(dict(sequence=sequence, prompt=task))
        _join_write(session / 'prompt_pending.json', pending)


def _prepare_joins(event: dict, session: Path, *, progress: set[str] | None = None) -> bool:
    """Drain accepted prompts before dispatch, under prompt then step locks.

    task.json carries the applied ticket in the same write as the joined task.
    If a process dies before queue cleanup, the next handler skips that ticket.
    A checked intent journal recovers a crash between task.json and its checksum.
    """
    from g6.harness import completion_loop as loop
    from g6.workspace._envelope import BUSY as WORKSPACE_BUSY, WorkspaceRefused

    if _recover_join_task(session) and progress is not None:
        progress.add('recovered switch')
    if not (session / 'task.json').exists():
        return True
    pending = _pending_joins(session)
    # The checked route is itself the accepted switch intent. Recover it even
    # on Stop with no pending input, before a different prompt can replace it.
    _resume_prompt_handoff(event, session, progress=progress)
    while True:
        asked = _task(session)
        run = current(event['session_id'], asked)
        state = loop._load(run)
        # A surviving finish must not route around damaged typed state before
        # Stop has reported it. Only readable runs can repair old bindings.
        record = loop._finish_record(run) if loop.records.readable(state) else None
        binding = loop._task_binding(asked['repo'], asked['task'], asked['base'])
        mismatch = record is not None and record['completion']['binding'] != binding
        if not pending and not mismatch:
            return True
        try:
            with loop._held(run):
                state = loop._load(run)
                record = loop._finish_record(run) if loop.records.readable(state) else None
                if record is not None and record['completion']['binding'] != binding:
                    # Repair an old Stop race by keeping the old record in its
                    # own run and carrying the full joined instruction forward.
                    previous = {**asked, **record['completion']['binding']}
                    if not _again(event, previous, state, asked['task'], fresh_task=asked['task']):
                        return False
                    if progress is not None:
                        progress.add('published handoff')
                    continue
                if not pending:
                    return True
                one = pending[0]
                applied = asked.get('joined_sequences', [])
                if one['sequence'] not in applied:
                    if record is not None or state.get('done'):
                        if not _again(event, asked, state, one['prompt'], joined_sequence=one['sequence']):
                            return False
                        if progress is not None:
                            progress.add('published handoff')
                    else:
                        joined = asked['task'] if _same_prompt(session, asked, one['prompt']) else _joined(
                            asked['task'], one['prompt'])
                        fresh = {**asked, 'task': joined, 'joined_sequences': [*applied, one['sequence']]}
                        _write_join_task(session, fresh, prompt=one['prompt'])
                        if progress is not None:
                            progress.add('joined instruction')
                pending.pop(0)
                _join_write(session / 'prompt_pending.json', pending)
                if progress is not None:
                    progress.add('acknowledged instruction')
        except WorkspaceRefused as exc:
            if exc.code != WORKSPACE_BUSY:
                raise
            return False


def _same_prompt(session: Path, asked: dict, task: str) -> bool:
    """A retry receipt belongs to exactly the task snapshot it accumulated."""
    if task == asked['task']:
        return True
    path = session / 'prompt_input.json'
    if not path.exists():
        return False
    try:
        expected = path.with_suffix('.sha256').read_text(encoding='ascii')
        previous = _decode_json(cloud.read_retained(path, expected))
        return previous == dict(binding=asked, prompt=task)
    except (OSError, TypeError, ValueError, RecursionError, MemoryError):
        cloud.record_sources((cloud.UNKNOWN,))
        raise ValueError(f'{cloud.REQUIRED}: {cloud.WITHHELD}') from None


def _again(event: dict, asked: dict, ended: dict, task: str, *, fresh_task: str | None = None,
           joined_sequence: int | None = None) -> bool:
    """A new loop after one that ended, or after a turn that ran none on a commit that has since moved: a commit nobody is on
    is no base. Its base is HEAD now, and its task this prompt, with the earlier task if that base is the same, as the patch
    still holds that work. On that same base its state names the patch the last review read, so a
    "thanks" spends no review on it. On another base it names nothing: the same diff on a parent no review saw is another
    patch. Nor does it after a loop that ended with a stable code: that came to no result, so the next stop may try again. The
    scouts do not run here, as they do at a session's first prompt: this may be any prompt at all. A row the ended loop still
    owes is tried first, and if the log keeps it out it stays owed: the new loop's calls reach it by its mark, as they no
    longer reach that loop's folder. Outside a repository nothing moves, and the stop says so. Whether it armed one."""
    session_id, session = event["session_id"], folder(event["session_id"])
    from g6.harness import completion_loop as loop

    if "row_due" in ended:
        loop.settle()
    here = _here(event["cwd"])
    if here is None:
        return False
    repo, base, reviews = str(here[0]), here[1], ended.get("reviews") or []
    same, read_last = (repo, base) == (asked["repo"], asked["base"]), reviews[-1]["patch"] if reviews else ended.get("reviewed")
    fresh = {"repo": repo, "task": _joined(asked['task'], task) if same else task, "base": base,
             "run": asked.get("run", 0) + 1}
    if fresh_task is not None:
        fresh['task'] = fresh_task
    applied = asked.get('joined_sequences', [])
    if applied or joined_sequence is not None:
        fresh['joined_sequences'] = [*applied, *([joined_sequence] if joined_sequence is not None else [])]
    run = current(session_id, fresh)
    run.mkdir(parents=True, exist_ok=True, mode=0o700)
    from g6.harness.completion_defaults import task_source

    record = loop._finish_record(current(session_id, asked)) if loop.records.readable(ended) else None
    undelivered = record is not None and not record['delivered']
    read = {"reviewed": read_last} if (same and read_last and not ended.get("code") and not undelivered
                                      and joined_sequence is None and fresh_task is None) else {}
    refs = cloud.boundary_sources(carried=(*loop.source_refs(ended),
        task_source(repo, asked['task'], 'prior-task', review=True),
        task_source(repo, task, review=True)))
    loop._save(run, read, sources=refs)
    if record is not None:
        # Keep a checked, atomic route back to the old run before task.json
        # moves. Its separate checksum may be interrupted by a crash too.
        previous = {key: asked[key] for key in ('repo', 'task', 'base', 'run', 'joined_sequences') if key in asked}
        handoff = dict(previous=previous, next=fresh, incoming=loop._task_binding(repo, task, base),
                       order_sequence=_hook_sequence(event))
        handoffs = _prompt_handoffs(session)
        # Replaying an interrupted switch must keep the original route/ticket.
        if not handoffs or any(handoffs[-1][key] != handoff[key] for key in ('previous', 'next', 'incoming')):
            handoffs.append(handoff)
        _write_prompt_handoffs(session, handoffs)
    _write_join_task(session, fresh)
    return True


def _prompt_handoffs(session: Path) -> list[dict]:
    """Read the ordered routes, including the former single-route format."""
    path = session / 'prompt_handoff.json'
    if not path.exists():
        return []
    try:
        envelope = _decode_json(path.read_bytes())
        payload = envelope['payload']
        if envelope['sha256'] != cloud.sha256(completion_record.canonical(payload)):
            raise ValueError('prompt handoff checksum mismatch')
        handoffs = [payload] if isinstance(payload, dict) else payload
        if not isinstance(handoffs, list):
            raise ValueError('malformed prompt handoffs')
        for handoff in handoffs:
            previous, fresh = handoff['previous'], handoff['next']
            for asked in (previous, fresh, handoff['incoming']):
                if not isinstance(asked, dict) or any(not isinstance(asked[key], str) for key in ('repo', 'task', 'base')):
                    raise ValueError('malformed prompt handoff binding')
            if fresh.get('run') != previous.get('run', 0) + 1:
                raise ValueError('malformed prompt handoff run')
            if 'produced_for' in handoff and not isinstance(handoff['produced_for'], str):
                raise ValueError('malformed prompt handoff receipt')
            if 'produced_sequence' in handoff and (type(handoff['produced_sequence']) is not int
                                                   or handoff['produced_sequence'] < 1):
                raise ValueError('malformed prompt handoff order')
            if 'order_sequence' in handoff and (type(handoff['order_sequence']) is not int
                                                or handoff['order_sequence'] < 1):
                raise ValueError('malformed prompt handoff ticket')
        # Legacy routes predate ticketed creation; preserve their stored order
        # ahead of newly created routes. Delivery receipts must not reorder them.
        return [one for _, one in sorted(enumerate(handoffs), key=lambda pair: (
            1, pair[1]['order_sequence']) if 'order_sequence' in pair[1] else (0, pair[0]))]
    except (OSError, TypeError, ValueError, KeyError, RecursionError, MemoryError):
        cloud.record_sources((cloud.UNKNOWN,))
        raise ValueError(f'{cloud.REQUIRED}: {cloud.WITHHELD}') from None


def _write_prompt_handoffs(session: Path, handoffs: list[dict]) -> None:
    completion_record.replace_bytes(session / 'prompt_handoff.json', completion_record.canonical(
        dict(payload=handoffs, sha256=cloud.sha256(completion_record.canonical(handoffs)))))


def _hook_sequence(event: dict) -> int:
    """Allocate durable session order first, independently of prompt/step locks.

    Exclusive creation is the allocation: a crash leaves its number reserved.
    Resolve only the counter here, before the handler's folder/task lookups.
    Keep repair 1 tickets; clock-era tickets provide no counter evidence.
    """
    session_id = event.get('session_id')
    if not isinstance(session_id, str) or not session_id:
        return 0
    tickets = state_path('completion_loop', hashlib.sha256(session_id.encode('utf-8')).hexdigest()[:32]) / '.hook_order'
    tickets.mkdir(parents=True, exist_ok=True, mode=0o700)
    sequence = 0
    for ticket in tickets.iterdir():
        name = ticket.name
        if name.isascii() and name.isdecimal() and len(name) <= 13:
            number = int(name)
            if number <= _HOOK_ORDER_LIMIT:
                sequence = max(sequence, number)
    while sequence < _HOOK_ORDER_LIMIT:
        sequence += 1
        try:
            with (tickets / str(sequence)).open('xb') as ticket:
                os.fsync(ticket.fileno())
            return sequence
        except FileExistsError:
            # Another process reserved this number after our snapshot.
            continue
    raise ValueError('session hook order exhausted')


def _retire_prompt_handoffs(event: dict, sequence: int, *, prompt: str | None = None) -> bool:
    """Only a later session event acknowledges a produced reply; prompt retries do not."""
    session_id = event.get('session_id')
    if not isinstance(session_id, str) or not session_id:
        return False
    session = folder(session_id)
    if not (session / 'prompt_handoff.json').exists():
        return False
    from g6.harness import completion_loop as loop
    from g6.workspace._envelope import BUSY as WORKSPACE_BUSY, WorkspaceRefused

    with _one_prompt(session), ExitStack() as held:
        handoffs = _prompt_handoffs(session)
        retained = []
        for one in handoffs:
            if ('produced_sequence' not in one or one['produced_sequence'] > _HOOK_ORDER_LIMIT
                    or one['produced_sequence'] >= sequence
                    or (prompt is not None and one.get('produced_for') == prompt)
                    or not one.get('produced_digest')):
                retained.append(one)
                continue
            previous = one['previous']
            run = current(session_id, previous)
            try:
                held.enter_context(loop._held(run))
            except WorkspaceRefused as exc:
                if exc.code != WORKSPACE_BUSY:
                    raise
                retained.append(one)
                continue
            record = loop._finish_record(run)
            binding = loop._task_binding(previous['repo'], previous['task'], previous['base'])
            if (record is None or record['completion']['binding'] != binding
                    or record['digest'] != one['produced_digest']):
                retained.append(one)
        if retained != handoffs:
            _write_prompt_handoffs(session, retained)
            return True
    return False


def _resume_prompt_handoff(event: dict, session: Path, *, progress: set[str] | None = None) -> tuple[dict, dict] | None:
    """Recover the latest switch without dropping any earlier undelivered route."""
    from g6.harness import completion_loop as loop

    handoffs = _prompt_handoffs(session)
    if not handoffs:
        return None
    handoff = handoffs[-1]
    previous, fresh = handoff['previous'], handoff['next']
    here = _here(event['cwd'])
    if here is None:
        return None
    try:
        asked = _task(session)
    except ValueError:
        asked = None  # Only the checked handoff may recover an interrupted switch.
    if asked is not None and asked not in (previous, fresh):
        return None
    prior_run = current(event['session_id'], previous)
    binding = loop._task_binding(previous['repo'], previous['task'], previous['base'])
    state = loop._load(prior_run, binding=binding)
    record = loop._finish_record(prior_run)
    if state.get('binding_refused') or record is None or record['completion']['binding'] != binding:
        raise ValueError(f'{cloud.REQUIRED}: {cloud.WITHHELD}')
    if asked != fresh:
        _write_join_task(session, fresh)
        if progress is not None:
            progress.add('recovered switch')
    return fresh, previous


def _prompt_finish_attempt(run: Path, asked: dict):
    """Record the attempt before a switch; leave live disclosure to rendering."""
    from g6.harness import completion_loop as loop
    from g6.workspace._envelope import BUSY as WORKSPACE_BUSY, WorkspaceRefused

    binding = loop._task_binding(asked['repo'], asked['task'], asked['base'])
    record = loop._finish_record(run)
    if record is None or record['completion']['binding'] != binding:
        raise ValueError(f'{cloud.REQUIRED}: {cloud.WITHHELD}')
    try:
        with loop._held(run):
            step = loop._attempt_finish(run, loop.Step(loop.STOP, record['completion']['report'],
                record['completion']['code'], ending=record['completion']['ending']), binding,
                expected_digest=record['digest'])
    except WorkspaceRefused as exc:
        if exc.code != WORKSPACE_BUSY:
            raise
        return None  # No reply was produced; the route and its owed row stay put.
    return step


def _prompt_finish_report(run: Path, asked: dict, *, prepared=None, receipt=None) -> str:
    """Render against the live patch, including changes made while switching runs."""
    from g6.harness import completion_loop as loop
    from g6.workspace._envelope import BUSY as WORKSPACE_BUSY, WorkspaceRefused

    step = _prompt_finish_attempt(run, asked) if prepared is None else prepared
    if step is None:
        return ''
    binding = loop._task_binding(asked['repo'], asked['task'], asked['base'])
    latest = loop._finish_record(run)
    if latest is None or latest['completion']['binding'] != binding:
        raise ValueError(f'{cloud.REQUIRED}: {cloud.WITHHELD}')
    try:
        step = loop.delivery_reply(run, binding, step)
    except WorkspaceRefused as exc:
        if exc.code != WORKSPACE_BUSY:
            raise
        return ''  # Contention after attempt preparation still owes delivery.
    if receipt is not None:
        receipt['digest'] = step.completion_digest
    return loop._repeat_report(step.text) if step.note == loop.ALREADY_ENDED else step.text


def _moved(event: dict, asked: dict) -> bool:
    """Whether the repository here is on another commit than ``asked``'s, so a loop that has not started would start from a
    commit nobody is on, and read what others committed since as the agent's patch."""
    here = _here(event["cwd"])
    return here is not None and (str(here[0]), here[1]) != (asked["repo"], asked["base"])


def _lines(transcript: object) -> list[dict]:
    """Each item in the session's transcript, skipping any line it cannot read ([] when the file cannot be read)."""
    if transcript is None or transcript == "":
        return []
    try:
        lines = Path(str(transcript)).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    found: list[dict] = []
    for line in lines:
        try:
            item = _decode_json(line)
        except (ValueError, RecursionError, MemoryError):
            continue
        if isinstance(item, dict):
            found.append(item)
    return found


def _items(transcript: object, kind: str) -> list[list[str]]:
    """The text of each item of ``kind`` in the session's transcript, skipping meta items."""
    found: list[list[str]] = []
    for item in _lines(transcript):
        if item.get("type") != kind or item.get("isMeta"):
            continue
        said = (item.get("message") or {}).get("content")
        found.append([said] if isinstance(said, str) else [part.get("text") or "" for part in said or []
                                                           if isinstance(part, dict) and part.get("type") == "text"])
    return found


def _prompts(transcript: object) -> str:
    """What the person asked, from the session's transcript: for a task no prompt hook saw ("" when it cannot be read)."""
    return "\n\n".join(text.strip() for item in _items(transcript, "user") for text in item if text.strip())


def _said(event: dict) -> str:
    """What the agent said as it stopped: the hook's own field, else the transcript's last text ("" with neither)."""
    said = event.get("last_assistant_message")
    if isinstance(said, str) and said.strip():
        return said
    spoken = ["\n".join(text for text in item if text.strip()) for item in _items(event.get("transcript_path"), "assistant")]
    return next((text for text in reversed(spoken) if text), "")


def _model(event: dict) -> str:
    """The agent's model, for the run's row: the latest the transcript names, as a session may change it ("" with none). A name
    in angle brackets is Claude Code's own, for a message no model wrote."""
    named = ((item.get("message") or {}).get("model") for item in reversed(_lines(event.get("transcript_path")))
             if item.get("type") == "assistant")
    return next((one for one in named if isinstance(one, str) and one and not one.startswith("<")), "")


def _hint(task: str) -> str:
    """At a task's start, which G6 calls may fit it and when to call G6 (``g6.core.selector.hint``: lexical, no model,
    never the prompt's words); "" where the person's key file says ``HINTS_LINE=off``, or if it cannot be made, as a
    hint never holds a prompt (a key file that cannot be read among them: then no hint)."""
    try:
        from g6.core import keys

        if (keys.get(HINTS_LINE) or "").strip().lower() == "off":
            return ""
        from g6.core import selector

        return selector.hint(task)
    except Exception:  # noqa: BLE001 - a hint is a convenience; the prompt goes ahead without it
        return ""


def _session_summary(point: str, delivered: str) -> str:
    """Fixed session text only: no model, artifact read, or change to hook decisions."""
    try:
        from g6.core import keys
        from g6.harness import self_view, session_frame
        from g6.harness.workflow import policy

        if not policy.enabled()[0] or point == "prompt" and (keys.get(HINTS_LINE) or "").strip().lower() == "off":
            return ""
        frame = session_frame.current()
        if frame is None:
            return ""
        from g6.harness import control

        # The session's typed rows, then the predictions a diagnosis recorded in the session's run (W2A-P).
        view = self_view.self_view(control.session_events(frame), clock=time.monotonic)
        if set(self_view.INVENTORIES) <= set(view.not_observed):
            return ""  # Lead ruling L4: nothing observed, nothing to say; no delivery is recorded either.
        said = self_view.summary(view)
        self_view.write(frame.boundary, view, point=point, delivered=delivered, summary=said)
        return said
    except Exception:  # optional context never prevents a prompt or a Stop
        return ""


def _context(found: str, task: str, *, starting=True, asked=None) -> dict:
    """Scouts and the task-start hint, then G6's reading of the task (``precoding.at_prompt``: written to the record
    before this returns), followed by the fixed summary of this session's record."""
    from g6.harness import precoding

    said = "\n\n".join(part for part in (found, _hint(task) if starting else "",
                                          precoding.at_prompt(asked, task, starting=starting),
                                          _session_summary("prompt", "prompt_context")) if part)
    return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": said}} if said else {}


def _frame(event: dict, asked: dict, *, client="claude", phase="repair"):
    """The session's record frame, or None. An operator stop or an unconfirmed process cleanup that ``bind`` lets through
    is raised: the Stop hook ends on it as on its own work's, and the prompt and tool hooks catch it where they start their
    observer (``_hook_entry``, ``_accepted_prompt``), as a prompt's task is written after that."""
    from g6.core import component_process

    try:
        from g6.harness import session_frame as frames
        from g6.harness.workflow import policy

        if not policy.enabled()[0]:
            return None
        here = _here(event["cwd"])
        if here is None or Path(here[0]) != Path(asked["repo"]):
            return None
        return frames.bind(event["session_id"], asked["repo"], asked["task"], asked["base"],
                           client="claude_code" if client == "claude" else client, phase=phase,
                           attachments=frames.INSTALL_ATTACHMENTS)
    except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
        raise
    except Exception:
        return None


def _prompt_frame(frame, asked):
    try:
        from g6.core.ledger import digest
        from g6.harness import completion_loop as loop, session_frame as frames
        from g6.harness.workflow import session_store

        if frame is not None:
            boundary = frame.boundary
            session_store.bind_current_task(boundary.record, frame.session_id, boundary.task)
        frames.observe(frame, "open")
        if frame is not None:
            try:
                checkpoint = loop._patch_now(Path(asked["repo"]), asked["base"])
                if checkpoint:
                    frames.observe(frame, "bind_state", checkpoint, digest(asked["base"]), checkpoint, "new")
                    frames.observe(frame, "turn_open", checkpoint)
            except Exception:
                pass
        frames.observe(frame, "snapshot", "before")
    except Exception:
        pass
    return frame


@contextmanager
def _hook_entry(event, asked, entry, *, client="claude"):
    """Optional hook observation surrounds dispatch without catching its failures."""
    try:
        from g6.core.ledger import digest
        from g6.harness import session_frame as frames
        from g6.harness.workflow import policy

        frame = None
        if policy.enabled()[0]:
            if asked is None and entry in ("prompt", "pre_tool", "post_tool"):
                asked = _task(folder(event["session_id"]))
            frame = _frame(event, asked, client=client, phase="precoding" if entry == "prompt" else "repair")
        args_sha256 = digest([event, asked])
    except Exception:
        yield None
        return
    frames.observe(frame, "hook", {"event": entry})
    with frames.observing_entry(frame, entry, digest(entry), args_sha256), frames.use(frame):
        yield frame


@contextmanager
def _accepted_prompt(event, asked, frame, *, client):
    """Observe the accepted task inside the prompt's already-started entry."""
    if frame is None:
        yield None
        return
    try:
        from g6.harness import session_frame as frames

        if asked is None or frame.repo != Path(asked["repo"]) or frame.task != asked["task"]:
            frame = _frame(event, asked, client=client, phase="precoding")
    except Exception:
        yield None
        return
    with frames.use(frame):
        _prompt_frame(frame, asked)
        yield frame


def _busy_hook(handler):
    """A contended hook lock defers its work without failing the client hook."""
    @wraps(handler)
    def reply(*args, **kwargs):
        from g6.harness import completion_loop as loop
        from g6.workspace._envelope import BUSY as WORKSPACE_BUSY, WorkspaceRefused

        try:
            return handler(*args, **kwargs)
        except WorkspaceRefused as exc:
            if exc.code != WORKSPACE_BUSY:
                raise
            return {'systemMessage': loop.ALREADY_RUNNING}

    return reply


@_busy_hook
def on_prompt(event: dict, *, client: str = "claude") -> dict:
    sequence = _hook_sequence(event)
    session = folder(event["session_id"])
    task, known = str(event.get("prompt") or "").strip(), session / "task.json"
    asked = None
    try:
        if known.exists():
            if not task:
                asked = _task(session)
        else:
            here = _here(event["cwd"])
            if here is not None:
                asked = dict(repo=str(here[0]), task=task, base=here[1])
    except Exception:
        pass
    _retire_prompt_handoffs(event, sequence, prompt=task)
    if not task:
        with _hook_entry(event, asked, "prompt", client=client):
            return {}
    delivered: list[tuple[dict, str]] = []
    with ExitStack() as entry:
        result = _prompt_dispatch(event, session, task, known, asked, entry, delivered, sequence=sequence, client=client)
    # Context construction and every exit handler succeeded. Keep the routes
    # through this return; only a later event may retire the produced reply.
    if delivered:
        from g6.workspace._envelope import BUSY as WORKSPACE_BUSY, WorkspaceRefused

        try:
            with _one_prompt(session):
                handoffs = _prompt_handoffs(session)
                produced_sequence = _hook_sequence(event)
                for handoff in handoffs:
                    for carried, digest in delivered:
                        if handoff == carried:
                            handoff['produced_for'] = task
                            handoff['produced_sequence'] = produced_sequence
                            handoff['produced_digest'] = digest
                _write_prompt_handoffs(session, handoffs)
        except WorkspaceRefused as exc:
            if exc.code != WORKSPACE_BUSY:
                raise
            # Dispatch already prepared context and did durable work. Keep its
            # reply; without a produced receipt the routes remain owed.
    return result


def _prompt_dispatch(event, session, task, known, observed, entry, delivered, *, sequence, client):
    armed = False
    prepared_reports: dict[Path, Any] = {}
    with _one_prompt(session):
        ready = _prepare_joins(event, session)
        resumed = _resume_prompt_handoff(event, session)

        def context(found, *, starting=False, current_report=False):
            reports = []
            handoffs = _prompt_handoffs(session)
            receipts = []
            for handoff in handoffs:
                previous = handoff['previous']
                prior_run = current(event['session_id'], previous)
                receipt = {}
                earlier = _prompt_finish_report(prior_run, previous, prepared=prepared_reports.get(prior_run),
                                               receipt=receipt)
                if not earlier:
                    continue
                reports.append(f"Previous task's report:\nTask: {previous['task']}\n\n{earlier}")
                receipts.append((handoff, receipt['digest']))
            if found:
                reports.append(f"Current task's report:\nTask: {asked['task']}\n\n{found}"
                               if current_report else found)
            result = _context('\n\n'.join(reports), task, starting=starting, asked=asked)
            delivered.extend(receipts)
            return result

        existing = known.exists()
        asked = resumed[0] if resumed is not None else _task(session) if existing else None
        # Read dispatch state first; a separate, optional observer reread cannot consume it.
        frame = entry.enter_context(_hook_entry(event, None if existing else observed, "prompt", client=client))
        if existing:
            from g6.harness import completion_loop as loop
            if not ready:
                _queue_join(session, asked, task, sequence)
                with _accepted_prompt(event, asked, frame, client=client):
                    return context('G6 is still completing this task; your instruction will be included.')
            retry = False
            if resumed is not None:
                here = _here(event['cwd'])
                retry = (here is not None and _prompt_handoffs(session)[-1]['incoming']
                         == loop._task_binding(here[0], task, here[1]))
            run = current(event["session_id"], asked)
            state = loop._load(run, binding=loop._task_binding(asked['repo'], asked['task'], asked['base']))
            if state.get('binding_refused'):
                with _accepted_prompt(event, asked, frame, client=client):
                    return context('')
            idle = "started" not in state and (run / TURN_ENDED).exists() and _moved(event, asked)
            record = loop._finish_record(run) if loop.records.readable(state) else None
            if record is None and not state.get('done') and not idle and not retry:
                from g6.workspace._envelope import BUSY as WORKSPACE_BUSY, WorkspaceRefused

                try:
                    with loop._held(run):
                        # Stop may have finished after the dispatch snapshot.
                        # Never rewrite its binding with an accumulated task.
                        state = loop._load(run, binding=loop._task_binding(asked['repo'], asked['task'], asked['base']))
                        record = loop._finish_record(run)
                        if record is None and not state.get('done') and not state.get('binding_refused'):
                            if not _same_prompt(session, asked, task):
                                asked = {**asked, 'task': _joined(asked['task'], task)}
                                _write_join_task(session, asked, prompt=task)
                except WorkspaceRefused as exc:
                    if exc.code != WORKSPACE_BUSY:
                        raise
                    # Keep the producer binding stable, but retain the accepted
                    # instruction before telling the person it will be included.
                    _queue_join(session, asked, task, sequence)
                    with _accepted_prompt(event, asked, frame, client=client):
                        return context('G6 is still completing this task; your instruction will be included.')
            if record is not None:
                if record['completion']['binding'] != loop._task_binding(asked['repo'], asked['task'], asked['base']):
                    with _accepted_prompt(event, asked, frame, client=client):
                        return context('')
                here = _here(event['cwd'])
                incoming = loop._task_binding(here[0], task, here[1]) if here is not None else None
                handoffs = _prompt_handoffs(session)
                retry = resumed is not None and handoffs and incoming == handoffs[-1]['incoming']
                if incoming is None or incoming == record['completion']['binding'] or retry:
                    # An ACK cannot prove receipt. Same-binding retries retain
                    # the run, even after a crash following the ACK write.
                    with _accepted_prompt(event, asked, frame, client=client):
                        return context(_prompt_finish_report(run, asked), current_report=True)
                # Record this attempt before the switch can be interrupted, but
                # render it only once: its own new marker is not a prior attempt.
                prepared_reports[run] = _prompt_finish_attempt(run, asked)
                if prepared_reports[run] is None:
                    _queue_join(session, asked, task, sequence)
                    with _accepted_prompt(event, asked, frame, client=client):
                        return context('G6 is still completing this task; your instruction will be included.')
            if state.get("done") or record is not None or idle:
                armed = _again(event, asked, state, task)
            if not armed:
                with _accepted_prompt(event, asked, frame, client=client):
                    return context('')
            # Deliver all queued routes while still holding the prompt lock.
            from g6.core import component_process

            try:
                asked = _task(session)
            except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
                raise
            except Exception:
                # This reread binds optional observation, not the checked reports
                # in the handoff routes. Do not reuse the pre-rearm binding.
                asked = None
            with _accepted_prompt(event, asked, frame, client=client):
                return context('', starting=True)
        else:
            asked = _record(session, event["cwd"], task)
    if asked is None:
        return {}
    from g6.harness import completion_loop as loop

    with _accepted_prompt(event, asked, frame, client=client):
        from g6.harness.completion_defaults import prompt_notice

        found = loop.prepare(asked["repo"], task, asked["base"], session)
        notice = prompt_notice(session, asked["repo"], task, client)
        return _context("\n\n".join(part for part in (found, notice) if part), task, asked=asked)


@_busy_hook
def on_stop(event: dict, *, client: str = "claude", provider: str = "anthropic:claude_code") -> dict:
    """Both clients use the same task binding, review and stop rules."""
    sequence = _hook_sequence(event)
    from g6.harness.workflow import adapters

    from g6.harness import completion_loop as loop
    from g6.workspace._envelope import BUSY as WORKSPACE_BUSY, WorkspaceRefused

    progress: set[str] = set()
    if _retire_prompt_handoffs(event, sequence):
        progress.add('acknowledged report')
    with adapters.hook_client(client):
        reported: set[str] = set()
        try:
            result = _on_stop(event, provider=provider, client=client, reported=reported, progress=progress)
        except WorkspaceRefused as exc:
            if exc.code != WORKSPACE_BUSY or not progress:
                raise
            result = {'systemMessage': _STEP_DEFERRED}
        if reported:
            progress.add('delivered report')
        # Draining a busy prompt can switch away from a finished owner here,
        # before any prompt reply has had a chance to carry its report.
        session_id = event.get('session_id')
        if not isinstance(session_id, str) or not session_id:
            return result
        session = folder(session_id)
        receipts = []
        try:
            with _one_prompt(session):
                handoffs = _prompt_handoffs(session)
                if handoffs:
                    reports = []
                    current_report = bool(reported)
                    for handoff in handoffs:
                        previous, receipt = handoff['previous'], {}
                        report = _prompt_finish_report(current(session_id, previous), previous, receipt=receipt)
                        if not report:
                            continue
                        digest = receipt['digest']
                        if digest not in reported:
                            reports.append(f"Previous task's report:\nTask: {previous['task']}\n\n{report}")
                            reported.add(digest)
                        receipts.append((handoff, digest))
                    key = 'reason' if result.get('decision') == 'block' else 'systemMessage'
                    found = result.get(key, '')
                    if reports:
                        progress.add('delivered report')
                    if progress and found == loop.ALREADY_RUNNING:
                        found = _STEP_DEFERRED
                    if reports and current_report and found:
                        found = f"Current task's report:\n\n{found}"
                    result = {**result, key: '\n\n'.join((*reports, *([found] if found else [])))}
        except WorkspaceRefused as exc:
            if exc.code != WORKSPACE_BUSY:
                raise
            # The Stop reply is already prepared. Defer only handoff delivery
            # bookkeeping; its retained routes can be retried on a later call.
        if progress and result == {'systemMessage': loop.ALREADY_RUNNING}:
            result = {'systemMessage': _STEP_DEFERRED}
        # Returning a dictionary is not output delivery. The process writer
        # publishes these receipts only after its stdout write AND flush.
        return _StopReply(result, event, receipts) if receipts else result


def _on_stop(event: dict, *, provider: str, client: str = "claude", reported: set[str] | None = None,
             progress: set[str] | None = None) -> dict:
    session = folder(event["session_id"])
    with _one_prompt(session):
        if not (session / "task.json").is_file() and _record(
                session, event["cwd"], _prompts(event.get("transcript_path"))) is None:
            return {"systemMessage": NO_REPOSITORY}
        if not _prepare_joins(event, session, progress=progress):
            return {"systemMessage": "G6 is still completing this task; queued instructions will be included."}
        asked = _task(session)
    run = current(event["session_id"], asked)
    from g6.core.ledger import digest
    from g6.harness import completion_loop as loop
    try:
        from g6.harness import session_frame as frames
    except Exception:  # an optional observer's import failure must not change the Stop reply
        with loop.task_snapshot(session, asked):
            return _stop_bound(event, asked, run, provider=provider, reported=reported)

    frame = _frame(event, asked, client=client)
    observed = {"event": "stop"}
    if type(event.get("stop_hook_active")) is bool:
        observed["stop_hook_active"] = event["stop_hook_active"]
    hook_observed = frames.observe(frame, "hook", observed)
    try:
        args_sha256 = digest([event["session_id"], asked["repo"], asked["task"], asked["base"]])
    except Exception:
        frame, args_sha256 = None, digest([])
    result = None
    try:
        with frames.observing_entry(frame, "stop", digest("stop"), args_sha256), frames.use(frame), \
                loop.task_snapshot(session, asked):
            result = _stop_bound(event, asked, run, provider=provider, reported=reported)
            return result
    finally:
        frames.observe(frame, "snapshot", "after")
        if frame is not None:
            try:
                from g6.harness import completion_loop as loop

                checkpoint = loop._patch_now(Path(asked["repo"]), asked["base"])
                if checkpoint:
                    if result and result.get("decision") == "block":
                        frames.observe(frame, "bind_state", checkpoint, digest(asked["base"]), checkpoint, "resumed")
                    from g6.workforce import repo_tests

                    tool_event = (hook_observed.event_id if hook_observed is not None
                                  and hook_observed.status in ("written", "duplicate") else None)
                    frames.observe(frame, "turn_close", checkpoint, tool_event=tool_event,
                        changed_files=lambda: len(repo_tests.change(Path(asked["repo"]), asked["base"]).files),
                        finish=not (result and result.get("decision") == "block"))
            except Exception:
                pass


def _stop_bound(event: dict, asked: dict, run: Path, *, provider: str, reported: set[str] | None = None) -> dict:
    from g6.harness import completion_loop as loop
    from g6.harness.completion_defaults import client_scope, consent_notice
    from g6.harness.workflow import adapters
    from g6.workspace._envelope import BUSY as WORKSPACE_BUSY, WorkspaceRefused

    with adapters.hook_observation(), client_scope(provider, asked["repo"], asked["task"], _said(event)):
        step = loop.advance(asked["repo"], asked["task"], asked["base"], run, said=_said(event), agent=_model(event))
        if step.action == loop.STOP:
            try:
                step = loop.delivery_reply(run, loop._task_binding(asked['repo'], asked['task'], asked['base']), step)
            except WorkspaceRefused as exc:
                if exc.code != WORKSPACE_BUSY:
                    raise
                # advance already completed its step; only live delivery is
                # deferred by this later lock, so this call did not do nothing.
                return {'systemMessage': _STEP_DEFERRED}
        notice = consent_notice() if step.action == loop.STOP and (run / "state.json").is_file() else ""
        # A turn where no loop ran keeps its one line; only news that review is now off (a "no", a suspension, an
        # override) is still told there. The standing invitation belongs with a review's report.
        if step.note in (loop.NOTHING_CHANGED, loop.ALREADY_READ, loop.ALREADY_ENDED) and not notice.startswith(
                "Independent review is off"):
            notice = ""
    from g6.harness.workflow import policy as workflow_policy

    unchecked = step.action == loop.STOP and (not step.text or step.note == loop.CHANGED)
    if workflow_policy.enabled()[0]:    # the workflow record of this step, only while the record is on
        if unchecked:
            from g6.harness.workflow.record import now

            adapters.observe_unchecked(asked["repo"], asked["task"], run, step, at=now(), base=asked["base"])
        else:
            adapters.observe_step(asked["repo"], asked["task"], run, step, base=asked["base"])    # never fails the hook
    if step.action == loop.CONTINUE:
        learning_text = ""
        try:
            from g6.harness import patch_report

            learning = (loop._load(run).get("final_assessment", {}).get("completion") or {}).get("learning")
            if learning:
                learning_text = "\n".join(patch_report._review_context({"completion": {"learning": learning}}))
        except Exception:  # the report remains in the review record if this optional disclosure cannot be read
            pass
        said = "\n\n".join(part for part in (step.text, learning_text, _session_summary("stop", "stop_reason")) if part)
        return {"decision": "block", "reason": said}
    if step.note:      # no loop ran, so nothing but this tells the next prompt that a turn ended
        completion_record.replace_bytes(run / TURN_ENDED, b"")
    said = step.text or step.note
    if step.text and step.note == loop.ALREADY_ENDED:
        said = loop._repeat_report(step.text)
    if step.gate:
        said = said + "\n\n" + step.gate if said else step.gate
    if said and notice:
        said += "\n\n" + notice
    if step.text and not unchecked and workflow_policy.enabled()[0]:    # the optional view of the reviewed task
        from g6.harness.workflow import view

        said = view.appended(asked["repo"], asked["task"], said, provider=provider, loop={
            "ending": step.ending, "error": f"[{step.code}]" if step.code else "", "run_id": run.name, "report": step.text})
    if said and step.action == loop.STOP and step.completion_digest and reported is not None:
        reported.add(step.completion_digest)
    return {"systemMessage": said} if said else {}


#: Set to ``off`` where Claude Code runs to keep G6's repair line out of the agent's context.
HINTS = "G6_HINTS"
_REPAIR_CODE = re.compile(r"G6_E_[A-Z0-9_]+")
#: Exact MCP identities; hooks.json is checked against tool_matcher().
G6_SERVER_PREFIXES = ("mcp__g6__", "mcp__plugin_g6_g6__")


def tool_matcher() -> str:
    """Only the two G6 servers and the tool names in G6's shipped corpus."""
    from g6.skills import corpus

    tools = sorted(e["call"]["tool"] for e in corpus.load()["entries"] if e["kind"] == "tool")
    # Unlike $, this end assertion cannot match before a trailing newline (Python and JavaScript regexes).
    return "^(?:" + "|".join(map(re.escape, G6_SERVER_PREFIXES)) + ")(?:" + "|".join(tools) + r")(?![\s\S])"


def repair_line(name: str, repair: dict) -> str:
    """Guidance from G6's declaration and corpus only; no reply words are repeated."""
    from g6.core import refusals
    from g6.skills import corpus

    if not re.fullmatch(tool_matcher(), name) or repair.get("by") != "agent":
        return ""
    code = repair.get("code")
    if not isinstance(code, str) or not _REPAIR_CODE.fullmatch(code):
        return ""
    data = corpus.load()
    row = refusals.resolve(code, declared=data["refusals"])
    if not row.declared or row.kind in ("person", "none"):
        return ""
    tool = next(name[len(prefix):] for prefix in G6_SERVER_PREFIXES if name.startswith(prefix))
    if tool == "g6_cloud_grant":
        return ""
    template = row.fix_by[5:] if row.kind == "tool" else tool
    key = ("op:" if "." in template else "tool:") + template
    if not any(e["id"] == key for e in data["entries"]):
        return ""
    return f"G6 refused ({code}; {row.fix_by}); template {template}: {row.words}"[:300]


def _repair(response: object) -> dict | None:
    """The ``repair`` block of a G6 reply as the hook's ``tool_response`` holds it: the reply itself, its
    ``structuredContent``, or a text item that is the reply's JSON."""
    found: list[object] = [response]
    if isinstance(response, dict):
        found += [response.get("structuredContent"), response.get("structured_content")]
        content = response.get("content")
    else:
        content = response
    for item in content if isinstance(content, list) else ():
        text = item.get("text") if isinstance(item, dict) else None
        if isinstance(text, str) and text.lstrip().startswith("{"):
            try:
                found.append(_decode_json(text))
            except ValueError:
                pass
    if isinstance(response, str) and response.lstrip().startswith("{"):
        try:
            found.append(_decode_json(response))
        except ValueError:
            pass
    return next((one["repair"] for one in found if isinstance(one, dict) and isinstance(one.get("repair"), dict)),
                None)


def on_tool(event: dict) -> dict:
    """``PostToolUse``: when a G6 reply carries a repair the agent makes itself (``repair.by`` is ``agent``), one short
    line of ``additionalContext`` with its code and step, once per code in a session; nothing for any other reply,
    another server's tool, or with ``G6_HINTS=off``."""
    sequence = _hook_sequence(event)
    _retire_prompt_handoffs(event, sequence)
    with _hook_entry(event, None, "post_tool") as frame:
        _observe_tool(event, stage="post", frame=frame)
        return _tool_bound(event)


def _tool_bound(event: dict) -> dict:
    try:
        name = str(event.get("tool_name") or "")
        session = event.get("session_id")
        if name in {prefix + tool for prefix in G6_SERVER_PREFIXES for tool in ("g6_review_patch", "g6_library")}:
            from g6.distill.surface import record_reproduction
            record_reproduction(event)
        if os.environ.get(HINTS, "").strip().lower() == "off" or not isinstance(session, str) or not session \
                or not re.fullmatch(tool_matcher(), name):
            return {}
        repair = _repair(event.get("tool_response"))
        line = repair_line(name, repair) if repair else ""
        if not line:
            return {}
        code = repair["code"]
        seen = folder(session) / "repair_hints.json"
        try:
            codes = set(_decode_json(seen.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            codes = set()
        if code in codes:
            return {}
        seen.parent.mkdir(parents=True, exist_ok=True)
        completion_record.replace_bytes(seen, json.dumps(sorted(codes | {code})).encode("utf-8"))
        return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": line}}
    except Exception:  # noqa: BLE001 - optional context must never fail a tool hook, including recursion errors
        return {}


def _typed_tool(event: dict) -> tuple[str, tuple[str, ...]]:
    """Claude Code Write(file_path, content), Edit(file_path, old_string, new_string).

    Documented payloads: https://code.claude.com/docs/en/hooks#pretooluse-input
    and #posttooluse-input. Protocol remains unverified (Q14); no move/delete,
    notebook, shell parsing, or Codex tool schema is inferred from a name.
    """
    name, given = event.get("tool_name"), event.get("tool_input")
    if name in ("Bash", "bash", "shell", "shell_command", "exec_command"):
        return "shell", ()
    if not isinstance(given, dict) or str(event.get("session_id", "")).startswith("codex:"):
        return "other", ()
    required = {"Write": ("file_path", "content"), "Edit": ("file_path", "old_string", "new_string")}.get(name)
    optional = {"replace_all"} if name == "Edit" else set()
    if (required and not set(given) - set(required) - optional
            and all(type(given.get(key)) is str for key in required) and given["file_path"]
            and ("replace_all" not in given or type(given["replace_all"]) is bool)):
        return ("write" if name == "Write" else "edit"), (given["file_path"],)
    return "other", ()


def _observe_tool(event: dict, *, stage: str, frame) -> dict:
    try:
        from g6.core.ledger import digest
        from g6.harness import protected_inventory as protection
        from g6.harness.protected_observation import classify_tool, record_tool
        from g6.harness.workflow import policy

        if not policy.enabled()[0] or os.environ.get("G6_PROTECTED_MONITOR", "").strip().lower() == "off":
            return {}
        if frame is None:
            return {}
        operation, paths = _typed_tool(event)
        # Relative native paths use the host's cwd, never a tool-supplied root.
        destinations = []
        for path in paths:
            target = Path(event["cwd"]) / path
            root = frame.protection_root if target.is_relative_to(frame.protection_root) else frame.repo
            destinations.append(protection.resolve_destination(root, target))
        # No destination can be proved for shell/general tools; classify without discovery.
        inventory = (frame.tool_inventory() if destinations else protection.ProtectedInventory(
            frame.protection_root, None, (), None, (), "incomplete"))
        tool_id = event.get("tool_use_id")
        # Without a host tool id each observation is distinct; no input prose is stored.
        if type(tool_id) is not str or not tool_id:
            import uuid
            tool_id = uuid.uuid4().hex
        classification = classify_tool(inventory, operation, tuple(destinations),
            tool_event_id=digest([frame.session_id, tool_id]), stage=stage)
        record_tool(frame.boundary, classification)
    except Exception:
        pass
    return {}


def on_pretool(event: dict) -> dict:
    sequence = _hook_sequence(event)
    _retire_prompt_handoffs(event, sequence)
    with _hook_entry(event, None, "pre_tool") as frame:
        return _observe_tool(event, stage="pre", frame=frame)


HOOKS = {"prompt": on_prompt, "stop": on_stop, "tool": on_tool, "pretool": on_pretool}


class _StopReply(dict):
    """Wire-compatible reply with receipts awaiting full OS delivery and flush."""

    def __init__(self, result: dict, event: dict, receipts: list[tuple[dict, str]]):
        super().__init__(result)
        self.event = event
        self.receipts = receipts

    def publish(self) -> None:
        from g6.workspace._envelope import BUSY as WORKSPACE_BUSY, WorkspaceRefused

        session = folder(self.event['session_id'])
        try:
            with _one_prompt(session):
                handoffs = _prompt_handoffs(session)
                # Another hook can change or acknowledge a route while stdout
                # is being written. Never overwrite its newer receipt.
                matched = [(one, digest) for one in handoffs for carried, digest in self.receipts if one == carried]
                if not matched:
                    return
                sequence = _hook_sequence(self.event)
                for handoff, digest in matched:
                    handoff.pop('produced_for', None)
                    handoff.update(produced_sequence=sequence, produced_digest=digest)
                _write_prompt_handoffs(session, handoffs)
        except WorkspaceRefused as exc:
            if exc.code != WORKSPACE_BUSY:
                raise
            # The report is already flushed; leave its route live for a repeat.


def _write_reply(said: dict) -> None:
    """Shared process writer: only counted OS writes can acknowledge a Stop."""
    output = getattr(sys, 'stdout', None)
    if output is None:
        return
    if not isinstance(said, _StopReply):
        # Ordinary replies keep the text-stream contract, including exceptions.
        print(json.dumps(said, ensure_ascii=True), file=output, flush=True)
        return
    try:
        wire = memoryview((json.dumps(said, ensure_ascii=True) + '\n').encode('utf-8'))
        try:
            descriptor = output.fileno()
        except Exception:  # noqa: BLE001 - a text sink cannot prove OS delivery
            print(json.dumps(said, ensure_ascii=True), file=output, flush=True)
            return
        # Synchronize pending text and buffered file positions before bypassing
        # the stream. A failure here must leave the reply entirely unwritten.
        output.flush()
        sent = 0
        while sent < len(wire):
            accepted = os.write(descriptor, wire[sent:])
            if type(accepted) is not int or not 0 < accepted <= len(wire) - sent:
                return
            sent += accepted
        output.flush()
    except Exception:  # noqa: BLE001 - any uncertainty leaves the report live for the next Stop
        # Includes EAGAIN: there is no autonomous delivery retry or unbounded wait.
        # Text-only streams cannot establish that reply bytes reached the OS.
        return
    said.publish()


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if os.environ.get(CHILD) or not args or args[0] not in HOOKS:
        return 0
    try:
        said = HOOKS[args[0]](_decode_json(sys.stdin.buffer.read().decode("utf-8")))
    except Exception as exc:  # noqa: BLE001 - whatever went wrong, the person's turn ends
        if args[0] in ("tool", "pretool"):
            return 0                 # this optional hint has no completion-loop verdict
        why = " ".join(f"{type(exc).__name__}: {exc}".split())
        print(f"G6's completion loop stopped, so this work is not tested: {why}"[:300], file=sys.stderr)
        return 1
    if said:
        _write_reply(said)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
