"""Review 4 (N2): deep values inside and outside the owned statusLine, the real parser bound, exact depth naming."""
import json

import pytest

from g6.cli import setup
from r4_common import ORIGINAL, install, run, seed, state, strict, tree

DOORS = ['install', 'remove', 'recover', 'doctor']


def deep(depth):
    return b'{"a":' * depth + b'1' + b'}' * depth


def mixed(depth):
    """Alternating objects and arrays, with bracket-bearing strings and escapes on the way down."""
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
    """Independent character scanner (not a regex) for the nesting depth of valid JSON bytes."""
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


def parser_limit():
    """Largest depth the standard parser accepts here (setup uses the same C scanner)."""
    low, high = 100, 100000
    while low + 1 < high:
        middle = (low + high) // 2
        try:
            json.loads(deep(middle), object_pairs_hook=dict)
            low = middle
        except RecursionError:
            high = middle
    return low


def minified(data):
    """Whitespace outside strings removed; every token kept verbatim."""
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


def owned_deep(depth):
    return (b'{"statusLine":{"type":"command","command":"echo original","extra":' + deep(depth)
            + b'},"foreign":1.0}')


@pytest.mark.parametrize('door', ['doctor', 'recover', 'remove', 'install'])
@pytest.mark.parametrize('depth', [400, 600])
def test_deep_value_inside_owned_statusline_installs_and_never_blocks_later_doors(door, depth):
    """A person's statusLine with a nested extra key 400/600 deep (far below the parser bound).

    G6 accepts and installs it; every later door must still work on G6's own installation (or,
    if this were refused at all, only with the nesting depth named and only beyond the parser bound)."""
    original = owned_deep(depth)
    target = seed(original)
    text = install()
    assert 'now wraps' in text, text
    installed = target.read_bytes()
    try:
        ok, diagnostic = run(door)
    except RecursionError:
        pytest.fail('uncaught RecursionError at the %s door' % door)
    assert ok, ('%s door blocked by an owned value nested %d deep (parser bound is about %d): %s'
                % (door, depth, parser_limit(), diagnostic))
    if door == 'remove':
        assert strict(target.read_bytes())['statusLine'] == strict(original)['statusLine']
    else:
        assert target.read_bytes() == installed


@pytest.mark.parametrize('door', ['doctor', 'remove', 'install'])
@pytest.mark.parametrize('depth', [400, 600])
def test_completed_install_with_deep_owned_original_restored_by_hand_retires(door, depth):
    """N1 x N2: the person puts back their (deep) original statusLine by hand; this is the final decision."""
    original = owned_deep(depth)
    target = seed(original)
    assert 'now wraps' in install()
    record, _ = setup._statusline_record(target)
    backup, journal = setup._statusline_files(target)
    target.write_bytes(original)
    ok, diagnostic = run(door)
    assert ok, 'hand restoration of a deep original refused at %s: %s' % (door, diagnostic)
    assert target.read_bytes() == original or door == 'install'
    if door != 'install':
        assert not record.exists() and not backup.exists() and not journal.exists()


@pytest.mark.parametrize('door', DOORS)
@pytest.mark.parametrize('margin', ['1000', 'limit-150'])
def test_deep_mixed_foreign_value_within_parser_bound_is_kept_verbatim(door, margin):
    limit = parser_limit()
    depth = 1000 if margin == '1000' else limit - 150
    assert depth < limit - 100, (depth, limit)
    nested = b'"foreign":' + mixed(depth)
    if door == 'install':
        target = seed(ORIGINAL.replace(b'"foreign":1.0', nested))
    else:
        target = seed()
        assert 'now wraps' in install()
        import re
        target.write_bytes(re.sub(rb'"foreign"\s*:\s*1\.0', lambda _: nested, target.read_bytes()))
        assert nested in target.read_bytes(), 'injection did not happen'
    try:
        ok, diagnostic = run(door)
    except RecursionError:
        pytest.fail('uncaught RecursionError at %s for depth %d' % (door, depth))
    assert ok, 'depth %d (parser bound %d) blocked %s: %s' % (depth, limit, door, diagnostic)
    text = minified(target.read_bytes())
    assert minified(nested) in text, 'foreign tokens were not kept verbatim'
    json.loads(target.read_bytes(), parse_constant=lambda c: pytest.fail('non-strict ' + c))


def test_allowance_file_beyond_parser_bound_names_that_file_not_the_statusline_step():
    """The deep file is G6's allowance settings, not settings.json: the manual step must point there."""
    target = seed()
    allowance = state() / 'allowances' / 'settings.json'
    allowance.parent.mkdir(parents=True, exist_ok=True)
    allowance.write_bytes(b'{"profiles":{},"x":' + deep(parser_limit() + 200) + b'}')
    ok, diagnostic = run('install')
    assert not ok and 'nesting depth' in diagnostic, diagnostic[:300]
    assert 'Edit statusLine in' not in diagnostic, ('the step sends the person to settings.json statusLine; the '
                                                   'deep file is the allowance file: ' + diagnostic[:400])
    assert target.read_bytes() == ORIGINAL


@pytest.mark.parametrize('door', DOORS)
def test_beyond_parser_bound_refusal_names_the_exact_depth_and_keeps_state(door):
    limit = parser_limit()
    nested = b'"s":"[[{{\\"]]\\\\","foreign":' + mixed(limit + 200)
    if door == 'install':
        target = seed(ORIGINAL.replace(b'"foreign":1.0', nested))
    else:
        target = seed()
        assert 'now wraps' in install()
        import re
        target.write_bytes(re.sub(rb'"foreign"\s*:\s*1\.0', lambda _: nested, target.read_bytes()))
        assert nested in target.read_bytes(), 'injection did not happen'
    before = (tree(state()), target.read_bytes())
    try:
        ok, diagnostic = run(door)
    except RecursionError:
        pytest.fail('uncaught RecursionError at %s' % door)
    assert not ok, diagnostic
    expected = true_depth(target.read_bytes())
    assert 'G6_E_STATUSLINE_' in diagnostic, diagnostic
    assert 'nesting depth %d ' % expected in diagnostic, (expected, diagnostic[:400])
    assert 'settings changed since read' not in diagnostic, diagnostic
    assert (tree(state()), target.read_bytes()) == before
