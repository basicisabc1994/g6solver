# REVIEW-LOCAL timing restatement: defer old output-dependent checks to flush 2.
"""Review 4: real retained state, named production snapshots, no provider calls."""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("REVIEW_REVISION"):
    _review_pytest.skip("review-time test: needs REVIEW_REVISION", allow_module_level=True)

from concurrent.futures import ThreadPoolExecutor
import errno
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading

import pytest

from support import Delivery, hook, loop

HERE = Path(__file__).resolve().parent


def abandon_prompt(h, monkeypatch):
    def lost(*args, **kwargs):
        raise RuntimeError('undelivered prompt')
    with monkeypatch.context() as patches:
        patches.setattr(hook, '_context', lost)
        with pytest.raises(RuntimeError, match='undelivered prompt'):
            h.prompt('durable instruction')
    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]


@pytest.fixture(params=['claude', 'codex'])
def delivery(tmp_path, monkeypatch, request):
    surface = request.param
    h = Delivery(tmp_path, monkeypatch, session_id='codex:s' if surface == 'codex' else 's')
    h.finish()
    abandon_prompt(h, monkeypatch)
    return h, surface


def event_for(h):
    return {**h.event, 'session_id': 's', 'hook_event_name': 'Stop', 'stop_hook_active': False,
            'last_assistant_message': 'Done.'}


def run_stop(delivery, monkeypatch, output):
    h, surface = delivery
    from g6.harness import codex_hooks
    monkeypatch.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(event_for(h)).encode())))
    monkeypatch.setattr(sys, 'stdout', output)
    return (hook if surface == 'claude' else codex_hooks).main(['stop'])


class DescriptorOutput:
    def __init__(self, fd):
        self.fd = fd

    def fileno(self):
        return self.fd

    def write(self, text):
        return os.write(self.fd, text.encode('utf-8'))

    def flush(self):
        pass


def assert_live(h):
    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0], 'undelivered reply acknowledged'
    assert 'OLD REPORT' in str(hook.on_stop(h.event)), 'next Stop lost the report'


def assert_delivered(h):
    assert 'produced_sequence' in hook._prompt_handoffs(h.run)[0], 'complete delivery was not acknowledged'
    assert 'OLD REPORT' not in str(hook.on_stop(h.event))
    assert not hook._prompt_handoffs(h.run)


def test_snapshot_is_named_revision():
    assert str(HERE / 'snapshots' / os.environ['REVIEW_REVISION']) in hook.__file__


@pytest.mark.parametrize('failure', ['negative', 'overcount', 'float', 'bool', 'str', 'zero', 'none',
                                   'EINTR', 'EAGAIN', 'broken', 'flush', 'closed_fd'])
def test_uncertain_descriptor_delivery_never_publishes(delivery, monkeypatch, failure):
    h, _ = delivery
    wire = h.root / 'wire'
    real_write = os.write
    with wire.open('w+b') as raw:
        fd = raw.fileno()
        calls = 0

        def writer(descriptor, data):
            nonlocal calls
            if descriptor != fd:
                return real_write(descriptor, data)
            calls += 1
            if calls == 1:
                return real_write(fd, data[:7])
            if failure == 'EINTR':
                raise InterruptedError(errno.EINTR, 'injected interrupt')
            if failure == 'EAGAIN':
                raise BlockingIOError(errno.EAGAIN, 'injected backpressure')
            if failure == 'broken':
                raise BrokenPipeError('injected broken pipe')
            if failure in ('flush', 'closed_fd'):
                return real_write(descriptor, data)
            return {'negative': -1, 'overcount': len(data) + 1, 'float': 1.5, 'bool': True,
                    'str': '1', 'zero': 0, 'none': None}[failure]

        class Output(DescriptorOutput):
            def flush(self):
                self.review_flushes = getattr(self, "review_flushes", 0) + 1
                if self.review_flushes == 1:
                    return  # new synchronization flush; old checks belong after writes
                if failure == 'flush':
                    raise OSError('injected flush failure after all bytes accepted')

        output = Output(fd)
        if failure == 'closed_fd':
            # An OS-closed descriptor with a still callable fileno, without risking fd reuse.
            output.fd = os.dup(fd)
            os.close(output.fd)
        with monkeypatch.context() as patches:
            patches.setattr(os, 'write', writer)
            assert run_stop(delivery, patches, output) == 0
    assert_live(h)
    if failure == 'flush':
        assert 'OLD REPORT' in json.loads(wire.read_bytes())['systemMessage']


