"""Offline adversarial review 3. Production comes only from run.py's git archive."""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("REVIEW_REVISION"):
    _review_pytest.skip("review-time test: needs REVIEW_REVISION", allow_module_level=True)

from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import sys
import subprocess
import threading
import uuid

import pytest

from support import Delivery, hook, loop

HERE = Path(__file__).resolve().parent


@pytest.fixture
def delivery(monkeypatch):
    root = HERE / 'cases' / (os.environ['REVIEW_REVISION'][:8] + '-' + uuid.uuid4().hex)
    root.mkdir(parents=True)
    return Delivery(root, monkeypatch)


def abandon_prompt(h, monkeypatch):
    def lost(*a, **k):
        raise RuntimeError('unwritten prompt')
    with monkeypatch.context() as p:
        p.setattr(hook, '_context', lost)
        with pytest.raises(RuntimeError, match='unwritten prompt'):
            h.prompt('durable instruction')
    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]


def main(h, monkeypatch, output, surface):
    if surface == 'claude':
        entry = hook.main
    else:
        from g6.harness import codex_hooks
        # Isolate protocol normalization from the writer under test; use the
        # real adapter, translation, shared handler and process writer.
        monkeypatch.setattr(codex_hooks, 'normalize', lambda *a: h.event)
        entry = codex_hooks.main
    monkeypatch.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(h.event).encode())))
    monkeypatch.setattr(sys, 'stdout', output)
    return entry(['stop'])


def test_snapshot_is_named_revision():
    assert str(HERE / 'snapshots' / os.environ['REVIEW_REVISION']) in hook.__file__


@pytest.mark.parametrize('surface', ['claude', 'codex'])
@pytest.mark.parametrize('stream', ['short_text', 'short_raw'])
def test_partial_write_must_not_acknowledge_missing_report(delivery, monkeypatch, surface, stream):
    """Short writes are successful calls but not full reply delivery."""
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    sink = io.BytesIO()

    class ShortText(io.TextIOBase):
        def write(self, text):
            accepted = min(8, len(text))
            sink.write(text[:accepted].encode('ascii'))
            return accepted

    class ShortRaw(io.RawIOBase):
        def writable(self):
            return True

        def write(self, data):
            accepted = min(8, len(data))
            sink.write(data[:accepted])
            return accepted

    output = (ShortText() if stream == 'short_text' else
              io.TextIOWrapper(ShortRaw(), encoding='ascii', write_through=True))
    with monkeypatch.context() as p:
        assert main(h, p, output, surface) == 0
    assert b'OLD REPORT' not in sink.getvalue(), sink.getvalue()
    receipt = hook._prompt_handoffs(h.run)[0]
    retry = hook.on_stop(h.event)
    assert 'produced_sequence' not in receipt and 'OLD REPORT' in str(retry), (
        'partial stdout was acknowledged: bytes=' + repr(sink.getvalue()) +
        '; produced_sequence=' + str(receipt.get('produced_sequence')) + '; retry=' + str(retry))


# LEAD NOTE 2026-12-09 (lim-stop fu4, ruling 3): failure injected at os.write or the post-write flush
@pytest.mark.parametrize('surface', ['claude', 'codex'])
@pytest.mark.parametrize('failure', ['invalid_fd', 'broken_write', 'partial_then_error', 'invalid_count', 'flush'])
def test_raising_output_keeps_route(delivery, monkeypatch, surface, failure):
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    real_write = os.write
    wire = h.root / 'failed-output'
    with wire.open('w+b', buffering=0) as raw:
        class Output:
            def fileno(self):
                return -1 if failure == 'invalid_fd' else raw.fileno()

            def write(self, text):
                raise AssertionError('descriptor failure must not fall back to text')

            def flush(self):
                if failure == 'flush' and raw.tell():
                    raise BrokenPipeError('post-write flush failed')

        def write(fd, data):
            if fd != raw.fileno():
                return real_write(fd, data)
            if failure == 'broken_write':
                raise BrokenPipeError('closed pipe')
            if failure == 'partial_then_error':
                real_write(fd, data[:8])
                raise BrokenPipeError('pipe closed after partial output')
            if failure == 'invalid_count':
                return '1'
            return real_write(fd, data)

        with monkeypatch.context() as p:
            p.setattr(os, 'write', write)
            assert main(h, p, Output(), surface) == 0
    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
    assert 'OLD REPORT' in str(hook.on_stop(h.event))


