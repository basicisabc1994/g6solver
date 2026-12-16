"""Review 3: lossless JSON tokens, duplicate pairs, deep foreign values and plain-JSON consumers."""
import copy
import errno
import json
import os
from pathlib import Path
import pickle

import pytest

from g6.cli import setup
from r3_common import ORIGINAL, allowance, install, run, seed, state, strict, tree


def deep(depth):
    return b'{"a":' * depth + b'1' + b'}' * depth


@pytest.mark.parametrize('door', ['install', 'remove', 'recover', 'doctor'])
@pytest.mark.parametrize('depth', [400, 600])
def test_deeply_nested_foreign_value_does_not_block_owned_operation(door, depth):
    """Claim B: foreign values never block recovery. 02eca85f parses and writes these depths."""
    nested = b'"foreign":' + deep(depth)
    if door == 'install':
        target = seed(ORIGINAL.replace(b'"foreign":1.0', nested))
    else:
        target = seed()
        assert 'now wraps' in install()
        target.write_bytes(target.read_bytes().replace(b'"foreign": 1.0', nested))
    expected = strict(target.read_bytes())['foreign']
    try:
        ok, diagnostic = run(door)
    except RecursionError:
        pytest.fail('an uncaught RecursionError escaped the %s door for a foreign value nested %d deep'
                    % (door, depth))
    assert ok, diagnostic
    assert strict(target.read_bytes())['foreign'] == expected


@pytest.mark.parametrize('door', ['install-rollback'])
def test_in_process_rollback_with_duplicate_statusline_is_byte_exact(monkeypatch, door):
    """Claim F: a rolled-back install leaves the byte-exact pre-install settings."""
    original = (b'{"statusLine":{"type":"command","command":"echo first"},"theme":"dark",'
                b'"statusLine":{"type":"command","command":"echo original"}}')
    target = seed(original)
    record, _ = setup._statusline_record(target)
    ordinary = os.replace

    def replace(source, destination):
        if Path(destination) == record:
            raise PermissionError(errno.EACCES, 'injected receipt write failure after settings replacement')
        return ordinary(source, destination)
    monkeypatch.setattr(os, 'replace', replace)
    text = install()
    assert 'nothing was installed' in text or 'did not finish' in text, text
    assert target.read_bytes() == original, ('rollback rewrote the settings instead of restoring the pre-install '
                                             'bytes: %r' % target.read_bytes())


def test_control_preview_and_profile_get_plain_strings(monkeypatch):
    """(c) control: the public preview API receives ordinary str values."""
    from g6._allowance import statusline as observer
    seen = []
    ordinary = observer.preview

    def preview(config, **kwargs):
        seen.append((type(config['statusLine']['command']), type(kwargs['profile']),
                     type(config['statusLine']['type'])))
        return ordinary(config, **kwargs)
    monkeypatch.setattr(observer, 'preview', preview)
    seed(br'{"statusLine":{"type":"command","command":"echo original"},"foreign":"\ud800"}')
    allowance().parent.mkdir(parents=True, exist_ok=True)
    allowance().write_bytes(br'{"profiles":{"claude":"claude"}}')
    assert 'now wraps' in install()
    assert seen and all(kind is str for kinds in seen for kind in kinds), seen


def test_control_written_files_are_strict_json_with_foreign_tokens():
    """(c) control: settings, receipt, journal, generation and allowance parse as strict JSON; tokens verbatim."""
    target = seed(br'{"statusLine":{"type":"command","command":"echo original","padding":1E+400,"k":"\ud800"},'
                  br'"f":-0,"f":"a","\udfff":[1e-9999999]}')
    assert 'now wraps' in install()
    data = target.read_bytes()
    for token in (b'1E+400', br'"\ud800"', b'-0', br'"a"', br'"\udfff"', b'1e-9999999'):
        assert token in data, token
    for path in [p for p in state().rglob('*') if p.is_file() and p.suffix in ('.json', '.generation')]:
        strict(path.read_bytes())
    record, _ = setup._statusline_record(target)
    assert b'1E+400' in record.read_bytes() and br'"\ud800"' in record.read_bytes()
    assert setup.remove_statusline([].append) == 0
    data = target.read_bytes()
    for token in (b'1E+400', br'"\ud800"', b'-0', br'"a"', br'"\udfff"', b'1e-9999999'):
        assert token in data, token


@pytest.mark.parametrize('clone', ['copy', 'deepcopy', 'pickle0', 'pickle5'])
def test_control_duplicate_pairs_survive_consumer_copies(clone):
    value = setup._json_loads(br'{"f":1E+400,"f":-0,"s":"\ud800","n":{"k":"a","k":[1,"\udfff"]}}')
    copier = {'copy': copy.copy, 'deepcopy': copy.deepcopy,
              'pickle0': lambda v: pickle.loads(pickle.dumps(v, protocol=0)),
              'pickle5': lambda v: pickle.loads(pickle.dumps(v, protocol=5))}[clone]
    copied = copier(value)
    assert setup._json_bytes(copied) == setup._json_bytes(value)
    assert b'1E+400' in setup._json_bytes(copied) and br'"a"' in setup._json_bytes(copied)
    copied['f'] = 'changed'
    assert b'1E+400' in setup._json_bytes(value)


def test_owned_command_with_lone_surrogate_refuses_with_a_statusline_code():
    """Text rules: a pre-write refusal says nothing was changed and names a coded cause, not raw codec text."""
    target = seed(br'{"statusLine":{"type":"command","command":"echo \ud800"},"foreign":1.0}')
    before = target.read_bytes(), tree(state())
    text = install()
    assert (target.read_bytes(), tree(state())) == before
    assert 'nothing was changed' in text, text
    assert 'G6_E_STATUSLINE_' in text, text
