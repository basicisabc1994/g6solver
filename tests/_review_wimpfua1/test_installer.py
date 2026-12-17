"""Adversarial installer review; load g6 only from run_review.py's named archive."""
import argparse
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


def seed():
    target = Path(os.environ['CLAUDE_CONFIG_DIR']) / 'settings.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    original = {'statusLine': {'type': 'command', 'command': 'echo original'}, 'theme': 'dark'}
    target.write_bytes(json.dumps(original).encode())
    return target, original


def install():
    said = []
    setup.statusline(args(['--statusline']), lambda _: 'no', said.append)
    return said


def doctor_check(monkeypatch):
    from g6.cli import doctor
    monkeypatch.setattr(doctor, '_isolation', lambda: doctor.Check('isolation', 'ok', 'fixture'))
    monkeypatch.setattr(doctor, '_confined_git', lambda: None)
    checks = doctor.run_checks()
    return next((c for c in checks if c.name == 'status line'), None)


def legacy(target, original):
    from g6._allowance.statusline import preview
    wrapped = preview(original, python=sys.executable, profile='claude', shell='sh', invocation_shell='sh')
    target.write_bytes(wrapped['settings_line'].encode())
    path = Path(os.environ['G6_HOME']) / 'setup/statusline.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps({'settings': str(target.resolve()), 'original': original['statusLine'],
                                'installed': json.loads(wrapped['settings_line'])['statusLine']}).encode())
    return path


def test_other_config_removal_ignores_global_legacy_receipt(monkeypatch, tmp_path):
    target, original = seed()
    receipt = legacy(target, original)
    before = target.read_bytes(), receipt.read_bytes()
    elsewhere = tmp_path / 'other-claude'
    elsewhere.mkdir()
    other = elsewhere / 'settings.json'
    other.write_bytes(b'{"theme": "light"}\n')
    other_before = other.read_bytes(), other.stat().st_mtime_ns
    with monkeypatch.context() as patch:
        patch.setenv('CLAUDE_CONFIG_DIR', str(elsewhere))
        said = []
        code = setup.remove_statusline(said.append)
        assert code == 0, f'empty independent config refused: code={code}; {said}'
        assert 'no G6 observer is installed' in ' '.join(said)
        assert (other.read_bytes(), other.stat().st_mtime_ns) == other_before
    assert (target.read_bytes(), receipt.read_bytes()) == before
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes()) == original


def test_doctor_warns_about_wrapper_without_any_receipt(monkeypatch):
    target, original = seed()
    receipt = legacy(target, original)
    receipt.unlink()
    before = target.read_bytes()
    said = []
    removal = setup.remove_statusline(said.append)
    check = doctor_check(monkeypatch)
    assert check is not None and check.status == 'warn', f'unknown live wrapper reported healthy: {check}; remove={removal}, {said}'
    assert removal == 2
    assert 'G6_E_STATUSLINE_CHANGED' in ' '.join(said)
    assert 'G6_E_STATUSLINE_CHANGED' in check.detail
    # restated (lead ruling, path privacy)
    assert check.fix == 'Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand.'
    assert target.read_bytes() == before


@pytest.mark.skipif(os.name != 'nt', reason='Windows extended-length path alias')
def test_extended_length_spelling_uses_same_receipt(monkeypatch):
    target, original = seed()
    install()
    alternate = Path('\\\\?\\' + str(target.parent.resolve()))
    assert os.path.samefile(alternate / 'settings.json', target)
    before = target.read_bytes()
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(alternate))
    said = []
    code = setup.remove_statusline(said.append)
    assert code == 0, f'same file has another receipt key: code={code}; {said}'
    assert target.read_bytes() != before
    assert json.loads(target.read_bytes()) == original


