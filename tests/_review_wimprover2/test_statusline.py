"""Receipt identity, upgrades, and deterministic install failure interleavings."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import pytest
from g6.cli import setup

def settings(folder, command='echo original'):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'settings.json'
    value = {'statusLine': {'type': 'command', 'command': command, 'padding': 0}, 'theme': 'dark'}
    path.write_text(json.dumps(value), encoding='utf-8')
    return path, value

def install():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    said = []
    setup.statusline(parser.parse_args(['--statusline']), lambda _: pytest.fail('unexpected prompt'), said.append)
    return said

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def receipt_path(path):
    if hasattr(setup, '_statusline_record'):
        return setup._statusline_record(path)[0]
    return Path(os.environ['G6_HOME']) / 'setup/statusline.json'

@pytest.mark.parametrize('spelling', ['case', 'trailing', 'relative', 'default', 'short'])
def test_settings_aliases_share_one_receipt(tmp_path, monkeypatch, spelling):
    folder = tmp_path / ('.claude' if spelling == 'default' else 'Long Claude Config Directory')
    target, original = settings(folder)
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(folder))
    install()
    if spelling == 'case':
        if os.name != 'nt':
            pytest.skip('case-insensitive Windows paths')
        monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(folder).swapcase())
    elif spelling == 'trailing':
        monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(folder) + os.sep)
    elif spelling == 'relative':
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv('CLAUDE_CONFIG_DIR', folder.name)
    elif spelling == 'default':
        monkeypatch.delenv('CLAUDE_CONFIG_DIR')
    else:
        if os.name != 'nt':
            pytest.skip('Windows short paths')
        buf = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetShortPathNameW(str(folder), buf, len(buf))
        assert size, ctypes.WinError()
        if buf.value == str(folder):
            pytest.skip('filesystem did not issue an 8.3 alias')
        monkeypatch.setenv('CLAUDE_CONFIG_DIR', buf.value)
    assert setup.remove_statusline(lambda _: None) == 0
    assert read(target) == original

@pytest.mark.parametrize('kind', ['symlink', 'junction'])
def test_directory_link_alias_restores_same_original(tmp_path, monkeypatch, kind):
    target, original = settings(tmp_path / 'real')
    alias = tmp_path / 'alias'
    if kind == 'symlink':
        try:
            alias.symlink_to(target.parent, target_is_directory=True)
        except OSError as exc:
            pytest.skip(f'sandbox/link creation stopped symlink: {exc}')
    else:
        if os.name != 'nt':
            pytest.skip('Windows junctions')
        made = subprocess.run(['cmd', '/c', 'mklink', '/J', str(alias), str(target.parent)], capture_output=True, text=True)
        if made.returncode:
            pytest.skip(f'sandbox/link creation stopped junction: {made.stdout} {made.stderr}')
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(alias))
    install()
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(target.parent))
    assert setup.remove_statusline(lambda _: None) == 0
    assert read(target) == original

def test_pre_repair_global_receipt_remains_removable(tmp_path):
    from g6._allowance.statusline import preview
    target, original = settings(tmp_path / 'claude')
    wrapped = preview(original, python=sys.executable, profile='claude', shell='powershell', invocation_shell='cmd')
    setup._write_json(target, json.loads(wrapped['settings_line']))
    legacy = Path(os.environ['G6_HOME']) / 'setup/statusline.json'
    setup._write_json(legacy, {'settings': str(target), 'original': original['statusLine']})
    # LEAD NOTE 2026-12-09 (wimp-fu A, item 1): ruling R-A. G6 owns only the statusLine value, and this
    # legacy receipt carries no installed-value evidence (unknown legacy evidence). Removal now refuses
    # with G6_E_STATUSLINE_CHANGED plus the operator step naming the key, and changes nothing. Was:
    # removal restores the original.
    installed, receipt = target.read_bytes(), legacy.read_bytes()
    said = []
    code = setup.remove_statusline(said.append)
    assert code == 2, said
    # LEAD NOTE 2026-12-10 (wimp-fu A, ruled (A)/(B) text): a pre-write refusal says "nothing was changed" and names the operator path relative to $CLAUDE_CONFIG_DIR, never absolute.
    assert any('G6_E_STATUSLINE_CHANGED' in line and 'nothing was changed' in line
               and 'Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand.' in line for line in said), said
    assert target.read_bytes() == installed
    assert legacy.read_bytes() == receipt

class ProcessDied(BaseException):
    pass

def test_crash_after_settings_replace_is_recoverable(tmp_path, monkeypatch):
    target, original = settings(tmp_path / 'claude')
    ordinary = setup.os.replace
    def die_after_replace(source, destination):
        ordinary(source, destination)
        if Path(destination) == target:
            raise ProcessDied('process termination immediately after settings replacement')
    with monkeypatch.context() as patch:
        patch.setattr(setup.os, 'replace', die_after_replace)
        with pytest.raises(ProcessDied):
            install()
    assert 'g6._allowance.statusline' in read(target)['statusLine']['command']
    install()  # restart/retry must not strand the original command
    code = setup.remove_statusline(lambda _: None)
    assert read(target) == original, f'crashed install cannot be removed: exit {code}'

def test_failed_arming_does_not_overwrite_intervening_user_edit(tmp_path, monkeypatch):
    target, original = settings(tmp_path / 'claude')
    newer = {**original, 'theme': 'light', 'statusLine': {'type': 'command', 'command': 'echo newer-user-edit'}}
    record = receipt_path(target)
    ordinary = setup.os.replace
    def edit_then_fail(source, destination):
        if Path(destination) == record:
            target.write_text(json.dumps(newer), encoding='utf-8')
            raise OSError('receipt volume is full after another process saved settings')
        return ordinary(source, destination)
    with monkeypatch.context() as patch:
        patch.setattr(setup.os, 'replace', edit_then_fail)
        install()
    assert read(target) == newer, 'receipt rollback destroyed a newer user edit'

def test_failed_rollback_reports_the_observer_still_installed(tmp_path, monkeypatch):
    target, original = settings(tmp_path / 'claude')
    record = receipt_path(target)
    ordinary = setup.os.replace
    replaced = []
    def fail_receipt_and_rollback(source, destination):
        destination = Path(destination)
        if destination == record:
            raise OSError('receipt unavailable')
        if destination == target:
            if replaced:
                raise OSError('settings rollback unavailable')
            replaced.append(True)
        return ordinary(source, destination)
    with monkeypatch.context() as patch:
        patch.setattr(setup.os, 'replace', fail_receipt_and_rollback)
        said = install()
    if 'g6._allowance.statusline' not in read(target)['statusLine']['command']:
        assert read(target) == original
        return
    assert not any('nothing was installed' in s for s in said), f'false no-install report: {said}'

def test_settings_partial_write_never_replaces_original(tmp_path, monkeypatch):
    target, original = settings(tmp_path / 'claude')
    ordinary = setup.os.fdopen
    class BrokenStream:
        def __init__(self, stream):
            self.stream = stream
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.stream.close()
        def write(self, text):
            self.stream.write(text[:8])
            raise OSError('injected partial write')
    write_json = setup._write_json
    def partial_settings(destination, value):
        if Path(destination) == target:
            with monkeypatch.context() as patch:
                patch.setattr(setup.os, 'fdopen', lambda *a, **k: BrokenStream(ordinary(*a, **k)))
                return write_json(destination, value)
        return write_json(destination, value)
    monkeypatch.setattr(setup, '_write_json', partial_settings)
    install()
    assert read(target) == original
    assert not receipt_path(target).exists()

def test_concurrent_installs_into_different_directories_keep_both_originals(tmp_path, monkeypatch):
    # Separate process environments avoid pretending os.environ is thread-local.
    targets = [settings(tmp_path / name, 'echo ' + name) for name in ('a', 'b')]
    code = ('import argparse; from g6.cli import setup; p=argparse.ArgumentParser(); setup.add_arguments(p); '
            'setup.statusline(p.parse_args(["--statusline"]), lambda _: "no", print)')
    processes = []
    for target, _ in targets:
        env = {**os.environ, 'CLAUDE_CONFIG_DIR': str(target.parent)}
        processes.append(subprocess.Popen([sys.executable, '-c', code], env=env, stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE, text=True))
    for process in processes:
        stdout, stderr = process.communicate(timeout=30)
        assert process.returncode == 0, stderr
        assert 'now wraps' in stdout, stdout
    for target, original in targets:
        monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(target.parent))
        assert setup.remove_statusline(lambda _: None) == 0
        assert read(target) == original

def test_second_install_does_not_overwrite_armed_receipt(tmp_path):
    target, original = settings(tmp_path / 'claude')
    install()
    record = receipt_path(target)
    before = record.read_bytes()
    install()
    assert record.read_bytes() == before
    assert setup.remove_statusline(lambda _: None) == 0
    assert read(target) == original

def test_remove_under_another_config_dir_does_not_consume_receipt(tmp_path, monkeypatch):
    target, original = settings(tmp_path / 'claude')
    install()
    installed = target.read_bytes()
    other, untouched = settings(tmp_path / 'other', 'echo other')
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(other.parent))
    setup.remove_statusline(lambda _: None)
    assert read(other) == untouched
    assert target.read_bytes() == installed
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(target.parent))
    assert setup.remove_statusline(lambda _: None) == 0
    assert read(target) == original
