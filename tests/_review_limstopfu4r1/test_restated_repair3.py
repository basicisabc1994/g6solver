# REVIEW-LOCAL timing restatement: defer old output-dependent checks to flush 2.
# SPDX-License-Identifier: Apache-2.0
"""Stop receipts require complete OS delivery on both hook entry points."""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("REVIEW_REVISION"):
    _review_pytest.skip("review-time test: needs REVIEW_REVISION", allow_module_level=True)

import importlib.util
import io
import json
import os
from pathlib import Path
import sys

import pytest

from g6.harness import completion_hook as hook, codex_hooks


# Reuse synthetic reviews and real retained state, without reviewer imports.
_spec = importlib.util.spec_from_file_location(
    'repair1_delivery', Path(__file__).with_name('test_completion_delivery_fu3_repair1.py'))
_support = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_support)


class DescriptorOutput:
    """Text interface over a real descriptor; writes may accept only a prefix."""

    def __init__(self, descriptor):
        self.descriptor = descriptor

    def fileno(self):
        return self.descriptor

    def write(self, text):
        return os.write(self.descriptor, text.encode('ascii'))

    def flush(self):
        pass


@pytest.fixture(params=['claude', 'codex'])
def delivery(tmp_path, monkeypatch, request):
    h = _support.Delivery(tmp_path, monkeypatch)
    h.finish()

    def lost(*args, **kwargs):
        raise RuntimeError('undelivered prompt')

    with monkeypatch.context() as patches:
        patches.setattr(hook, '_context', lost)
        with pytest.raises(RuntimeError, match='undelivered prompt'):
            h.prompt()
    return h, request.param


def run_stop(delivery, monkeypatch, output):
    h, surface = delivery
    entry = hook.main
    if surface == 'codex':
        # Isolate protocol normalization, retaining translation and the writer.
        monkeypatch.setattr(codex_hooks, 'normalize', lambda *args: h.event)
        entry = codex_hooks.main
    monkeypatch.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(h.event).encode())))
    monkeypatch.setattr(sys, 'stdout', output)
    return entry(['stop'])


def assert_live(h):
    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0], 'unwritten report acknowledged'
    assert 'OLD REPORT' in str(hook.on_stop(h.event)), 'next Stop lost the report'


def test_short_descriptor_writes_complete_before_receipt(delivery, monkeypatch, tmp_path):
    """Ignoring a positive short count must not acknowledge a truncated reply."""
    h, _ = delivery
    wire = tmp_path / 'wire'
    real_write = os.write
    with wire.open('w+b') as raw:
        descriptor = raw.fileno()

        def short_write(fd, data):
            return real_write(fd, data[:8] if fd == descriptor else data)

        class Output(DescriptorOutput):
            def flush(self):
                self.review_flushes = getattr(self, "review_flushes", 0) + 1
                if self.review_flushes == 1:
                    return  # new synchronization flush; old checks belong after writes
                # A successful flush still cannot precede full delivery.
                assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
                assert 'OLD REPORT' in json.loads(wire.read_bytes())['systemMessage']

        with monkeypatch.context() as patches:
            patches.setattr(os, 'write', short_write)
            assert run_stop(delivery, patches, Output(descriptor)) == 0
    assert wire.read_bytes().endswith(b'\n')
    assert 'OLD REPORT' in json.loads(wire.read_bytes())['systemMessage']
    assert 'produced_sequence' in hook._prompt_handoffs(h.run)[0]
    assert 'OLD REPORT' not in str(hook.on_stop(h.event))
    assert not hook._prompt_handoffs(h.run)


@pytest.mark.parametrize('stalled', [0, None], ids=['zero', 'none'])
def test_zero_or_none_write_keeps_report_live(delivery, monkeypatch, tmp_path, stalled):
    """A prefix followed by no progress must not count as a delivered reply."""
    h, _ = delivery
    wire = tmp_path / 'wire'
    real_write = os.write
    with wire.open('w+b') as raw:
        descriptor = raw.fileno()
        wrote_prefix = False

        def no_progress(fd, data):
            nonlocal wrote_prefix
            if fd != descriptor:
                return real_write(fd, data)
            if wrote_prefix:
                return stalled
            wrote_prefix = True
            return real_write(fd, data[:8])

        with monkeypatch.context() as patches:
            patches.setattr(os, 'write', no_progress)
            assert run_stop(delivery, patches, DescriptorOutput(descriptor)) == 0
    assert len(wire.read_bytes()) == 8
    assert_live(h)


