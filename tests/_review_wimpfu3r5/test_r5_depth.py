"""Review 5 (c): M1 at the real parser bound. Whatever install accepts stays manageable at every later door."""
import pytest

from r5_common import deep, evidence, parser_limit, run, seed, state, tree

LIMIT = parser_limit()


def owned(total):
    # Total nesting depth of the document is `total` (settings object 1, statusLine 2, extra 3...).
    return (b'{"statusLine":{"type":"command","command":"echo original","extra":' + deep(total - 2)
            + b'},"foreign":1.0}')


def foreign(total):
    return (b'{"statusLine":{"type":"command","command":"echo original"},"foreign":' + deep(total - 1) + b'}')


@pytest.mark.parametrize('door', ['doctor', 'recover', 'remove', 'install', 'hand-restore'])
@pytest.mark.parametrize('delta', [-40, -3, -2, -1, 0, 1])
@pytest.mark.parametrize('where', ['owned', 'foreign'])
def test_install_accepted_depth_stays_manageable(where, delta, door):
    total = LIMIT + delta
    data = (owned if where == 'owned' else foreign)(total)
    target = seed(data)
    ok, said = run('install')
    if not ok:
        # Beyond the bound: install refuses up front and names the depth; every door says the same.
        assert 'depth %d' % total in said, said
        assert target.read_bytes() == data
        assert not evidence()
        if door != 'hand-restore':
            ok, said = run(door)
            assert 'UNMANAGED: unmanaged' not in said and 'not managed by G6' not in said, said
        return
    assert target.read_bytes() != data
    if door == 'hand-restore':
        target.write_bytes(data)
        for again in ('doctor', 'recover', 'remove'):
            ok, said = run(again)
            assert ok, (again, said)
        assert not evidence()
        assert target.read_bytes() == data
        return
    ok, said = run(door)
    assert ok, (door, said)
    ok, said = run('remove')
    assert ok, said
    assert target.read_bytes() == data
    assert not evidence()
    ok, said = run('doctor')
    assert ok, said


@pytest.mark.parametrize('where', ['owned', 'foreign'])
def test_matrix_exercises_both_branches(where):
    # Guard: near the bound install must accept, beyond it install must refuse, or the matrix proves nothing.
    seed((owned if where == 'owned' else foreign)(LIMIT - 3))
    ok, said = run('install')
    assert ok, said
    run('remove')
    seed((owned if where == 'owned' else foreign)(LIMIT + 1))
    ok, said = run('install')
    assert not ok and 'depth %d' % (LIMIT + 1) in said, said
