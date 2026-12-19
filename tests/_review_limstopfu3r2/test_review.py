"""Offline adversarial review 2; production imports must come from git archive."""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("REVIEW_REVISION"):
    _review_pytest.skip("review-time test: needs REVIEW_REVISION", allow_module_level=True)

from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

import pytest

from support import Delivery, hook, loop

HERE = Path(__file__).resolve().parent


@pytest.fixture
def delivery(monkeypatch):
    root = HERE / 'cases' / (os.environ['REVIEW_REVISION'][:8] + '-' + uuid.uuid4().hex)
    root.mkdir(parents=True)
    return Delivery(root, monkeypatch)


def child_setup(h):
    return f'''
from pathlib import Path
import json
import os
import pytest
from support import Delivery, hook, loop
p = pytest.MonkeyPatch()
h = Delivery(Path({str(h.root)!r}), p, initialize=False)
'''


def child(code):
    return subprocess.run([sys.executable, '-B', '-c', code], capture_output=True,
                          text=True, timeout=30)


def abandon_prompt(h, monkeypatch, task='durable instruction'):
    def lost(*a, **k):
        raise RuntimeError('reply not returned')
    with monkeypatch.context() as p:
        p.setattr(hook, '_context', lost)
        with pytest.raises(RuntimeError, match='reply not returned'):
            h.prompt(task)


def test_snapshot_is_named_revision():
    assert str(HERE / 'snapshots' / os.environ['REVIEW_REVISION']) in hook.__file__


def test_D_crash_after_stop_receipt_does_not_lose_undelivered_previous_report(delivery, monkeypatch):
    """Stop dies after its receipt publication, before any response can leave."""
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    killed = child(child_setup(h) + '''
real = os.replace
def die(source, target):
    real(source, target)
    if Path(target) == h.run / 'prompt_handoff.json':
        routes = hook._prompt_handoffs(h.run)
        if routes and 'produced_sequence' in routes[0]:
            os._exit(73)
p.setattr(os, 'replace', die)
# LEAD NOTE 2026-12-08 (lim-stop fu3 repair 2, ruling 1): a direct on_stop()
# publishes no receipt, so the Stop runs through the process entry whose writer
# publishes the receipt only after its stdout write and flush.
import io
import sys
p.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(h.event).encode())))
reply = hook.main(['stop'])
raise AssertionError('Stop receipt boundary not reached: ' + str(reply))
''')
    assert killed.returncode == 73, killed.stderr
    # LEAD NOTE 2026-12-08 (lim-stop fu3 repair 2, ruling 1): the crash boundary
    # is now the real writer boundary. A death after receipt publication must
    # already have flushed OLD REPORT (was: no response may have left), and the
    # report is never lost across the crashed and the recovering Stop.
    assert 'OLD REPORT' in killed.stdout, 'Stop receipt published before its response was flushed'
    recovered = child(child_setup(h) + '''
assert 'produced_sequence' in hook._prompt_handoffs(h.run)[0]
print(json.dumps(hook.on_stop(h.event)))
''')
    assert recovered.returncode == 0, recovered.stderr
    assert 'OLD REPORT' in killed.stdout + recovered.stdout, 'Stop receipt retired a report whose response died before return: ' + recovered.stdout


@pytest.mark.parametrize('surface,boundary', [('stop', 'before'), ('prompt', 'before'), ('prompt', 'after')])
def test_D_receipt_crash_controls(delivery, monkeypatch, surface, boundary):
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    # LEAD NOTE 2026-12-08 (lim-stop fu3 repair 2, ruling 1): a direct on_stop()
    # writes no Stop receipt, so the Stop crash boundary moves to the process
    # writer: the Stop runs through hook.main(['stop']), whose receipt write comes
    # after its stdout write and flush. Prompt receipt semantics are unchanged.
    stop = ("import io\nimport sys\n"
            "p.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(h.event).encode())))\n"
            "hook.main(['stop'])")
    killed = child(child_setup(h) + f'''
real = os.replace
def die(source, target):
    matched = Path(target) == h.run / 'prompt_handoff.json'
    if matched and {boundary!r} == 'before':
        os._exit(73)
    real(source, target)
    if matched:
        os._exit(73)
p.setattr(os, 'replace', die)
{stop if surface == 'stop' else "h.prompt('durable instruction')"}
raise AssertionError('receipt boundary not reached')
''')
    assert killed.returncode == 73, killed.stderr
    if surface == 'stop':
        # LEAD NOTE 2026-12-08 (lim-stop fu3 repair 2, ruling 1): at the writer
        # boundary the report is already flushed; the unpublished receipt leaves
        # the route live, so the recovering Stop below repeats it (no loss).
        assert 'OLD REPORT' in killed.stdout
    recovered = child(child_setup(h) + f'''
print(json.dumps({'hook.on_stop(h.event)' if surface == 'stop' else "h.prompt('durable instruction')"}))
''')
    assert recovered.returncode == 0, recovered.stderr
    assert 'OLD REPORT' in recovered.stdout


