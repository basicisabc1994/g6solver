"""Review 4 (N1): hand restoration as the final decision at the boundaries, crash cuts and concurrent runs."""
import json
import os
import subprocess
import sys

import pytest

from g6.cli import setup
from r4_common import ORIGINAL, allowance, child, install, run, seed, state, tree

PRIOR_ALLOWANCE = b'{ "profiles": {"other": "keep"}, "n": -0 }\n'
USER_ALLOWANCE = b'{ "profiles": {"other": "keep", "claude": "claude"}, "n": -0, "saved_by": "another writer" }\n'
DOORS = ['recover', 'doctor', 'remove', 'install']

INSTALL_CRASH = r'''
import json, os
from pathlib import Path
from g6.cli import setup
from r4_common import install
target = setup._claude_settings()
record, _ = setup._statusline_record(target)
_, journal = setup._statusline_files(target)
name, _, wanted = os.environ['R4_CUT'].partition(':')
ordinary = os.replace
def replace(source, destination):
    hit = (Path(destination) == journal and name == 'journal'
           and json.loads(Path(source).read_bytes())['state'] == wanted) or (name == 'record' and Path(destination) == record)
    result = ordinary(source, destination)
    if hit:
        os._exit(77)
    return result
os.replace = replace
install()
raise SystemExit(78)
'''

RETIRE_CRASH = r'''
import json, os
from pathlib import Path
from g6.cli import setup
target = setup._claude_settings()
_, journal = setup._statusline_files(target)
wanted = os.environ['R4_CUT']
ordinary = os.replace
def replace(source, destination):
    hit = Path(destination) == journal and json.loads(Path(source).read_bytes())['state'] == wanted
    result = ordinary(source, destination)
    if hit:
        os._exit(77)
    return result
os.replace = replace
setup.recover_statusline(print)
raise SystemExit(78)
'''


def evidence(target):
    record, _ = setup._statusline_record(target)
    backup, journal = setup._statusline_files(target)
    return {'receipt': record.exists(), 'backup': backup.exists(), 'journal': journal.exists()}


def prepared():
    target = seed()
    allowance().parent.mkdir(parents=True, exist_ok=True)
    allowance().write_bytes(PRIOR_ALLOWANCE)
    return target


@pytest.mark.parametrize('door', DOORS)
@pytest.mark.parametrize('cut', ['journal:receipt', 'record'])
def test_landed_install_restored_by_hand_with_another_allowance_save_is_a_final_decision(cut, door):
    """The install's owned settings change landed (journal 'receipt'; recovery would roll it forward),
    then the process died. The person puts the original statusLine back by hand and another writer
    saves the shared allowance file. N1: no refusal loop, no undoing of that save, evidence retired."""
    target = prepared()
    result = child(INSTALL_CRASH, env={'R4_CUT': cut})
    assert result.returncode == 77, result.stderr.decode(errors='replace')[-1500:]
    assert target.read_bytes() != ORIGINAL, 'precondition: the owned settings change landed'
    target.write_bytes(ORIGINAL)
    allowance().write_bytes(USER_ALLOWANCE)
    first = run(door)
    second = run(door)
    assert allowance().read_bytes() == USER_ALLOWANCE, "another writer's allowance save was undone"
    assert first[0] and second[0], 'refusal loop: ' + first[1] + ' || ' + second[1]
    assert target.read_bytes() == ORIGINAL or door == 'install'
    if door != 'install':
        assert not any(evidence(target).values()), evidence(target)


def completed():
    target = prepared()
    text = install()
    assert 'now wraps' in text, text
    return target


@pytest.mark.parametrize('door', DOORS)
def test_close_but_not_original_statusline_refuses_without_a_mix(door):
    """An extra key inside the hand-edited statusLine is not the original: refuse, keep every record."""
    target = completed()
    target.write_bytes(b'{"statusLine":{"type":"command","command":"echo original","padding":0},"foreign":1.0}')
    edited = target.read_bytes()
    before = tree(state())
    ok, diagnostic = run(door)
    assert not ok, diagnostic
    assert 'G6_E_STATUSLINE_CHANGED' in diagnostic, diagnostic
    assert target.read_bytes() == edited
    assert evidence(target) == {'receipt': True, 'backup': True, 'journal': True}
    assert tree(state()) == before


@pytest.mark.parametrize('door', ['recover', 'doctor', 'remove'])
def test_original_restored_with_other_layout_and_key_order_retires(door):
    target = completed()
    allowance().write_bytes(USER_ALLOWANCE)
    restored = b'{\n "foreign" : 1.0 ,\n "statusLine" : { "command" : "echo original" , "type" : "command" }\n}'
    target.write_bytes(restored)
    ok, diagnostic = run(door)
    assert ok, diagnostic
    assert target.read_bytes() == restored
    assert allowance().read_bytes() == USER_ALLOWANCE
    assert not any(evidence(target).values()), evidence(target)


@pytest.mark.parametrize('door', ['recover', 'doctor', 'remove'])
@pytest.mark.parametrize('cut', ['remove_receipt', 'remove_backup', 'remove_journal'])
def test_crash_at_each_retirement_intent_then_allowance_save_resumes_whole(cut, door):
    target = completed()
    target.write_bytes(ORIGINAL)
    result = child(RETIRE_CRASH, env={'R4_CUT': cut})
    assert result.returncode == 77, result.stdout.decode(errors='replace')[-800:]
    allowance().write_bytes(USER_ALLOWANCE)
    for attempt in range(2):
        ok, diagnostic = run(door)
        assert ok, 'attempt %d: %s' % (attempt, diagnostic)
    assert target.read_bytes() == ORIGINAL
    assert allowance().read_bytes() == USER_ALLOWANCE
    assert not any(evidence(target).values()), evidence(target)


def test_concurrent_recoveries_of_a_hand_restored_install_end_whole():
    target = completed()
    target.write_bytes(ORIGINAL)
    allowance().write_bytes(USER_ALLOWANCE)
    code = 'from g6.cli import setup; import sys; sys.exit(0 if setup.recover_statusline(print) else 3)'
    processes = [subprocess.Popen([sys.executable, '-X', 'utf8', '-B', '-c', code], env=dict(os.environ),
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(3)]
    outputs = [p.communicate(timeout=60) for p in processes]
    texts = [o[0].decode(errors='replace') + o[1].decode(errors='replace') for o in outputs]
    for process, text in zip(processes, texts):
        assert process.returncode == 0 or 'BUSY' in text, text[-800:]
    ok, diagnostic = run('recover')
    assert ok, diagnostic
    assert target.read_bytes() == ORIGINAL
    assert allowance().read_bytes() == USER_ALLOWANCE
    assert not any(evidence(target).values()), evidence(target)