@pytest.mark.parametrize('chunk_size', [1, 7, 100000])
def test_descriptor_counts_complete_reply_and_flush_before_receipt(delivery, monkeypatch, chunk_size):
    h, _ = delivery
    wire = h.root / 'wire'
    real_write = os.write
    flushed = []
    with wire.open('w+b') as raw:
        fd = raw.fileno()

        def writer(descriptor, data):
            return real_write(descriptor, data[:chunk_size] if descriptor == fd else data)

        class Output(DescriptorOutput):
            def flush(self):
                self.review_flushes = getattr(self, "review_flushes", 0) + 1
                if self.review_flushes == 1:
                    return  # new synchronization flush; old checks belong after writes
                flushed.append(True)
                assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
                assert 'OLD REPORT' in json.loads(wire.read_bytes())['systemMessage']

        with monkeypatch.context() as patches:
            patches.setattr(os, 'write', writer)
            assert run_stop(delivery, patches, Output(fd)) == 0
    assert flushed == [True]
    assert_delivered(h)


@pytest.mark.parametrize('mode', ['pipe', 'unbuffered_pipe', 'file'])
def test_real_subprocess_stdio_delivers_and_next_stop_retires(delivery, mode):
    """Real process stdout and stdin; real Codex normalize/translate; only reviews are synthetic."""
    h, surface = delivery
    script = f'''
import io, json, sys
from pathlib import Path
import pytest
from support import Delivery, hook
from g6.harness import codex_hooks
p = pytest.MonkeyPatch()
h = Delivery(Path({str(h.root)!r}), p, initialize=False, session_id={h.event['session_id']!r})
status = (hook if {surface!r} == 'claude' else codex_hooks).main(['stop'])
Path({str(h.root / 'child-state.json')!r}).write_text(json.dumps(dict(status=status, routes=hook._prompt_handoffs(h.run))))
'''
    command = [sys.executable, '-B'] + (['-u'] if mode == 'unbuffered_pipe' else []) + ['-c', script]
    kwargs = dict(input=json.dumps(event_for(h)).encode(), stderr=subprocess.PIPE, timeout=30)
    if mode == 'file':
        with (h.root / 'stdout.bin').open('wb') as raw:
            child = subprocess.run(command, stdout=raw, **kwargs)
        wire = (h.root / 'stdout.bin').read_bytes()
    else:
        child = subprocess.run(command, stdout=subprocess.PIPE, **kwargs)
        wire = child.stdout
    assert child.returncode == 0, child.stderr.decode(errors='replace')
    assert child.stderr == b''
    assert 'OLD REPORT' in json.loads(wire)['systemMessage'], wire
    assert json.loads((h.root / 'child-state.json').read_text())['status'] == 0
    assert_delivered(h)


def test_two_stops_paused_at_flush_do_not_resurrect_retired_handoff(tmp_path, monkeypatch):
    h = Delivery(tmp_path, monkeypatch)
    h.finish()
    abandon_prompt(h, monkeypatch)
    ready, release = threading.Event(), threading.Event()
    local = threading.local()
    flushed = []

    class Router:
        def fileno(self):
            return local.raw.fileno()

        def write(self, text):
            return local.raw.write(text.encode())

        def flush(self):
            local.review_flushes = getattr(local, "review_flushes", 0) + 1
            if local.review_flushes == 1:
                local.raw.flush()
                return
            if getattr(local, 'pause', False):
                ready.set()
                assert release.wait(15), 'second Stop did not finish'
            local.raw.flush()
            flushed.append(local.raw.name)

    def first(raw):
        local.raw, local.pause = raw, True
        hook._write_reply(hook.on_stop(h.event))

    with (h.root / 'first').open('w+b') as one, (h.root / 'second').open('w+b') as two:
        with monkeypatch.context() as patches:
            patches.setattr(sys, 'stdout', Router())
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(first, one)
                try:
                    assert ready.wait(15), 'first Stop did not reach flush'
                    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
                    local.raw, local.pause = two, False
                    hook._write_reply(hook.on_stop(h.event))
                    assert_delivered(h)
                finally:
                    release.set()
                future.result(timeout=15)
    assert len(flushed) == 2
    assert 'OLD REPORT' in json.loads((h.root / 'first').read_bytes())['systemMessage']
    assert 'OLD REPORT' in json.loads((h.root / 'second').read_bytes())['systemMessage']
    assert not hook._prompt_handoffs(h.run)


