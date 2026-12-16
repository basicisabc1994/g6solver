"""Adversarial fu4 review: production always comes from run.py's named archive."""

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
import threading

import pytest

from support import Delivery, hook, loop
from test_prior_review4 import (delivery, run_stop, abandon_prompt,
                                assert_live, assert_delivered, DescriptorOutput)

HERE = Path(__file__).resolve().parent


def test_named_snapshot():
    assert str(HERE / 'snapshots' / os.environ['REVIEW_REVISION']) in hook.__file__


@pytest.mark.parametrize('kind', ['prompt', 'tool', 'session', 'plain_stop', 'empty'])
@pytest.mark.parametrize('failure', ['none', 'write', 'flush'])
def test_ordinary_stream_contract(monkeypatch, kind, failure):
    reply = {} if kind == 'empty' else {'systemMessage': kind}
    calls = []

    class Output(io.StringIO):
        def fileno(self):
            pytest.fail('ordinary reply consulted descriptor')

        def write(self, text):
            calls.append('write')
            if failure == 'write':
                raise OSError('text write')
            return super().write(text)

        def flush(self):
            calls.append('flush')
            if failure == 'flush':
                raise OSError('text flush')

    output = Output()
    with monkeypatch.context() as p:
        p.setattr(sys, 'stdout', output)
        if failure == 'none':
            hook._write_reply(reply)
        else:
            with pytest.raises(OSError, match='text ' + failure):
                hook._write_reply(reply)
    if failure == 'none':
        assert output.getvalue() == json.dumps(reply) + '\n'
        assert calls[-1] == 'flush'


def test_missing_stdout_never_publishes(delivery, monkeypatch):
    h, _ = delivery
    with monkeypatch.context() as p:
        assert run_stop(delivery, p, None) == 0
    assert_live(h)


@pytest.mark.parametrize('reason', ['unsupported', 'raises', 'fallback_write', 'fallback_flush'])
def test_fileno_fallback_cannot_publish(delivery, monkeypatch, reason):
    h, _ = delivery

    class Output(io.StringIO):
        def fileno(self):
            if reason == 'unsupported':
                raise io.UnsupportedOperation('no descriptor')
            raise OSError('fileno unavailable')

        def write(self, value):
            if reason == 'fallback_write':
                super().write(value[:9])
                raise BrokenPipeError('partial fallback')
            return super().write(value)

        def flush(self):
            if reason == 'fallback_flush':
                raise BrokenPipeError('fallback flush')

    output = Output()
    with monkeypatch.context() as p:
        assert run_stop(delivery, p, output) == 0
    assert_live(h)
    if reason in ('unsupported', 'raises'):
        assert 'OLD REPORT' in json.loads(output.getvalue())['systemMessage']


def test_partial_pending_text_flush_failure_writes_no_reply(delivery, monkeypatch):
    h, _ = delivery
    with (h.root / 'wire').open('w+b', buffering=0) as raw:
        class Output(DescriptorOutput):
            def flush(self):
                os.write(self.fd, b'prior prompt prefix')
                raise OSError('failed after partial pending text')

        with monkeypatch.context() as p:
            assert run_stop(delivery, p, Output(raw.fileno())) == 0
        assert (h.root / 'wire').read_bytes() == b'prior prompt prefix'
    assert_live(h)


def test_fileno_not_requeried_after_preflush(delivery, monkeypatch):
    h, _ = delivery
    calls = []
    with (h.root / 'wire').open('w+b', buffering=0) as raw:
        class Output(DescriptorOutput):
            def fileno(self):
                calls.append('fileno')
                if 'flush' in calls:
                    raise OSError('late fileno unsupported')
                return self.fd

            def flush(self):
                calls.append('flush')

        with monkeypatch.context() as p:
            assert run_stop(delivery, p, Output(raw.fileno())) == 0
        assert 'OLD REPORT' in json.loads((h.root / 'wire').read_bytes())['systemMessage']
    assert calls == ['fileno', 'flush', 'flush']
    assert_delivered(h)


@pytest.mark.parametrize('earlier', ['prompt', 'tool'])
def test_ordinary_then_stop_on_one_real_pipe(delivery, monkeypatch, earlier):
    h, _ = delivery
    read_fd, write_fd = os.pipe()
    data = []

    def drain():
        with os.fdopen(read_fd, 'rb', buffering=0) as reader:
            while part := reader.read(4096):
                data.append(part)

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(drain)
        output = os.fdopen(write_fd, 'w', encoding='utf-8', newline='\n')
        try:
            with monkeypatch.context() as p:
                p.setattr(sys, 'stdout', output)
                hook._write_reply({'systemMessage': earlier})
                # Also leave genuine pending text between the ordinary and Stop replies.
                output.write(' ' * 29)
                assert run_stop(delivery, p, output) == 0
        finally:
            output.close()
        future.result(timeout=10)
    lines = b''.join(data).splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0]) == {'systemMessage': earlier}
    assert 'OLD REPORT' in json.loads(lines[1])['systemMessage']
    assert_delivered(h)


