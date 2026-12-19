"""Review 5 (a): the owned edit is spliced at exactly the owned span, at every door, in every layout.

Each layout marks the owned command token with @OWNED@. Decoys with the same command text sit in
earlier duplicate statusLine pairs, nested foreign objects and strings, so a splice at the wrong
span cannot pass. Expected bytes are computed from the template, never from G6's own encoder.
"""
import json

import pytest

from g6.cli import setup
from r5_common import crash_remove, run, seed, state, strict, tree

OWNED = b'"echo original"'


def mixed(depth):
    opening, closing = [], []
    for level in range(depth):
        if level % 2:
            opening.append(b'["[{\\"]}", ')
            closing.append(b']')
        else:
            opening.append(b'{"k\\\\": -0.0e-0, "a":')
            closing.append(b'}')
    return b''.join(opening) + b'1E+400' + b''.join(reversed(closing))


LAYOUTS = {
    'compact': b'{"statusLine":{"type":"command","command":@OWNED@},"foreign":1.0}',
    'pretty-crlf': (b'{\r\n  "statusLine": {\r\n    "type": "command",\r\n    "command": @OWNED@\r\n  },\r\n'
                    b'  "foreign": 1.0\r\n}\r\n'),
    'bom-tabs': (b'\xef\xbb\xbf{\n\t"foreign" :\t[1.0 , {"a":"b"}],\n\t"statusLine"\t:\t'
                 b'{ "command" : @OWNED@ , "type":"command" }\n}'),
    'dup-statusline': (b'{"statusLine":{"type":"command","command":"echo original"}, "foreign":1.0,'
                       b' "statusLine" : {"type":"command","command":@OWNED@,"padding":-0.0e-0}}'),
    'dup-command': b'{"statusLine":{"type":"command","command":"echo original","command":@OWNED@},"x":1}',
    'escaped-key': (b'{"statusLine\\u0000":{"type":"command","command":"echo original"},'
                    b'"st\\u0061tusLine":{"type":"command","c\\u006fmmand":@OWNED@},"z":"\\ud800"}'),
    'nested-and-string': (b'{"foreign":{"statusLine":{"type":"command","command":"echo original"}},'
                          b'"note":"\\"statusLine\\":{\\"command\\":\\"echo original\\"}}",'
                          b'"statusLine":{"type":"command","command":@OWNED@},'
                          b'"tail":[{"statusLine":"echo original"}]}'),
    'escapes-unicode': (b'{"a\\\\":"x\\\\\\"}{[,:","statusLine":{"type":"command","command":@OWNED@,'
                        b'"meta":{"command":"echo original"}},"\xc3\xa9":"\xe2\x80\xa8","n":1E+400}'),
    'whitespace-empty': (b'  \n{"e":{},"f":[],"statusLine":{"command":@OWNED@,"type":"command"}  }  \n\n'),
    'owned-first-member': b'{"statusLine":{"command":@OWNED@,"type":"command"},"a":[],"b":{}}',
    'literals-adjacent': (b'{"":null,"t":true,"f":false,"z":[-0.0e-0],"statusLine"' + b"\r\n" + b' :{"type":"command",'
                          b'"command":@OWNED@,"q":"echo \\"x\\""},"n":null}'),
    'null-dup-first': b'{"statusLine":null,"k":{"":""},"statusLine":{"type":"command","command":@OWNED@}}',
    'long': (b'{"big":"' + b'\\\\x' * 400000 + b'","arr":[' + b','.join(b'%d.0' % i for i in range(40000))
             + b'],"statusLine":{"type":"command","command":@OWNED@}}'),
    'deep-foreign': (b'{"deep":' + mixed(1000) + b',"statusLine":{"type":"command","command":@OWNED@},'
                     b'"after":' + mixed(50) + b'}'),
}


def original(name):
    return LAYOUTS[name].replace(b'@OWNED@', OWNED)


def edited(data):
    """A foreign edit made after install: a new first member, layout independent."""
    start = 3 if data.startswith(b'\xef\xbb\xbf') else 0
    index = data.index(b'{', start)
    return data[:index] + b'{"added" : 2,' + data[index + 1:]


def assert_installed(name, data, template=None):
    prefix, suffix = (template or LAYOUTS[name]).split(b'@OWNED@')
    assert data.startswith(prefix), 'bytes before the owned command changed'
    assert data.endswith(suffix), 'bytes after the owned command changed'
    middle = data[len(prefix):len(data) - len(suffix)]
    command = json.loads(middle)
    assert 'g6._allowance.statusline' in command
    return middle


@pytest.mark.parametrize('name', list(LAYOUTS))
def test_install_then_remove_is_byte_exact(name):
    target = seed(original(name))
    ok, said = run('install')
    assert ok, said
    assert_installed(name, target.read_bytes())
    ok, said = run('doctor')
    assert ok, said
    ok, said = run('remove')
    assert ok, said
    assert target.read_bytes() == original(name)


@pytest.mark.parametrize('door', ['remove', 'recover', 'doctor', 'install'])
@pytest.mark.parametrize('name', list(LAYOUTS))
def test_removal_after_foreign_edit_restores_only_owned_bytes(name, door):
    target = seed(original(name))
    ok, said = run('install')
    assert ok, said
    installed = target.read_bytes()
    if door != 'remove':
        crash_remove()
        assert target.read_bytes() == installed, 'crash child changed settings'
    target.write_bytes(edited(installed))
    assert b'"added"' in target.read_bytes()
    ok, said = run(door)
    assert ok, said
    if door == 'install':
        # The install door recovers first (finishing the removal), then installs again.
        assert_installed(name, target.read_bytes(), edited(LAYOUTS[name]))
        ok, said = run('remove')
        assert ok, said
    assert target.read_bytes() == edited(original(name))
    strict(target.read_bytes().decode('utf-8-sig'))


@pytest.mark.parametrize('name', list(LAYOUTS))
def test_rollback_after_landed_change_and_foreign_edit_restores_only_owned_bytes(name, monkeypatch):
    target = seed(original(name))
    record, _ = setup._statusline_record(target)
    ordinary = setup._write_json

    def failing(path, value):
        if path == record:
            # Another writer edits a foreign key after the owned change landed, then the receipt write fails.
            target.write_bytes(edited(target.read_bytes()))
            raise OSError(28, 'no space')
        return ordinary(path, value)
    monkeypatch.setattr(setup, '_write_json', failing)
    said = run('install')[1]
    monkeypatch.setattr(setup, '_write_json', ordinary)
    assert 'nothing was installed' in said, said
    assert target.read_bytes() == edited(original(name)), said
    assert not (state() / 'setup' / 'statusline').exists() or not [
        p for p in (state() / 'setup' / 'statusline').iterdir() if p.name.endswith(('.journal.json', '.backup.json'))]


@pytest.mark.parametrize('name', ['compact', 'pretty-crlf', 'dup-statusline', 'escaped-key'])
def test_owned_command_spelled_with_escapes_round_trips(name):
    spelled = b'"echo \\u006friginal"'
    data = LAYOUTS[name].replace(b'@OWNED@', spelled)
    target = seed(data)
    ok, said = run('install')
    assert ok, said
    ok, said = run('remove')
    assert ok, said
    assert target.read_bytes() == data
