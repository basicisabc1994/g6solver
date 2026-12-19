"""Reviewer-written probes. Run only through run_review.py REV, offline and isolated."""
import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from g6.cli import setup


def args(flags=()):
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    return parser.parse_args(flags)


def seed(extra=None):
    target = Path(os.environ['CLAUDE_CONFIG_DIR']) / 'settings.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    original = {'statusLine': {'type': 'command', 'command': 'echo original'}, 'theme': 'dark'}
    if extra:
        original.update(extra)
    target.write_bytes(json.dumps(original).encode())
    return target, original


def install():
    said = []
    setup.statusline(args(['--statusline']), lambda _: 'no', said.append)
    assert 'now wraps' in ' '.join(said), said


def doctor_check(monkeypatch):
    from g6.cli import doctor
    monkeypatch.setattr(doctor, '_isolation', lambda: doctor.Check('isolation', 'ok', 'fixture'))
    monkeypatch.setattr(doctor, '_confined_git', lambda: None)
    return next((c for c in doctor.run_checks() if c.name == 'status line'), None)


@pytest.mark.parametrize('operation', ['remove', 'setup', 'doctor'])
def test_absent_claude_directory_is_not_identity_failure(monkeypatch, tmp_path, operation):
    absent = tmp_path / 'never-configured-claude'
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(absent))
    said = []
    if operation == 'remove':
        code = setup.remove_statusline(said.append)
        assert code == 0, f'no Claude config or G6 install exists: code={code}; {said}'
    elif operation == 'setup':
        monkeypatch.setattr(setup, 'STEPS', ())
        code = setup.main(args(), ask=lambda _: 'no', say=said.append)
        assert code == 0, f'ordinary setup blocked by absent Claude directory: code={code}; {said}'
    else:
        check = doctor_check(monkeypatch)
        assert check is None or check.status == 'ok', f'no Claude install should need recovery: {check}'
    assert not absent.exists(), 'a no-op must not create a Claude directory'


@pytest.mark.parametrize('operation', ['remove', 'setup', 'doctor'])
def test_retired_other_config_does_not_poison_current_directory(monkeypatch, tmp_path, operation):
    target, _ = seed()
    install()
    # Keep all bytes and the installed directory, but retire its old pathname.
    target.parent.rename(tmp_path / 'retired-claude')
    other = tmp_path / 'independent-claude'
    other.mkdir()
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(other))
    second, original = seed()
    before = second.read_bytes()
    said = []
    if operation == 'remove':
        code = setup.remove_statusline(said.append)
        assert code == 0, f'unrelated stale evidence blocked a no-op: code={code}; {said}'
        assert second.read_bytes() == before
    elif operation == 'setup':
        setup.statusline(args(['--statusline']), lambda _: 'no', said.append)
        assert 'now wraps' in ' '.join(said), f'unrelated stale evidence blocks installation: {said}'
    else:
        check = doctor_check(monkeypatch)
        assert check is None or check.status == 'ok', f'unrelated stale evidence poisons doctor: {check}'


def test_renamed_directory_can_remove_using_unchanged_identity(monkeypatch, tmp_path):
    target, original = seed()
    install()
    old_record = setup._statusline_record(target)[0]
    moved = tmp_path / 'moved-claude'
    target.parent.rename(moved)
    target = moved / 'settings.json'
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(moved))
    # Repair 2 promises a filesystem identity namespace; base uses spelling.
    if hasattr(setup, '_statusline_begin'):
        assert setup._statusline_record(target)[0] == old_record
    said = []
    code = setup.remove_statusline(said.append)
    assert code == 0, f'unchanged directory identity cannot use its receipt: {said}'
    assert json.loads(target.read_bytes()) == original


@pytest.mark.parametrize('location', ['statusLine', 'unowned'])
@pytest.mark.parametrize('number', ['9007199254740992.1', '1e400'])
def test_valid_large_json_numbers_do_not_disappear(location, number):
    target, original = seed()
    if location == 'statusLine':
        original['statusLine']['padding'] = '__ORIGINAL_NUMBER__'
        initial = '9007199254740992.0' if number[0] == '9' else '1e399'
        target.write_bytes(json.dumps(original).replace('"__ORIGINAL_NUMBER__"', initial).encode())
    install()
    current = json.loads(target.read_bytes())
    if location == 'statusLine':
        current['statusLine']['padding'] = '__EXACT_NUMBER__'
    else:
        current['userNumber'] = '__EXACT_NUMBER__'
    payload = json.dumps(current).replace('"__EXACT_NUMBER__"', number).encode()
    # Both inputs are valid standard JSON; Decimal checks the actual user value.
    target.write_bytes(payload)
    said = []
    code = setup.remove_statusline(said.append)
    if location == 'statusLine':
        assert code == 2, f'a distinct valid JSON number was mistaken for the installed value: {said}'
        assert target.read_bytes() == payload
    else:
        assert code == 0, said
        restored = json.loads(target.read_bytes(), parse_float=Decimal,
                              parse_constant=lambda token: pytest.fail('non-JSON number emitted: ' + token))
        assert restored['userNumber'] == Decimal(number), 'removal changed an unowned JSON number'


@pytest.mark.parametrize('retarget', [False, True])
def test_replaced_directory_is_not_treated_as_legacy_spelling(monkeypatch, tmp_path, retarget):
    target, original = seed()
    install()
    record = setup._statusline_record(target)[0]
    backup, journal = setup._statusline_files(target)
    # Receipt-only is a supported durable state, not forged evidence.
    journal.unlink()
    installed = target.read_bytes()
    old_dir = tmp_path / 'old-identity'
    target.parent.rename(old_dir)
    target.parent.mkdir()
    target.write_bytes(installed if retarget else b'{"theme":"fresh config"}')
    before = target.read_bytes()
    said = []
    code = setup.remove_statusline(said.append)
    # A fresh identity cannot inherit ownership from the old identity's receipt.
    if retarget:
        assert code == 2, f'identity-keyed receipt migrated to a replacement directory: {said}'
        assert target.read_bytes() == before
        assert record.exists(), 'old directory receipt was consumed'
    else:
        assert code == 0, f'fresh directory with no G6 observer should be a no-op: {said}'
        assert target.read_bytes() == before


@pytest.mark.parametrize('variant', ['nested_order', 'unicode', 'integer'])
def test_equivalent_json_and_large_integer_control(variant):
    target, original = seed()
    original['statusLine']['nested'] = {'z': [1, {'a': '\u2603', 'b': 10**100}], 'a': False}
    target.write_bytes(json.dumps(original).encode())
    install()
    current = json.loads(target.read_bytes())
    current['statusLine'] = dict(reversed(list(current['statusLine'].items())))
    current['statusLine']['nested'] = dict(reversed(list(current['statusLine']['nested'].items())))
    current['userSaved'] = 10**200 if variant == 'integer' else '\u2603'
    target.write_bytes(json.dumps(current, ensure_ascii=variant != 'unicode').encode())
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes()) == {**original, 'userSaved': current['userSaved']}

