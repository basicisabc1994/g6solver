"""Crash boundaries of the single-record completion protocol, without host programs."""
import json
import os
from pathlib import Path
import uuid

import pytest

from g6.harness import completion_loop as loop
from g6.harness import completion_defaults as defaults


class Death(BaseException):
    pass


@pytest.fixture
def run(monkeypatch):
    path = Path(__file__).resolve().parents[2] / '.build' / 'tmp' / ('finish-' + uuid.uuid4().hex)
    path.mkdir(parents=True)
    binding = loop._task_binding(path, 'task', 'base')
    monkeypatch.setattr(loop, '_patch_now', lambda *args: 'patch')
    monkeypatch.setattr(loop, '_unconfined_again', lambda *args: False)
    monkeypatch.setattr(defaults, 'blocking_enabled', lambda: True)
    return path, {'task_binding': binding}


def advance(run, task='task', answered=True):
    path, _ = run
    return loop._advance(path, task, 'base', path, None, None, '', answered, '')


def test_finish_is_one_checked_record_before_projection(run, monkeypatch):
    path, state = run
    save = loop._save
    def cut(*args, **kwargs):
        raise Death
    with monkeypatch.context() as crash:
        crash.setattr(loop, '_save', cut)
        with pytest.raises(Death):
            loop._finish(path, state, 'paid report', patch='patch', ending='untested')
    record = json.loads((path / 'finish.json').read_bytes())
    assert record['sha256'] and record['payload']['completion']['report'] == 'paid report'
    assert not (path / 'pending_finish.json').exists()
    assert not (path / 'finish.sha256').exists()
    got = advance(run)
    assert got.text == 'paid report'
    assert advance(run).note == loop.ALREADY_ENDED
    assert save


def test_record_replace_death_replays_without_state(run, monkeypatch):
    path, state = run
    replace = os.replace
    def cut(src, dst):
        replace(src, dst)
        if Path(dst) == path / 'finish.json':
            raise Death
    with monkeypatch.context() as crash:
        crash.setattr(os, 'replace', cut)
        with pytest.raises(Death):
            loop._finish(path, state, 'paid report', patch='patch')
    assert advance(run).text == 'paid report'


def test_recovered_changed_reply_keeps_saved_code(run, monkeypatch):
    path, state = run
    with monkeypatch.context() as crash:
        crash.setattr(loop, '_save', lambda *a, **k: (_ for _ in ()).throw(Death()))
        with pytest.raises(Death):
            loop._finish(path, state, 'paid report', patch='patch', code='', ending='untested')
    monkeypatch.setattr(loop, '_patch_now', lambda *args: 'edited')
    got = advance(run)
    assert got.note == loop.CHANGED and got.code == ''
    assert got.code == loop._load(path)['code']


def test_wrong_binding_does_not_deliver(run, monkeypatch):
    path, state = run
    with monkeypatch.context() as crash:
        crash.setattr(loop, '_save', lambda *a, **k: (_ for _ in ()).throw(Death()))
        with pytest.raises(Death):
            loop._finish(path, state, 'private report', patch='patch')
    got = advance(run, task='other')
    assert got.note == loop.CHANGED and 'private report' not in got.text


@pytest.mark.parametrize('name', ['report.md', 'state.json.new', 'state.sha256.new', 'finish.json'])
def test_alias_is_replaced_without_writing_through(run, name):
    path, state = run
    other = path.parent / ('other-' + uuid.uuid4().hex)
    other.write_bytes(b'private')
    alias = path / name
    os.link(other, alias)
    try:
        loop._finish(path, state, 'paid report', patch='patch')
        assert other.read_bytes() == b'private'
    finally:
        alias.unlink(missing_ok=True)
        other.unlink()


def test_publication_identity_mismatch_keeps_retry(run, monkeypatch):
    path, state = run
    state[loop.UNCONFINED_READ] = 'patch'
    loop._save(path, state)
    before = loop._load(path)
    candidate = dict(state)
    candidate.pop(loop.UNCONFINED_READ)
    identity = {'patch': 'patch'}
    monkeypatch.setattr(loop, '_patch_now', lambda *args: identity['patch'])
    fsync = os.fsync

    def edit_while_preparing_record(fd):
        fsync(fd)
        identity['patch'] = 'edited'

    monkeypatch.setattr(os, 'fsync', edit_while_preparing_record)
    got = loop._finish(path, candidate, 'old patch report', patch='patch')
    assert got.note == loop.CHANGED and got.code == loop.NO_CLEAN_REVIEW
    assert loop._load(path)[loop.UNCONFINED_READ] == before[loop.UNCONFINED_READ]


def test_repair_record_never_resurrects_done_and_mcp_retry_replays(run):
    path, state = run
    state['final_assessment'] = {'completion': {'defects_reproduced': {
        'stated_and_repository_checks': [{'code': 'check_failed', 'check': 'test_value',
                                        'reproduction': {'command': 'pytest test_value.py'}}]}}}
    loop._finish(path, state, 'defect report', patch='patch')
    first = advance(run, answered=False)
    assert first.action == loop.CONTINUE
    assert not loop._load(path).get('done')
    second = advance(run, answered=False)
    assert second == first
    assert loop._load(path)['check_repairs'] == 1


def test_tampered_record_fails_closed(run):
    path, state = run
    loop._finish(path, state, 'private report', patch='patch')
    record = json.loads((path / 'finish.json').read_bytes())
    record['payload']['completion']['report'] = 'forged report'
    (path / 'finish.json').write_text(json.dumps(record), encoding='utf-8')
    assert loop.read_report(path, loop._load(path)) != 'forged report'


def test_ended_reply_keeps_blocking_off_behavior(run, monkeypatch):
    path, state = run
    monkeypatch.setattr(defaults, 'blocking_enabled', lambda: False)
    loop._finish(path, state, 'report', code=loop.NO_CLEAN_REVIEW, patch='patch')
    assert advance(run).code == ''
    assert advance(run).code == ''


def test_publication_mismatch_keeps_its_code_and_never_applies_old_policy(run, monkeypatch):
    path, state = run
    state.update(done=True, reviewed_unconfined='patch', code=loop.NO_CLEAN_REVIEW, ending='untested',
                 final_assessment={'completion': {'defects_reproduced': {'stated_and_repository_checks': [
                     {'code': 'check_failed', 'check': 'test_value',
                      'reproduction': {'command': 'pytest test_value.py'}}]}}})
    loop._save(path, state)
    candidate = dict(state)
    candidate.pop(loop.UNCONFINED_READ)
    monkeypatch.setattr(loop, '_patch_now', lambda *args: 'edited')
    loop._finish(path, candidate, 'earlier report', patch='patch')
    first = advance(run)
    assert first.note == loop.CHANGED and first.code == loop._load(path)['code']
    assert advance(run).action == loop.STOP