def test_buffered_text_keeps_its_order_before_descriptor_reply(delivery, monkeypatch):
    """A descriptor write must not jump ahead of text already accepted by stdout."""
    h, _ = delivery
    wire = h.root / 'ordered-wire'
    prefix = b'previous buffered stdout\n'
    with wire.open('wb', buffering=0) as raw:
        output = io.TextIOWrapper(io.BufferedWriter(raw), encoding='ascii', newline='\n')
        output.write(prefix.decode())
        assert wire.read_bytes() == b'', 'test requires genuinely pending text'
        try:
            with monkeypatch.context() as patches:
                assert run_stop(delivery, patches, output) == 0
            delivered = wire.read_bytes()
            assert 'produced_sequence' in hook._prompt_handoffs(h.run)[0]
            assert delivered.count(b'OLD REPORT') == 1, 'pending text duplicated the reply'
            assert delivered.startswith(prefix), (
                f'buffered prefix reordered after reply: head={delivered[:50]!r}, tail={delivered[-40:]!r}')
            assert delivered.count(prefix) == 1
            assert 'OLD REPORT' in json.loads(delivered[len(prefix):])['systemMessage']
            assert_delivered(h)
        finally:
            output.detach().detach()


def test_stdout_wrapper_uses_its_declared_descriptor(delivery, monkeypatch):
    """Characterize the boundary: a wrapper's fileno, rather than its text write, owns delivery."""
    h, _ = delivery
    with (h.root / 'declared').open('w+b') as declared, (h.root / 'text-destination').open('w+b') as text:
        class Wrapper(DescriptorOutput):
            def write(self, value):
                return text.write(value.encode())

        with monkeypatch.context() as patches:
            assert run_stop(delivery, patches, Wrapper(declared.fileno())) == 0
    assert (h.root / 'text-destination').read_bytes() == b''
    assert 'OLD REPORT' in json.loads((h.root / 'declared').read_bytes())['systemMessage']
    assert_delivered(h)


def test_descriptor_receipt_contention_after_flush_keeps_route_live(delivery, monkeypatch):
    h, _ = delivery
    held = []
    with (h.root / 'wire').open('w+b') as raw:
        class Output(DescriptorOutput):
            def flush(self):
                self.review_flushes = getattr(self, "review_flushes", 0) + 1
                if self.review_flushes == 1:
                    return  # new synchronization flush; old checks belong after writes
                assert b'OLD REPORT' in (h.root / 'wire').read_bytes()
                lock = hook._one_prompt(h.run)
                lock.__enter__()
                held.append(lock)

        try:
            with monkeypatch.context() as patches:
                assert run_stop(delivery, patches, Output(raw.fileno())) == 0
        finally:
            for lock in reversed(held):
                lock.__exit__(None, None, None)
    assert_live(h)


def test_prompt_receipt_updated_during_descriptor_flush_is_preserved(delivery, monkeypatch):
    h, _ = delivery
    flushed = []
    with (h.root / 'wire').open('w+b') as raw:
        class Output(DescriptorOutput):
            def flush(self):
                self.review_flushes = getattr(self, "review_flushes", 0) + 1
                if self.review_flushes == 1:
                    return  # new synchronization flush; old checks belong after writes
                assert b'OLD REPORT' in (h.root / 'wire').read_bytes()
                assert 'OLD REPORT' in str(h.prompt('durable instruction'))
                flushed.append(True)

        with monkeypatch.context() as patches:
            assert run_stop(delivery, patches, Output(raw.fileno())) == 0
    assert flushed == [True]
    assert hook._prompt_handoffs(h.run)[0]['produced_for'] == 'durable instruction'
    assert 'OLD REPORT' in str(h.prompt('durable instruction'))