# LEAD NOTE 2026-12-09 (lim-stop fu4, ruling 3): descriptor-backed success sink; the receipt needs proven OS delivery
def test_two_stops_one_paused_before_flush_do_not_resurrect_retired_route(delivery, monkeypatch):
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    at_flush = threading.Event()
    release = threading.Event()
    local = threading.local()

    class Router:
        def fileno(self):
            return local.output.fileno()

        def write(self, text):
            return local.output.write(text)

        def flush(self):
            local.flushes += 1
            if getattr(local, 'pause', False) and local.flushes == 2:
                at_flush.set()
                assert release.wait(10), 'second Stop never released the first writer'
            local.output.flush()

    def first(output):
        local.output, local.pause, local.flushes = output, True, 0
        hook._write_reply(hook.on_stop(h.event))

    with (h.root / 'first-wire').open('w+', encoding='utf-8') as first_output, (
            h.root / 'second-wire').open('w+', encoding='utf-8') as second_output:
        with monkeypatch.context() as p:
            p.setattr(sys, 'stdout', Router())
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(first, first_output)
                try:
                    assert at_flush.wait(10), 'first Stop did not reach post-write flush'
                    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
                    local.output, local.pause, local.flushes = second_output, False, 0
                    hook._write_reply(hook.on_stop(h.event))
                    assert hook._prompt_handoffs(h.run)[0]['produced_sequence'] > 0
                    assert 'OLD REPORT' not in str(hook.on_stop(h.event))
                    assert not hook._prompt_handoffs(h.run)
                finally:
                    release.set()
                future.result(timeout=10)
    assert 'OLD REPORT' in json.loads((h.root / 'first-wire').read_bytes())['systemMessage']
    assert 'OLD REPORT' in json.loads((h.root / 'second-wire').read_bytes())['systemMessage']
    assert not hook._prompt_handoffs(h.run), 'late writer resurrected an acknowledged route'


@pytest.mark.parametrize('surface', ['claude', 'codex'])
def test_detached_stdout_cannot_acknowledge_report(delivery, monkeypatch, surface):
    """Python permits stdout=None (detached/no-console standard output)."""
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    marker = h.root / 'no-stdout-result.json'
    inner = f'''
import io
import json
import sys
from pathlib import Path
import pytest
from support import Delivery, hook, loop
p = pytest.MonkeyPatch()
h = Delivery(Path({str(h.root)!r}), p, initialize=False)
sys.stdout.close()
sys.stdout = None
entry = hook.main
if {surface!r} == 'codex':
    from g6.harness import codex_hooks
    p.setattr(codex_hooks, 'normalize', lambda *a: h.event)
    entry = codex_hooks.main
p.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(h.event).encode())))
status = entry(['stop'])
Path({str(marker)!r}).write_text(json.dumps(dict(status=status, routes=hook._prompt_handoffs(h.run))))
'''
    child = subprocess.run([sys.executable, '-B', '-c', inner], capture_output=True, timeout=20)
    assert child.returncode == 0, child.stderr.decode(errors='replace')
    assert child.stdout == b''
    result = json.loads(marker.read_text())
    assert result['status'] == 0
    retry = hook.on_stop(h.event)
    assert 'produced_sequence' not in result['routes'][0] and 'OLD REPORT' in str(retry), (
        'Stop acknowledged a report with no stdout: receipt=' + str(result['routes'][0].get('produced_sequence')) +
        '; retry=' + str(retry))


