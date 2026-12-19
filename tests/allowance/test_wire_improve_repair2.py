# SPDX-License-Identifier: Apache-2.0
"""Suite-wide host settings isolation, including setup's status-line opt-in."""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from g6.cli import setup


def test_autouse_host_config_directories_are_empty_and_inside_pytest_temp(tmp_path_factory):
    temp_root = tmp_path_factory.getbasetemp()
    home = Path.home()
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        folder = Path(os.environ[name])
        # Check containment before touching an inherited path on disk.
        assert folder.is_absolute()
        assert folder.is_relative_to(temp_root), name
        # LEAD NOTE 2026-12-09 (builder test fix): pytest's temp root may itself sit under ~/.claude; what must
        # never happen is the folder being the real ~/.claude or ~/.codex, or any parent of them.
        for real in (home / ".claude", home / ".codex"):
            assert not real.is_relative_to(folder), (name, real)
        assert folder.is_dir()
        assert list(folder.iterdir()) == []


# LEAD NOTE 2026-12-09 (N9, ruling: no test touches the real Claude settings path, even to read it). The test no
# longer snapshots the real ~/.claude/settings.json. HOME, USERPROFILE and CLAUDE_CONFIG_DIR point at three separate
# temp folders; the synthetic HOME/.claude and USERPROFILE/.claude are seeded and digested before and after, and a
# recorder (audit hook plus os.stat/os.lstat/os.path.realpath patches) proves no file system call resolves into them.
_SEEN = None
_PATH_EVENTS = {"open": 1, "os.remove": 1, "os.rmdir": 1, "os.mkdir": 1, "os.listdir": 1, "os.scandir": 1,
                "os.chmod": 1, "os.utime": 1, "os.truncate": 1, "os.rename": 2, "os.replace": 2, "os.link": 2,
                "os.symlink": 2, "shutil.copyfile": 2, "shutil.copymode": 2, "shutil.copystat": 2}
_WRITE_EVENTS = {"os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.utime", "os.truncate", "os.rename",
                 "os.replace", "os.link", "os.symlink", "shutil.copyfile", "shutil.copymode", "shutil.copystat"}


def _audit(event, args):
    seen = _SEEN
    if seen is None or event not in _PATH_EVENTS:
        return
    for value in args[:_PATH_EVENTS[event]]:
        if isinstance(value, (str, bytes, os.PathLike)):
            write = event in _WRITE_EVENTS
            if event == "open":
                mode, flags = args[1], args[2]
                write = bool(mode and any(c in str(mode) for c in "wax+")) or bool(
                    isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            seen.append((event, os.fsdecode(value), write))


sys.addaudithook(_audit)


def _norm(value):
    return os.path.normcase(os.path.abspath(os.fsdecode(value)))


def _inside(value, folder):
    path, root = _norm(value), _norm(folder)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _digest(folders):
    state = []
    for folder in folders:
        for item in sorted(folder.rglob("*")):
            data = hashlib.sha256(item.read_bytes()).hexdigest() if item.is_file() else "dir"
            state.append((str(item), data, item.stat().st_mtime_ns))
    return state


def test_statusline_yes_writes_settings_only_in_autouse_claude_config(
    tmp_path, tmp_path_factory, monkeypatch,
):
    global _SEEN
    fake_home, fake_profile = tmp_path / "home", tmp_path / "profile"
    guarded = []
    for folder in (fake_home, fake_profile):
        claude = folder / ".claude"
        claude.mkdir(parents=True)
        (claude / "settings.json").write_text(
            json.dumps({"statusLine": {"type": "command", "command": "echo home"}}), encoding="utf-8")
        guarded.append(claude)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_profile))
    monkeypatch.setattr(Path, "home", lambda: fake_home)
    config_dir = Path(os.environ["CLAUDE_CONFIG_DIR"])
    # Do not seed settings or run setup unless the autouse fixture isolated it.
    assert config_dir.is_absolute()
    assert config_dir.is_relative_to(tmp_path_factory.getbasetemp())
    for folder in (fake_home, fake_profile):
        assert not _inside(config_dir, folder) and not _inside(folder, config_dir)
    g6_home = tmp_path / "g6-home"
    monkeypatch.setenv("G6_HOME", str(g6_home))
    target = config_dir / "settings.json"
    original = {"statusLine": {"type": "command", "command": "echo original"}, "theme": "dark"}
    target.write_text(json.dumps(original), encoding="utf-8")
    before = _digest(guarded)

    written = []
    write_json = setup._write_json

    def guarded_write(path, value):
        path = Path(path)
        assert path.is_relative_to(config_dir) or path.is_relative_to(g6_home)
        write_json(path, value)
        written.append(path)

    monkeypatch.setattr(setup, "_write_json", guarded_write)
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    seen = []
    with monkeypatch.context() as patch:
        for module, name in ((os, "stat"), (os, "lstat"), (os.path, "realpath")):
            real = getattr(module, name)

            def record(path, *args, _real=real, _name=name, **kwargs):
                if isinstance(path, (str, bytes, os.PathLike)):
                    seen.append(("os." + _name, os.fsdecode(path), False))
                return _real(path, *args, **kwargs)

            patch.setattr(module, name, record)
        _SEEN = seen
        try:
            setup.statusline(parser.parse_args([]), ask=lambda _: "y", say=lambda _: None)
        finally:
            _SEEN = None

    # The recorder saw the run's own settings write (positive control) and nothing inside either synthetic .claude.
    assert any(_inside(path, target) for _, path, write in seen if write)
    assert [entry for entry in seen if any(_inside(entry[1], folder) for folder in guarded)] == []
    # Every write the run made is under the autouse CLAUDE_CONFIG_DIR or G6_HOME; settings only under the former.
    writes = [path for _, path, write in seen if write]
    assert [path for path in writes if not (_inside(path, config_dir) or _inside(path, g6_home))] == []
    settings_written = [path for path in written if path.is_relative_to(config_dir)]
    assert settings_written == [target]
    installed = json.loads(settings_written[0].read_text(encoding="utf-8"))
    assert "g6._allowance.statusline" in installed["statusLine"]["command"]
    assert installed["theme"] == "dark"
    assert sorted(p.name for p in fake_home.iterdir()) == [".claude"]
    assert sorted(p.name for p in fake_profile.iterdir()) == [".claude"]
    assert _digest(guarded) == before
