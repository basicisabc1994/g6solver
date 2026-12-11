"""Review 5 (d): M2 at each install crash cut, with and without hand restoration and another allowance save."""
import pytest

from r5_common import (ORIGINAL, allowance, crash_install, evidence, journal_state, run, seed)

LANDED = ['ready-landed', 'receipt-norecord', 'receipt-record']
UNLANDED = ['allowances', 'ready-unlanded']
OTHER = b'{"profiles":{"claude":"claude","codex":"someone-else"}}\n'
EXPECTED_STATE = {'ready-landed': 'ready', 'receipt-norecord': 'receipt', 'receipt-record': 'receipt',
                  'allowances': 'allowances', 'ready-unlanded': 'ready'}


def crashed(cut):
    target = seed()
    crash_install(cut)
    assert journal_state() == EXPECTED_STATE[cut]
    landed = target.read_bytes() != ORIGINAL
    assert landed == (cut in LANDED), cut
    return target


@pytest.mark.parametrize('door', ['recover', 'doctor', 'remove', 'install'])
@pytest.mark.parametrize('cut', LANDED + UNLANDED)
def test_crash_cut_without_hand_edit_ends_whole(cut, door):
    target = crashed(cut)
    after = allowance().read_bytes() if allowance().exists() else None
    ok, said = run(door)
    assert ok, said
    if cut in LANDED and door != 'remove':
        assert b'g6._allowance.statusline' in target.read_bytes()
        assert allowance().read_bytes() == after
        ok, said = run('remove')
        assert ok, said
    assert target.read_bytes() == ORIGINAL or door == 'install'
    if door == 'install':
        ok, said = run('remove')
        assert ok, said
        assert target.read_bytes() == ORIGINAL
    assert not evidence()


@pytest.mark.parametrize('door', ['recover', 'doctor', 'remove', 'install'])
@pytest.mark.parametrize('cut', LANDED)
def test_landed_install_hand_restored_with_another_save_is_final(cut, door):
    target = crashed(cut)
    target.write_bytes(ORIGINAL)
    allowance().write_bytes(OTHER)
    for attempt in range(2):
        ok, said = run(door)
        assert ok, (attempt, said)
    if door == 'install':
        ok, said = run('remove')
        assert ok, said
    assert target.read_bytes() == ORIGINAL
    assert allowance().read_bytes() == OTHER, 'another writer\'s allowance save was undone'
    assert not evidence()


@pytest.mark.parametrize('cut', LANDED)
def test_landed_install_hand_restored_keeps_its_allowance(cut):
    target = crashed(cut)
    after = allowance().read_bytes()
    target.write_bytes(ORIGINAL)
    ok, said = run('recover')
    assert ok, said
    assert not evidence()
    assert allowance().read_bytes() == after, 'a completed install was rolled back'
