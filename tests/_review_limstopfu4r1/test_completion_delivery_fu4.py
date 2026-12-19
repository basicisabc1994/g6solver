# SPDX-License-Identifier: Apache-2.0
"""Follow-up 4: text replies and ordered, descriptor-proven Stop delivery."""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("REVIEW_REVISION"):
    _review_pytest.skip("review-time test: needs REVIEW_REVISION", allow_module_level=True)

import importlib.util
import io
import json
from pathlib import Path
import sys

import pytest

from g6.harness import completion_hook as hook, codex_hooks


# Real retained handoffs and handlers, with synthetic offline reviews.
_spec = importlib.util.spec_from_file_location(
    'fu4_delivery_support', Path(__file__).with_name('test_completion_delivery_fu3_repair1.py'))
_support = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_support)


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
        monkeypatch.setattr(codex_hooks, 'normalize', lambda *args: h.event)
        entry = codex_hooks.main
    monkeypatch.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(json.dumps(h.event).encode())))
    monkeypatch.setattr(sys, 'stdout', output)
    return entry(['stop'])


def assert_live(h):
    assert 'produced_sequence' not in hook._prompt_handoffs(h.run)[0]
    assert 'OLD REPORT' in str(hook.on_stop(h.event))


def assert_delivered(h):
    assert 'produced_sequence' in hook._prompt_handoffs(h.run)[0]
    assert 'OLD REPORT' not in str(hook.on_stop(h.event))
    assert not hook._prompt_handoffs(h.run)


@pytest.mark.parametrize('capture', ['stringio', 'capsys'])
@pytest.mark.parametrize('surface,name', [
    ('claude', 'prompt'), ('claude', 'tool'), ('claude', 'stop'),
    ('codex', 'prompt'), ('codex', 'stop'),
])
def test_ordinary_cli_reply_uses_text_stream(monkeypatch, request, capture, surface, name):
    """Descriptor-only routing must not discard ordinary hook output."""
    output = io.StringIO() if capture == 'stringio' else request.getfixturevalue('capsys')
    reply = ({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': 'TEXT REPLY'}}
             if name == 'prompt' else {'systemMessage': 'TEXT REPLY'})
    if surface == 'claude':
        monkeypatch.setitem(hook.HOOKS, name, lambda event: reply)
        entry = hook.main
    else:
        monkeypatch.setattr(codex_hooks, 'normalize', lambda *args: {'session_id': 's', 'cwd': '.'})
        monkeypatch.setattr(hook, 'on_prompt' if name == 'prompt' else 'on_stop', lambda *a, **k: reply)
        monkeypatch.setattr(hook, '_task', lambda *a: {})
        monkeypatch.setattr(hook, 'current', lambda *a: (_ for _ in ()).throw(ValueError('no report')))
        entry = codex_hooks.main
    with monkeypatch.context() as patches:
        patches.setattr(sys, 'stdin', io.TextIOWrapper(io.BytesIO(b'{}')))
        if capture == 'stringio':
            patches.setattr(sys, 'stdout', output)
        assert entry([name]) == 0
    text = output.getvalue() if capture == 'stringio' else output.readouterr().out
    assert text == json.dumps(reply, ensure_ascii=True) + '\n'


def test_buffered_text_precedes_stop_reply(delivery, monkeypatch, tmp_path):
    """Missing the pre-write flush reorders earlier accepted stdout text."""
    h, _ = delivery
    wire = tmp_path / 'ordered-wire'
    prefix = b'previous buffered stdout\n'
    with wire.open('wb', buffering=0) as raw:
        output = io.TextIOWrapper(io.BufferedWriter(raw), encoding='ascii', newline='\n')
        try:
            output.write(prefix.decode('ascii'))
            assert wire.read_bytes() == b''
            with monkeypatch.context() as patches:
                assert run_stop(delivery, patches, output) == 0
            data = wire.read_bytes()
            assert data.startswith(prefix), 'pending text must precede descriptor reply'
            assert data.count(prefix) == 1
            assert 'OLD REPORT' in json.loads(data[len(prefix):])['systemMessage']
            assert data.count(b'OLD REPORT') == 1
            assert_delivered(h)
        finally:
            output.close()


def test_buffered_update_file_preserves_acknowledged_reply(delivery, monkeypatch, tmp_path):
    """Read-ahead plus pending output must not overwrite an acknowledged JSON tail."""
    h, _ = delivery
    wire = tmp_path / 'update-wire'
    wire.write_bytes(b' ' * 32)
    with wire.open('r+b', buffering=0) as raw:
        output = io.TextIOWrapper(io.BufferedRandom(raw), encoding='ascii', newline='\n', write_through=True)
        try:
            assert output.buffer.read(1) == b' '
            output.write(' ' * 512)
            assert wire.read_bytes() == b' ' * 32
            with monkeypatch.context() as patches:
                assert run_stop(delivery, patches, output) == 0
            assert 'OLD REPORT' in json.loads(wire.read_bytes())['systemMessage']
            assert wire.read_bytes().endswith(b'\n')
            assert_delivered(h)
        finally:
            output.close()


@pytest.mark.parametrize('capture', ['stringio', 'capsys'])
def test_text_only_stop_repeats_without_receipt(delivery, monkeypatch, request, capture):
    """Text fallback is useful output, but cannot retire the recovery route."""
    h, _ = delivery
    captured = None if capture == 'stringio' else request.getfixturevalue('capsys')
    output = io.StringIO() if captured is None else sys.stdout
    with monkeypatch.context() as patches:
        assert run_stop(delivery, patches, output) == 0
    text = output.getvalue() if captured is None else captured.readouterr().out
    assert 'OLD REPORT' in json.loads(text)['systemMessage']
    assert_live(h)


def test_failed_pre_write_flush_preserves_route_and_writes_no_reply(delivery, monkeypatch, tmp_path):
    """A failing synchronization boundary must stop before descriptor output."""
    h, _ = delivery
    wire = tmp_path / 'failed-flush-wire'
    with wire.open('w+b') as raw:
        class Output:
            def fileno(self):
                return raw.fileno()

            def write(self, text):
                raise AssertionError('descriptor failure must not use text fallback')

            def flush(self):
                raise BrokenPipeError('pre-write flush failed')

        with monkeypatch.context() as patches:
            assert run_stop(delivery, patches, Output()) == 0
        assert wire.read_bytes() == b'', 'failed pre-write flush must prevent reply bytes'
    assert_live(h)


def test_ordinary_reply_flushes_and_propagates_text_failure(monkeypatch):
    """Only receipt-carrying Stop replies suppress uncertain delivery errors."""
    class Output(io.StringIO):
        def flush(self):
            raise BrokenPipeError('ordinary text flush failed')

    output = Output()
    with monkeypatch.context() as patches:
        patches.setattr(sys, 'stdout', output)
        with pytest.raises(BrokenPipeError, match='ordinary text flush failed'):
            hook._write_reply({'systemMessage': 'ordinary'})
    assert json.loads(output.getvalue()) == {'systemMessage': 'ordinary'}