@pytest.mark.parametrize('kind', ['missing', 'detached', 'text_only'])
def test_detached_stdout_keeps_report_live(delivery, monkeypatch, kind):
    """No text-only or missing stream can establish OS delivery."""
    h, _ = delivery
    output = None
    buffer = None
    if kind == 'detached':
        output = io.TextIOWrapper(io.BytesIO())
        buffer = output.detach()
    elif kind == 'text_only':
        output = io.StringIO()
    try:
        with monkeypatch.context() as patches:
            assert run_stop(delivery, patches, output) == 0
        assert_live(h)
    finally:
        if buffer is not None:
            buffer.close()
        if kind == 'text_only':
            output.close()


def test_real_nonblocking_pipe_keeps_unwritten_report_live(delivery, monkeypatch):
    """FileIO can return None on EAGAIN while TextIOWrapper reports success."""
    h, _ = delivery
    reader, writer = os.pipe()
    output = None
    try:
        os.set_blocking(writer, False)
        while True:
            try:
                if not os.write(writer, b'x' * 4096):
                    break
            except BlockingIOError:
                break
        output = io.TextIOWrapper(io.FileIO(writer, 'wb', closefd=False),
                                  encoding='ascii', write_through=True)
        with monkeypatch.context() as patches:
            assert run_stop(delivery, patches, output) == 0
        output.close()
        output = None
        os.close(writer)
        writer = None
        wire = bytearray()
        while chunk := os.read(reader, 4096):
            wire.extend(chunk)
        assert b'OLD REPORT' not in wire
        assert_live(h)
    finally:
        if output is not None:
            output.close()
        if writer is not None:
            os.close(writer)
        os.close(reader)


@pytest.mark.parametrize('failure', ['write', 'partial_then_error', 'flush', 'fileno'])
def test_output_exception_keeps_report_live(delivery, monkeypatch, tmp_path, failure):
    """Descriptor and flush failures leave the same durable recovery route."""
    h, _ = delivery
    real_write = os.write
    wire = tmp_path / 'wire'
    with wire.open('w+b') as raw:
        descriptor = raw.fileno()
        wrote_prefix = False

        def failing_write(fd, data):
            nonlocal wrote_prefix
            if fd != descriptor or failure not in ('write', 'partial_then_error'):
                return real_write(fd, data)
            if failure == 'partial_then_error' and not wrote_prefix:
                wrote_prefix = True
                return real_write(fd, data[:8])
            raise BrokenPipeError('output write failed')

        class Output(DescriptorOutput):
            def fileno(self):
                if failure == 'fileno':
                    raise RuntimeError('descriptor unavailable')
                return super().fileno()

            def flush(self):
                if failure == 'flush':
                    raise BrokenPipeError('output flush failed')

        with monkeypatch.context() as patches:
            patches.setattr(os, 'write', failing_write)
            assert run_stop(delivery, patches, Output(descriptor)) == 0
    assert_live(h)


def test_complete_reply_reaches_os_before_flush_and_receipt(delivery, monkeypatch, tmp_path):
    """Successful descriptor delivery publishes, and the next Stop retires."""
    h, _ = delivery
    wire = tmp_path / 'wire'
    with wire.open('w+b') as raw:
        class Output(DescriptorOutput):
            def write(self, text):
                raise AssertionError('text writes do not prove OS delivery')

            def flush(self):
                self.review_flushes = getattr(self, "review_flushes", 0) + 1
                if self.review_flushes == 1:
                    return  # new synchronization flush; old checks belong after writes
                assert 'OLD REPORT' in json.loads(wire.read_bytes())['systemMessage']
                assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]

        with monkeypatch.context() as patches:
            assert run_stop(delivery, patches, Output(raw.fileno())) == 0
    assert 'OLD REPORT' in json.loads(wire.read_bytes())['systemMessage']
    assert 'produced_sequence' in hook._prompt_handoffs(h.run)[0]
    assert 'OLD REPORT' not in str(hook.on_stop(h.event))
    assert not hook._prompt_handoffs(h.run)