@pytest.mark.parametrize('surface', ['claude', 'codex'])
def test_real_nonblocking_stdout_pipe_cannot_acknowledge_unwritten_report(delivery, monkeypatch, surface):
    """Use actual OS pipe backpressure and the TextIOWrapper/FileIO stack of -u."""
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    reader, writer = os.pipe()
    output = None
    try:
        os.set_blocking(writer, False)
        while True:
            try:
                count = os.write(writer, b'x' * 4096)
                if not count:
                    break
            except BlockingIOError:
                break
        output = io.TextIOWrapper(io.FileIO(writer, 'wb', closefd=False),
                                  encoding='ascii', write_through=True)
        with monkeypatch.context() as p:
            assert main(h, p, output, surface) == 0
        receipt = hook._prompt_handoffs(h.run)[0]
        output.close()
        output = None
        os.close(writer)
        writer = None
        wire = b''
        while chunk := os.read(reader, 4096):
            wire += chunk
        assert b'OLD REPORT' not in wire, wire[-100:]
        retry = hook.on_stop(h.event)
        assert 'produced_sequence' not in receipt and 'OLD REPORT' in str(retry), (
            'full nonblocking OS pipe lost report but received receipt=' + str(receipt.get('produced_sequence')) +
            '; retry=' + str(retry))
    finally:
        if output is not None:
            output.close()
        if writer is not None:
            os.close(writer)
        os.close(reader)


def test_partial_recovery_with_no_available_report_says_deferred(delivery, monkeypatch):
    """Recover the task switch, but hold both old and new review-step locks."""
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    fresh = hook._task(h.run)
    loop.completion_record.write_retained(h.run / 'task.json', json.dumps(h.binding).encode())
    with loop._held(h.run), loop._held(hook.current('s', fresh)):
        reply = hook.on_stop(h.event)
    assert hook._task(h.run) == fresh
    assert 'OLD REPORT' not in str(reply), 'prior step lock must prevent report delivery'
    assert loop.ALREADY_RUNNING not in str(reply), 'switch recovered, so did-nothing is false'
    assert 'deferred' in str(reply).lower()


def test_partial_queue_drain_keeps_undelivered_report(delivery):
    h = delivery
    h.finish()
    sequence = hook._hook_sequence(h.event)
    hook._queue_join(h.run, h.binding, 'first instruction', sequence)
    hook._queue_join(h.run, h.binding, 'second instruction', hook._hook_sequence(h.event))
    fresh_run = hook.current('s', {**h.binding, 'run': 1})
    with loop._held(fresh_run):
        reply = hook.on_stop(h.event)
    asked = hook._task(h.run)
    assert asked['run'] == 1 and 'first instruction' in asked['task']
    assert 'OLD REPORT' in str(reply)
    assert loop.ALREADY_RUNNING not in str(reply)
    assert hook._pending_joins(h.run)[0]['prompt'] == 'second instruction'
    later = hook.on_stop(h.event)
    assert 'second instruction' in hook._task(h.run)['task']
    assert 'OLD REPORT' in str(later)


# LEAD NOTE 2026-12-09 (lim-stop fu4, ruling 3): descriptor-backed success sink; the receipt needs proven OS delivery
@pytest.mark.parametrize('surface', ['claude', 'codex'])
def test_successful_cli_writers_publish_once_and_next_stop_retires(delivery, monkeypatch, surface):
    h = delivery
    h.finish()
    abandon_prompt(h, monkeypatch)
    with (h.root / 'first-wire').open('w+', encoding='utf-8') as first_output:
        with monkeypatch.context() as p:
            assert main(h, p, first_output, surface) == 0
    assert 'OLD REPORT' in json.loads((h.root / 'first-wire').read_bytes())['systemMessage']
    assert 'produced_sequence' in hook._prompt_handoffs(h.run)[0]
    with (h.root / 'second-wire').open('w+', encoding='utf-8') as second_output:
        with monkeypatch.context() as p:
            assert main(h, p, second_output, surface) == 0
    assert 'OLD REPORT' not in (h.root / 'second-wire').read_text(encoding='utf-8')
    assert not hook._prompt_handoffs(h.run)