@pytest.mark.parametrize('target', ['prompt_join_task.json', 'task.json', 'task.sha256', 'journal_unlink'])
@pytest.mark.parametrize('surface', ['stop', 'prompt'])
def test_C_recovery_can_crash_at_each_projection_boundary(delivery, target, surface):
    h = delivery
    h.finish()
    killed = child(child_setup(h) + '''
real = os.replace
def die(source, target):
    real(source, target)
    if Path(target) == h.run / 'prompt_handoff.json':
        os._exit(73)
p.setattr(os, 'replace', die)
h.prompt('durable instruction')
''')
    assert killed.returncode == 73, killed.stderr
    interrupted = child(child_setup(h) + f'''
real = os.replace
def die(source, path):
    real(source, path)
    if Path(path) == h.run / {target!r}:
        os._exit(74)
p.setattr(os, 'replace', die)
if {target!r} == 'journal_unlink':
    real_unlink = Path.unlink
    def die_unlink(path, *a, **k):
        real_unlink(path, *a, **k)
        if path == h.run / 'prompt_join_task.json':
            os._exit(74)
    p.setattr(Path, 'unlink', die_unlink)
{'hook.on_stop(h.event)' if surface == 'stop' else "h.prompt('different instruction')"}
raise AssertionError('recovery write boundary not reached')
''')
    assert interrupted.returncode == 74, interrupted.stderr
    recovered = child(child_setup(h) + '''
hook.on_stop(h.event)
assert hook._task(h.run)['task'] == 'task\\n\\ndurable instruction', hook._task(h.run)
assert hook._task(h.run)['run'] == 1
hook.on_stop(h.event)
assert hook._task(h.run)['run'] == 1
''')
    assert recovered.returncode == 0, recovered.stderr


@pytest.mark.parametrize('kind', ['later_task', 'older_run', 'wrong_prior_completion'])
def test_C_stale_handoff_cannot_replace_valid_current_binding(delivery, monkeypatch, kind):
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    routes = hook._prompt_handoffs(h.run)
    assert routes
    fresh = hook._task(h.run)
    if kind == 'later_task':
        asked = {**fresh, 'task': 'unrelated active task'}
    elif kind == 'older_run':
        asked = {**fresh, 'run': fresh['run'] + 1}
    else:
        asked = fresh
        loop._finish(h.run, {'task_binding': {**h.binding, 'task': 'foreign task'}},
                     'FOREIGN REPORT', patch='patch', ending='clean')
    loop.completion_record.write_retained(h.run / 'task.json', json.dumps(asked).encode())
    reply = {}
    try:
        reply = hook.on_stop(h.event)
    except ValueError:
        pass
    assert hook._task(h.run) == asked
    assert 'FOREIGN REPORT' not in str(reply), 'a mismatched prior completion must never be rendered'


def test_C_recovered_switch_is_idempotent_after_fresh_task_completed(delivery, monkeypatch):
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    fresh = hook._task(h.run)
    h.finish('FRESH REPORT', asked=fresh)
    for _ in range(3):
        hook.on_stop(h.event)
        assert hook._task(h.run) == fresh
    assert not h.tasks, 'recovering an already completed target must not review again'


def test_D_prompt_retry_then_stop_preserves_surface_receipts(delivery):
    h = delivery
    h.finish()
    first = h.prompt('durable instruction')
    fresh = hook._task(h.run)
    second = h.prompt('durable instruction')
    assert 'OLD REPORT' in str(first) and 'OLD REPORT' in str(second)
    assert hook._task(h.run) == fresh
    routes = hook._prompt_handoffs(h.run)
    assert routes and routes[0]['produced_for'] == 'durable instruction'
    hook.on_stop(h.event)
    assert not hook._prompt_handoffs(h.run)