@pytest.mark.parametrize('boundary', ['write', 'flush', 'receipt'])
def test_killed_process_at_descriptor_boundary_preserves_delivery_state(delivery, boundary):
    """Pause the actual descriptor writer, not an unused text write method or shutdown flush."""
    h, surface = delivery
    script = f'''
import io, json, os, sys
from pathlib import Path
import pytest
from support import Delivery, hook
from g6.harness import codex_hooks
p = pytest.MonkeyPatch()
h = Delivery(Path({str(h.root)!r}), p, initialize=False, session_id={h.event['session_id']!r})
control, output = sys.stdin, sys.stdout
def pause():
    Path({str(h.root / 'boundary')!r}).write_text('ready')
    control.buffer.read(1)
real_write = os.write
def write(fd, data):
    result = real_write(fd, data)
    if fd == output.fileno() and {boundary!r} == 'write':
        pause()
    return result
p.setattr(os, 'write', write)
class Output:
    def fileno(self):
        return output.fileno()
    def write(self, text):
        return output.write(text)
    flushes = 0
    def flush(self):
        self.flushes += 1
        if {boundary!r} == 'flush' and self.flushes == 2:
            pause()
        output.flush()
sys.stdout = Output()
publish = hook._StopReply.publish
def receipt(self):
    publish(self)
    if {boundary!r} == 'receipt':
        pause()
p.setattr(hook._StopReply, 'publish', receipt)
sys.stdin = io.TextIOWrapper(io.BytesIO({json.dumps(event_for(h)).encode()!r}))
raise SystemExit((hook if {surface!r} == 'claude' else codex_hooks).main(['stop']))
'''
    import time
    process = subprocess.Popen([sys.executable, '-B', '-c', script], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 25
        while not (h.root / 'boundary').exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert (h.root / 'boundary').exists(), 'descriptor boundary not reached'
        process.kill()
        wire, errors = process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=10)
    assert not errors, errors.decode(errors='replace')
    assert 'OLD REPORT' in json.loads(wire)['systemMessage']
    if boundary == 'receipt':
        assert_delivered(h)
    else:
        assert_live(h)


@pytest.mark.parametrize('capture', ['capsys', 'capfd'])
def test_capture_sink_with_and_without_os_descriptor(monkeypatch, request, capture):
    """Small capsys CLI counterpart without repository fixtures or third-party plugins."""
    captured = request.getfixturevalue(capture)
    from g6.harness import codex_hooks
    monkeypatch.setattr(hook, 'on_stop', lambda *a, **k: {'systemMessage': 'CAPTURE REPORT'})
    monkeypatch.setattr(codex_hooks, '_record_ruling', lambda *a: None)
    event = {'session_id': 's', 'cwd': str(HERE), 'hook_event_name': 'Stop', 'stop_hook_active': False}
    monkeypatch.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(event).encode())))
    assert codex_hooks.main(['stop']) == 0
    out = captured.readouterr().out
    assert json.loads(out)['systemMessage'] == 'CAPTURE REPORT'