@pytest.mark.parametrize('boundary', ['preflush', 'postflush', 'publish'])
def test_concurrent_stop_does_not_resurrect(delivery, monkeypatch, boundary):
    h, _ = delivery
    ready, release = threading.Event(), threading.Event()
    local = threading.local()
    real_publish = hook._StopReply.publish

    def pause():
        ready.set()
        assert release.wait(15), 'second Stop never released writer'

    class Router:
        def fileno(self):
            return local.raw.fileno()

        def flush(self):
            local.flushes += 1
            if local.first and ((boundary == 'preflush' and local.flushes == 1) or
                                (boundary == 'postflush' and local.flushes == 2)):
                pause()
            local.raw.flush()

    def publish(reply):
        if local.first and boundary == 'publish':
            pause()
        real_publish(reply)

    def first(raw):
        local.raw, local.first, local.flushes = raw, True, 0
        hook._write_reply(hook.on_stop(h.event))

    with (h.root / 'first').open('w+b', buffering=0) as one, (h.root / 'second').open('w+b', buffering=0) as two:
        with monkeypatch.context() as p:
            p.setattr(sys, 'stdout', Router())
            p.setattr(hook._StopReply, 'publish', publish)
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(first, one)
                try:
                    assert ready.wait(15), 'first Stop missed boundary'
                    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
                    local.raw, local.first, local.flushes = two, False, 0
                    hook._write_reply(hook.on_stop(h.event))
                    assert_delivered(h)
                finally:
                    release.set()
                future.result(timeout=15)
    assert 'OLD REPORT' in json.loads((h.root / 'first').read_bytes())['systemMessage']
    assert 'OLD REPORT' in json.loads((h.root / 'second').read_bytes())['systemMessage']
    assert not hook._prompt_handoffs(h.run)


def test_noop_wrapper_flush_cannot_reorder_an_acknowledged_reply(delivery, monkeypatch):
    """LIMIT probe: a wrapper which violates flush's drain contract defeats blanket ordering."""
    h, _ = delivery
    wire = h.root / 'wire'
    with wire.open('wb', buffering=0) as raw:
        text = io.TextIOWrapper(io.BufferedWriter(raw), encoding='ascii', newline='\n')
        text.write('earlier text\n')

        class Wrapper(DescriptorOutput):
            def write(self, value):
                return text.write(value)

        with monkeypatch.context() as p:
            assert run_stop(delivery, p, Wrapper(raw.fileno())) == 0
        try:
            assert wire.read_bytes().startswith(b'{')
            assert_delivered(h)
            text.flush()
            delivered = wire.read_bytes()
            assert delivered.startswith(b'earlier text\n'), (
                'wrapper returned from both flush calls without draining prior text; receipt already retired')
        finally:
            text.detach().detach()


@pytest.mark.parametrize('decision', ['stop', 'block'])
def test_codex_translation_preserves_receipt_carrier(delivery, monkeypatch, decision):
    from g6.harness import codex_hooks
    h, _ = delivery
    reply = hook.on_stop(h.event)
    assert isinstance(reply, hook._StopReply)
    if decision == 'block':
        message = reply.pop('systemMessage')
        reply.update(decision='block', reason=message)
    with monkeypatch.context() as p:
        p.setattr(hook, 'on_stop', lambda *a, **k: reply)
        p.setattr(codex_hooks, 'normalize', lambda *a: h.event)
        assert codex_hooks.handle('stop', {}) is reply
    with (h.root / 'wire').open('w+', encoding='utf-8') as output:
        with monkeypatch.context() as p:
            p.setattr(sys, 'stdout', output)
            hook._write_reply(reply)
    assert_delivered(h)


@pytest.mark.parametrize('at_flush', [1, 2], ids=['prewrite', 'postwrite'])
def test_prompt_receipt_at_either_flush_is_preserved(delivery, monkeypatch, at_flush):
    h, _ = delivery
    calls = []
    wire = h.root / 'wire'
    with wire.open('w+b', buffering=0) as raw:
        class Output(DescriptorOutput):
            def flush(self):
                calls.append('flush')
                if len(calls) == at_flush:
                    assert ('OLD REPORT' in wire.read_bytes().decode()) == (at_flush == 2)
                    assert 'OLD REPORT' in str(h.prompt('durable instruction'))

        with monkeypatch.context() as p:
            assert run_stop(delivery, p, Output(raw.fileno())) == 0
    assert calls == ['flush', 'flush']
    assert hook._prompt_handoffs(h.run)[0]['produced_for'] == 'durable instruction'
    assert 'OLD REPORT' in str(h.prompt('durable instruction'))


def test_main_publishes_once_then_plain_stop_is_text(delivery, monkeypatch):
    h, _ = delivery
    real_publish = hook._StopReply.publish
    published = []
    flushes = []
    wire = h.root / 'wire'

    def publish(reply):
        assert flushes == [1, 2]
        assert 'OLD REPORT' in json.loads(wire.read_bytes())['systemMessage']
        published.append(reply)
        real_publish(reply)

    with wire.open('w+b', buffering=0) as raw:
        class Output(DescriptorOutput):
            def flush(self):
                assert not published
                assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
                flushes.append(len(flushes) + 1)
                assert bool(wire.read_bytes()) == (len(flushes) == 2)

        with monkeypatch.context() as p:
            p.setattr(hook._StopReply, 'publish', publish)
            assert run_stop(delivery, p, Output(raw.fileno())) == 0
    assert len(published) == 1
    # No retained receipt on the second Stop: this must again work with a text-only sink.
    text = io.StringIO()
    with monkeypatch.context() as p:
        p.setattr(hook._StopReply, 'publish', publish)
        assert run_stop(delivery, p, text) == 0
    assert 'OLD REPORT' not in json.loads(text.getvalue())['systemMessage']
    assert len(published) == 1
    assert not hook._prompt_handoffs(h.run)
