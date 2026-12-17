"""Review 3: deterministic user saves at commit/rollback and real crash recovery."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from g6.cli import setup


def settings():
    target = Path(os.environ['CLAUDE_CONFIG_DIR']) / 'settings.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    original = {'statusLine': {'type': 'command', 'command': 'echo original'}, 'theme': 'dark'}
    target.write_text(json.dumps(original), encoding='utf-8')
    return target, original


def install():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    said = []
    setup.statusline(parser.parse_args(['--statusline']), lambda _: pytest.fail('unexpected prompt'), said.append)
    return said


def read(path):
    return json.loads(Path(path).read_bytes())


def record(target):
    return setup._statusline_record(target)[0]


@pytest.mark.parametrize('operation', ['install', 'rollback', 'remove'])
@pytest.mark.xfail(strict=True, reason="0.5.0 known limit limit-statusline-save-race")
def test_user_save_after_final_read_survives(monkeypatch, operation):
    target, original = settings()
    newer = {**original, 'theme': 'user saved last',
             'statusLine': {'type': 'command', 'command': 'echo user saved last'}}
    if operation == 'remove':
        install()
    ordinary = setup.os.replace
    settings_writes = []

    def save_before_replace(source, destination):
        if operation == 'rollback' and Path(destination) == record(target):
            raise OSError('injected receipt failure to enter rollback')
        if Path(destination) == target:
            settings_writes.append(True)
            if operation != 'rollback' or len(settings_writes) == 2:
                # A separate writer saves after _write_bytes' digest check,
                # just before its underlying atomic replacement commits.
                target.write_text(json.dumps(newer), encoding='utf-8')
        return ordinary(source, destination)

    monkeypatch.setattr(setup.os, 'replace', save_before_replace)
    if operation == 'remove':
        setup.remove_statusline(lambda _: None)
    else:
        install()
    assert read(target) == newer, 'the final atomic replacement overwrote a newer user save'


class ProcessDied(BaseException):
    pass


def crash_after_settings(monkeypatch, target):
    ordinary = setup.os.replace
    def die(source, destination):
        ordinary(source, destination)
        if Path(destination) == target:
            raise ProcessDied()
    with monkeypatch.context() as patch:
        patch.setattr(setup.os, 'replace', die)
        with pytest.raises(ProcessDied):
            install()


@pytest.mark.xfail(strict=True, reason="0.5.0 known limit limit-statusline-doctor-recovery")
def test_doctor_recovers_settings_replaced_before_receipt(monkeypatch):
    from g6 import cli
    from g6.cli import doctor
    target, original = settings()
    crash_after_settings(monkeypatch, target)
    assert 'g6._allowance.statusline' in read(target)['statusLine']['command']
    assert not record(target).exists()
    # Avoid unrelated OS confinement probes, keeping the real doctor dispatcher
    # and run_checks. All other checks run against isolated fixture homes.
    monkeypatch.setattr(doctor, '_isolation', lambda: doctor.Check('isolation', 'ok', 'fixture'))
    monkeypatch.setattr(doctor, '_confined_git', lambda: None)
    cli.main(['doctor', '--json'])
    assert record(target).exists(), 'doctor left the replaced settings without a removal receipt'
    assert read(record(target))['original'] == original['statusLine']


@pytest.mark.xfail(strict=True, reason="0.5.0 known limit limit-statusline-crash-tempfile")
def test_real_crash_before_settings_replace_leaves_no_config_sidecar(monkeypatch):
    target, original = settings()
    code = r'''
import argparse, os
from pathlib import Path
from g6.cli import setup
ordinary = setup.os.replace
target = Path(os.environ['CLAUDE_CONFIG_DIR']) / 'settings.json'
def die(source, destination):
    if Path(destination) == target:
        os._exit(77)
    return ordinary(source, destination)
setup.os.replace = die
p = argparse.ArgumentParser()
setup.add_arguments(p)
setup.statusline(p.parse_args(['--statusline']), lambda _: 'no', print)
'''
    child = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=30)
    assert child.returncode == 77, child.stderr
    assert read(target) == original
    install()
    assert setup.remove_statusline(lambda _: None) == 0
    assert read(target) == original
    extra = [p.name for p in target.parent.iterdir() if p.name != 'settings.json']
    assert extra == [], f'G6 sidecar survives crash/recovery/removal in Claude config: {extra}'


@pytest.mark.parametrize('edge', ['before', 'after'])
@pytest.mark.parametrize('boundary', ['backup', 'prepared', 'ready', 'settings', 'receipt', 'installed'])
@pytest.mark.parametrize('user_edit', ['none', 'theme', 'command'])
def test_crash_matrix_next_setup_preserves_user_bytes(monkeypatch, edge, boundary, user_edit):
    if not hasattr(setup, 'recover_statusline'):
        pytest.skip('transaction journal introduced after baseline')
    target, original = settings()
    receipt = record(target)
    backup, journal = setup._statusline_files(target)
    ordinary = setup.os.replace
    hit = []
    def crash(source, destination):
        path = Path(destination)
        selected = ((boundary == 'backup' and path == backup)
                    or (boundary == 'settings' and path == target)
                    or (boundary == 'receipt' and path == receipt))
        if path == journal:
            selected = read(source).get('state') == boundary
        if selected and edge == 'before':
            hit.append(True)
            raise ProcessDied()
        ordinary(source, destination)
        if selected and edge == 'after':
            hit.append(True)
            raise ProcessDied()
    with monkeypatch.context() as patch:
        patch.setattr(setup.os, 'replace', crash)
        with pytest.raises(ProcessDied):
            install()
    assert hit == [True]
    before = read(target)
    if user_edit != 'none':
        before['theme'] = 'user edited after crash'
        if user_edit == 'command':
            before['statusLine'] = {'type': 'command', 'command': 'echo user after crash'}
        target.write_text(json.dumps(before), encoding='utf-8')
    said = []
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    # Run the next setup, decline any fresh install, and isolate unrelated setup
    # steps so only recovery/opt-in statusline behavior is exercised.
    monkeypatch.setattr(setup, 'STEPS', ())
    setup.main(parser.parse_args([]), ask=lambda _: 'no', say=said.append)
    assert read(target) == before
    if 'g6._allowance.statusline' in before['statusLine']['command']:
        assert receipt.exists(), said
        assert setup.remove_statusline(said.append) == 0
        after = read(target)
        assert after['statusLine'] == original['statusLine']
        assert after['theme'] == before['theme']
    else:
        assert not journal.exists()


@pytest.mark.xfail(strict=True, reason="0.5.0 known limit limit-statusline-overlapping-aliases")
def test_overlapping_alias_installs_do_not_strand_newer_install(monkeypatch):
    from g6._allowance import statusline as observer
    target, original = settings()
    ordinary = observer.preview
    invoked = []
    newer = {**original, 'theme': 'saved between installers',
             'statusLine': {'type': 'command', 'command': 'echo newer original'}}
    def overlap(*args, **kwargs):
        if not invoked:
            invoked.append(True)
            target.write_text(json.dumps(newer), encoding='utf-8')
            # Another setup uses a different spelling of the very same directory.
            with monkeypatch.context() as patch:
                patch.setenv('CLAUDE_CONFIG_DIR', str(target.parent) + os.sep + '.')
                install()  # retires the interrupted first install after seeing the user save
                install()
        return ordinary(*args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(observer, 'preview', overlap)
        install()
    assert 'g6._allowance.statusline' in read(target)['statusLine']['command']
    said = []
    assert setup.remove_statusline(said.append) == 0, said
    assert read(target) == newer