def test_A_recovery_switch_then_step_contention_does_not_claim_no_work(delivery):
    """A Stop that durably recovers a switch must not say it did nothing."""
    h = delivery
    h.finish()
    killed = child(child_setup(h) + '''
real = os.replace
def die(source, target):
    real(source, target)
    if Path(target) == h.run / 'prompt_handoff.json':
        os._exit(73)
p.setattr(os, 'replace', die)
h.prompt('durable instruction')
''')
    assert killed.returncode == 73, killed.stderr
    assert hook._task(h.run) == h.binding
    fresh = hook._prompt_handoffs(h.run)[-1]['next']
    with loop._held(hook.current('s', fresh)):
        reply = hook.on_stop(h.event)
    assert 'OLD REPORT' in str(reply), 'previous report is available despite current run contention'
    assert loop.ALREADY_RUNNING not in str(reply), 'Stop returned did-nothing after delivering a report and recovering a task switch: ' + str(reply)


def test_C_independent_sessions_do_not_share_routes(delivery, monkeypatch):
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    other_event = {**h.event, 'session_id': 'independent-session'}
    other_run = hook.folder(other_event['session_id'])
    other_run.mkdir(parents=True)
    # Match support.Delivery's ACL-neutral fixture setup: mode=0700 creation
    # inside production is unreadable under this Windows sandbox.
    (other_run / '.hook_order').mkdir()
    loop.completion_record.write_retained(other_run / 'task.json', json.dumps(h.binding).encode())
    reply = hook.on_stop(other_event)
    assert hook._task(other_run) == h.binding
    assert 'durable instruction' not in str(reply)
    assert not hook._prompt_handoffs(other_run)


def test_C_two_stops_recover_one_switch(delivery):
    h = delivery
    h.finish()
    killed = child(child_setup(h) + '''
real = os.replace
def die(source, target):
    real(source, target)
    if Path(target) == h.run / 'prompt_handoff.json':
        os._exit(73)
p.setattr(os, 'replace', die)
h.prompt('durable instruction')
''')
    assert killed.returncode == 73, killed.stderr
    recovered = child(child_setup(h) + '''
from concurrent.futures import ThreadPoolExecutor
import threading
barrier = threading.Barrier(2)
def stop():
    barrier.wait(timeout=10)
    return hook.on_stop(h.event)
with ThreadPoolExecutor(max_workers=2) as pool:
    results = [pool.submit(stop) for _ in range(2)]
    replies = [future.result(timeout=20) for future in results]
hook.on_stop(h.event)
asked = hook._task(h.run)
assert asked['task'] == 'task\\n\\ndurable instruction', asked
assert asked['run'] == 1, asked
assert len(h.tasks) == 1, h.tasks
''')
    assert recovered.returncode == 0, recovered.stderr


def test_A_deferred_prompt_receipt_survives_multiple_later_tasks(delivery, monkeypatch):
    h = delivery
    h.finish()
    held = []

    @contextmanager
    def contend_receipt(*a, **k):
        yield None
        lock = hook._one_prompt(h.run)
        lock.__enter__()
        held.append(lock)

    with monkeypatch.context() as p:
        p.setattr(hook, '_hook_entry', contend_receipt)
        try:
            first = h.prompt('durable instruction')
        finally:
            for lock in held:
                lock.__exit__(None, None, None)
    assert 'OLD REPORT' in str(first)
    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
    h.finish('MIDDLE REPORT', asked=hook._task(h.run))
    for _ in range(2):
        reply = h.prompt('different instruction')
        assert str(reply).count('OLD REPORT') == str(reply).count('MIDDLE REPORT') == 1
        asked = hook._task(h.run)
        assert asked['task'] == 'task\n\ndurable instruction\n\ndifferent instruction'
        assert asked['run'] == 2
    assert all('produced_sequence' in route for route in hook._prompt_handoffs(h.run))
    stopped = hook.on_stop(h.event)
    assert 'OLD REPORT' not in str(stopped) and 'MIDDLE REPORT' not in str(stopped)
    assert not hook._prompt_handoffs(h.run)