@pytest.mark.skipif(os.name != 'nt', reason='Windows extended-length path alias')
def test_extended_length_alias_cannot_install_through_live_lock(monkeypatch):
    if not hasattr(setup, '_statusline_begin'):
        pytest.skip('baseline has no installer lock')
    from g6.cli._statusline_lock import settings_lock
    target, original = seed()
    alternate = Path('\\\\?\\' + str(target.parent.resolve()))
    assert os.path.samefile(alternate / 'settings.json', target)
    before = target.read_bytes()
    code = '''import argparse
from g6.cli import setup
p = argparse.ArgumentParser()
setup.add_arguments(p)
setup.statusline(p.parse_args(['--statusline']), lambda _: 'no', print)
'''
    with settings_lock(target):
        child = subprocess.run([sys.executable, '-c', code],
                               env={**os.environ, 'CLAUDE_CONFIG_DIR': str(alternate)},
                               capture_output=True, text=True, timeout=30)
        assert child.returncode == 0, child.stdout + child.stderr
        assert target.read_bytes() == before, f'alias bypassed held lock: {child.stdout}'


@pytest.mark.parametrize('recovery', ['setup', 'doctor'])
def test_absent_original_retires_without_settings_write(monkeypatch, recovery):
    # Supported migrated receipt records an originally absent key explicitly.
    target, original = seed()
    receipt = legacy(target, original)
    saved = json.loads(receipt.read_bytes())
    saved['original'] = None
    receipt.write_bytes(json.dumps(saved).encode())
    target.write_bytes(b'{"theme":"keep"}')
    if recovery == 'setup':
        said = []
        result = setup.recover_statusline(said.append)
        assert result, said
    else:
        check = doctor_check(monkeypatch)
        assert check is not None and check.status == 'ok', check
    assert not receipt.exists()
    assert target.read_bytes() == b'{"theme":"keep"}'


@pytest.mark.parametrize('evidence', ['journal', 'receipt', 'legacy'])
def test_boolean_number_statusline_edit_is_not_owned(monkeypatch, evidence):
    target, original = seed()
    original['statusLine']['padding'] = 0
    target.write_bytes(json.dumps(original).encode())
    if evidence == 'legacy':
        legacy(target, original)
    else:
        install()
        if evidence == 'receipt':
            setup._statusline_files(target)[1].unlink()
    current = json.loads(target.read_bytes())
    current['statusLine']['padding'] = False
    target.write_bytes(json.dumps(current).encode())
    before = target.read_bytes()
    said = []
    code = setup.remove_statusline(said.append)
    assert code == 2, f'edited boolean padding overwritten: code={code}; {said}'
    assert 'G6_E_STATUSLINE_CHANGED' in ' '.join(said)
    assert target.read_bytes() == before


@pytest.mark.parametrize('kind', ['junction', 'symlink'])
def test_directory_link_spelling_shares_receipt(monkeypatch, tmp_path, kind):
    target, original = seed()
    alias = tmp_path / 'directory-alias'
    if kind == 'junction':
        if os.name != 'nt':
            pytest.skip('Windows junction')
        result = subprocess.run(['cmd', '/c', 'mklink', '/J', str(alias), str(target.parent)],
                                capture_output=True, text=True)
        if result.returncode:
            pytest.skip(f'junction creation stopped: {result.stdout} {result.stderr}')
    else:
        try:
            alias.symlink_to(target.parent, target_is_directory=True)
        except OSError as exc:
            pytest.skip(f'symlink creation stopped: {exc}')
    assert os.path.samefile(alias / 'settings.json', target)
    with monkeypatch.context() as patch:
        patch.setenv('CLAUDE_CONFIG_DIR', str(alias))
        said = install()
        assert 'now wraps' in ' '.join(said), said
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes()) == original


def test_hardlinked_settings_are_not_replaced(tmp_path):
    target, original = seed()
    alias = tmp_path / 'hardlinked-settings.json'
    try:
        os.link(target, alias)
    except OSError as exc:
        pytest.skip(f'hardlink creation stopped: {exc}')
    before = target.read_bytes()
    said = install()
    assert target.read_bytes() == alias.read_bytes() == before
    assert 'hard-linked' in ' '.join(said), said
