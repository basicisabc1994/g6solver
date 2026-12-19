"""Review 4's two deep-foreign probes with only their injection step re-anchored on the on-disk bytes.

At head, `installed.replace(b'"foreign": 1.0', nested)` injects nothing (the splice keeps `"foreign":1.0`),
so review 4's nodes fail vacuously. This copy injects whitespace-tolerantly and guards the injection;
every later assert is review 4's own.
"""
import json
import re

import pytest

from r5_common import ORIGINAL, DOORS, install, parser_limit, run, seed, state, tree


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


def true_depth(data):
    depth = maximum = 0
    inside = escaped = False
    for char in data.decode('utf-8'):
        if inside:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                inside = False
        elif char == '"':
            inside = True
        elif char in '{[':
            depth += 1
            maximum = max(maximum, depth)
        elif char in '}]':
            depth -= 1
    return maximum


def minified(data):
    out, inside, escaped = [], False, False
    for char in data.decode('utf-8'):
        if inside:
            out.append(char)
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                inside = False
        elif char == '"':
            inside = True
            out.append(char)
        elif not char.isspace():
            out.append(char)
    return ''.join(out)


def inject(target, nested):
    data = re.sub(rb'"foreign"\s*:\s*1\.0', lambda _: nested, target.read_bytes())
    target.write_bytes(data)
    assert nested in target.read_bytes(), 'injection did not happen'


@pytest.mark.parametrize('door', DOORS)
@pytest.mark.parametrize('margin', ['1000', 'limit-150'])
def test_deep_mixed_foreign_value_within_parser_bound_is_kept_verbatim(door, margin):
    limit = parser_limit()
    depth = 1000 if margin == '1000' else limit - 150
    nested = b'"foreign":' + mixed(depth)
    if door == 'install':
        target = seed(ORIGINAL.replace(b'"foreign":1.0', nested))
    else:
        target = seed()
        assert 'now wraps' in install()
        inject(target, nested)
    ok, diagnostic = run(door)
    assert ok, 'depth %d (parser bound %d) blocked %s: %s' % (depth, limit, door, diagnostic)
    assert minified(nested) in minified(target.read_bytes()), 'foreign tokens were not kept verbatim'
    if door != 'install':
        assert nested in target.read_bytes(), 'foreign bytes were not kept byte-exact'
    json.loads(target.read_bytes(), parse_constant=lambda c: pytest.fail('non-strict ' + c))


@pytest.mark.parametrize('door', DOORS)
def test_beyond_parser_bound_refusal_names_the_exact_depth_and_keeps_state(door):
    limit = parser_limit()
    nested = b'"s":"[[{{\\"]]\\\\","foreign":' + mixed(limit + 200)
    if door == 'install':
        target = seed(ORIGINAL.replace(b'"foreign":1.0', nested))
    else:
        target = seed()
        assert 'now wraps' in install()
        inject(target, nested)
    before = (tree(state()), target.read_bytes())
    ok, diagnostic = run(door)
    assert not ok, diagnostic
    expected = true_depth(target.read_bytes())
    assert 'G6_E_STATUSLINE_' in diagnostic, diagnostic
    assert 'nesting depth %d ' % expected in diagnostic, (expected, diagnostic[:400])
    assert 'settings changed since read' not in diagnostic, diagnostic
    assert (tree(state()), target.read_bytes()) == before