@pytest.mark.parametrize('surface', ['claude', 'codex'])
@pytest.mark.parametrize('unbuffered', [False, True])
@pytest.mark.parametrize('precreate', [False, True], ids=['native_dirs', 'precreated_dirs'])
def test_unmodified_module_cli_replays_saved_reports_over_real_pipe(tmp_path, monkeypatch, surface, unbuffered,
                                                                 precreate):
    """Run the installed hook command shape, with no monkeypatches in the hook process.

    Only the retained completed reports are seeded. The real loop, handlers,
    Codex normalization, OS stdout and receipt publication execute unchanged.
    """
    from g6.core import keys
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_WORKFLOW_RECORD', 'off')
    keys.path().parent.mkdir(parents=True, exist_ok=True)
    keys.path().write_text('G6_LLM_PROVIDER=none\nG6_LOOP_CRITIC=off\n')
    sid = 'codex:module-session' if surface == 'codex' else 'module-session'
    repo = HERE.parents[1]
    previous = loop._task_binding(repo, 'old module task', os.environ['REVIEW_REVISION'])
    fresh = {**previous, 'task': 'new module task', 'run': 1}
    run = hook.folder(sid)
    run.mkdir(parents=True, exist_ok=True)
    if precreate:
        # A separate control for the sandbox's inability to use newly created mode=0700 directories.
        # The native_dirs nodes retain that exact failing setup for outside reruns.
        (run / '.hook_order').mkdir()
        hook.current(sid, fresh).mkdir()
    loop.completion_record.write_retained(run / 'task.json', json.dumps(fresh).encode())
    for asked, report in ((previous, 'OLD MODULE REPORT'), (fresh, 'CURRENT MODULE REPORT')):
        binding = loop._task_binding(asked['repo'], asked['task'], asked['base'])
        loop._finish(hook.current(sid, asked), {'task_binding': binding}, report, ending='clean')
    hook._write_prompt_handoffs(run, [dict(previous=previous, next=fresh,
                                        incoming=loop._task_binding(repo, fresh['task'], fresh['base']))])
    event = dict(session_id='module-session', cwd=str(repo), hook_event_name='Stop',
                 stop_hook_active=False, last_assistant_message='Done.')
    module = 'g6.harness.codex_hooks' if surface == 'codex' else 'g6.harness.completion_hook'
    command = [sys.executable, '-B', '-P'] + (['-u'] if unbuffered else []) + ['-m', module, 'stop']
    for attempt in range(2):
        child = subprocess.run(command, input=json.dumps(event).encode(), capture_output=True, timeout=30,
                               cwd=HERE, env=os.environ.copy())
        assert child.returncode == 0, child.stderr.decode(errors='replace')
        assert not child.stderr, child.stderr.decode(errors='replace')
        result = json.loads(child.stdout)
        assert ('OLD MODULE REPORT' in result['systemMessage']) == (attempt == 0)
        assert 'CURRENT MODULE REPORT' in result['systemMessage']
        if attempt == 0:
            assert 'produced_sequence' in hook._prompt_handoffs(run)[0]
        else:
            assert not hook._prompt_handoffs(run)


def test_attached_windows_console_writer(monkeypatch):
    output = sys.__stdout__
    if os.name != 'nt' or output is None or not os.isatty(output.fileno()):
        pytest.skip('no attached Windows console; pipes and files have separate real-process controls')
    published = []
    reply = hook._StopReply({'systemMessage': 'synthetic review 4 console control'}, {}, [])
    monkeypatch.setattr(hook._StopReply, 'publish', lambda self: published.append(True))
    monkeypatch.setattr(sys, 'stdout', output)
    hook._write_reply(reply)
    assert published == [True]


def test_buffered_update_file_flush_cannot_destroy_acknowledged_reply(delivery, monkeypatch):
    """A real BufferedRandom flush can overwrite the descriptor-written reply.

    Update-mode stdout has read-ahead, then pending output. Bypassing that buffer
    changes the raw cursor without updating its saved position. Its later flush
    seeks relative to the now-wrong cursor and overwrites the reply's final bytes.
    No os.write, fileno, flush, or receipt method is mocked.
    """
    h, _ = delivery
    wire = h.root / 'update-file'
    # All existing/pending output is legal leading JSON whitespace. The old
    # writer leaves one complete JSON document, with no unrelated log framing.
    wire.write_bytes(b' ' * 32)
    prefix = b' ' * 512
    with wire.open('r+b', buffering=0) as raw:
        output = io.TextIOWrapper(io.BufferedRandom(raw), encoding='ascii', newline='\n', write_through=True)
        assert output.buffer.read(1) == b' '  # native read-ahead leaves 31 unread bytes
        output.write(prefix.decode())         # encoded bytes pending in the real binary buffer
        assert wire.read_bytes() == b' ' * 32
        try:
            with monkeypatch.context() as patches:
                assert run_stop(delivery, patches, output) == 0
            data = wire.read_bytes()
            # Establish that the writer called this delivered and the next Stop
            # really discards the recovery route before checking the final wire.
            assert_delivered(h)
            assert 'OLD REPORT' in json.loads(data)['systemMessage'], (
                'successful flush destroyed a fully acknowledged reply')
        finally:
            output.detach().detach()
