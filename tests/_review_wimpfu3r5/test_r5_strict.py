"""Review 5 (b): strictness after the splice. Non-JSON input refuses at every door and changes nothing."""
import pytest

from g6.cli import setup
from r5_common import DOORS, crash_remove, run, seed, state, tree

BAD = {
    'nan': b'NaN',
    'infinity': b'Infinity',
    'minus-infinity': b'-Infinity',
    'block-comment': b'1 /*c*/',
    'line-comment': b'1 // c\n',
    'trailing-comma-array': b'[1,]',
    'trailing-comma-object': b'{"a":1,}',
    'single-quotes': b"'x'",
    'leading-zero': b'01',
    'plus-sign': b'+1',
    'bare-fraction': b'.5',
    'hex': b'0x1',
    'invalid-utf8': b'"\xff"',
    'control-char': b'"a\x01b"',
    'unterminated': b'"abc',
    'second-bom': None,
    'trailing-garbage': None,
}


def inject(data, name):
    if name == 'second-bom':
        return b'\xef\xbb\xbf\xef\xbb\xbf' + data
    if name == 'trailing-garbage':
        return data + b' {}'
    import re
    changed = re.sub(rb'"foreign"\s*:\s*1\.0', lambda _: b'"foreign":' + BAD[name], data)
    assert changed != data and BAD[name] in changed
    return changed


@pytest.mark.parametrize('door', DOORS)
@pytest.mark.parametrize('name', list(BAD))
def test_non_json_after_install_refuses_without_change(name, door):
    target = seed()
    ok, said = run('install')
    assert ok, said
    if door in ('recover', 'doctor'):
        crash_remove()
    target.write_bytes(inject(target.read_bytes(), name))
    before = tree(target.parent), tree(state())
    ok, said = run(door)
    assert not ok, said
    assert (tree(target.parent), tree(state())) == before, said
    assert 'G6_E_STATUSLINE_' in said, said


@pytest.mark.parametrize('name', list(BAD))
def test_non_json_before_install_refuses_without_change(name):
    target = seed(inject(b'{"statusLine":{"type":"command","command":"echo original"},"foreign":1.0}', name))
    before = tree(target.parent), tree(state())
    ok, said = run('install')
    assert not ok, said
    assert (tree(target.parent), tree(state())) == before, said


@pytest.mark.parametrize('door', DOORS)
def test_duplicate_foreign_keys_still_accepted_and_kept(door):
    target = seed(b'{"foreign":1,"statusLine":{"type":"command","command":"echo original"},"foreign":2}')
    ok, said = run('install')
    assert ok, said
    if door in ('recover', 'doctor'):
        crash_remove()
    ok, said = run(door)
    assert ok, said
    if door != 'install':
        assert target.read_bytes() == b'{"foreign":1,"statusLine":{"type":"command","command":"echo original"},"foreign":2}'
