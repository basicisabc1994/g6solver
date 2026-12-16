"""Offline snapshot runner for fu2 review 3.

Usage: python tests/_review_wimpfubfu2r3/run_review.py REV FILE [FILE ...]

FILE is either a test file in this directory (copied to the snapshot root) or a
path relative to the snapshot (for example tests/_review_wimpfubfu2r2/test_middleware.py).
Production is loaded from `git archive REV src tests pyproject.toml`. Each file runs
in its own pytest process (never xdist), one at a time, with fresh HOME, USERPROFILE,
CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, TMP and TEMP folders under runs/<n>/.
Every test has a hard per-test kill timer (review_fixtures.py); each process at most 300 s.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile

sys.stdout.reconfigure(encoding='utf-8', errors='backslashreplace')

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if len(sys.argv) < 3:
    raise SystemExit('usage: run_review.py REV FILE [FILE ...]')
commit = subprocess.check_output(['git', '-C', str(REPO), 'rev-parse', sys.argv[1]], text=True).strip()
snapshot = HERE / ('snap-' + commit[:8])
if not (snapshot / 'src').exists():
    snapshot.mkdir(exist_ok=True)
    archive = HERE / (commit[:8] + '.tar')
    subprocess.run(['git', '-C', str(REPO), 'archive', commit, 'src', 'tests', 'pyproject.toml',
                    '-o', str(archive)], check=True)
    with tarfile.open(archive) as source:
        source.extractall(snapshot, filter='data')
    archive.unlink()
shutil.copy2(HERE / 'review_fixtures.py', snapshot / 'review_fixtures.py')

runs = HERE / 'runs'
runs.mkdir(exist_ok=True)
status = 0
for name in sys.argv[2:]:
    node = name.split('::', 1)
    local = HERE / node[0]
    if local.is_file() and local.parent == HERE:
        shutil.copy2(local, snapshot / local.name)
        target = local.name + ('::' + node[1] if len(node) > 1 else '')
    else:
        target = name
    number = 1 + max([int(p.name) for p in runs.iterdir() if p.name.isdigit()] or [0])
    run = runs / str(number)
    folders = {key: run / key.lower() for key in ('HOME', 'CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'G6_HOME', 'TMP')}
    for folder in folders.values():
        folder.mkdir(parents=True)
    env = dict(os.environ)
    for drop in ('G6_METAHARNESS', 'G6_LLM_PROVIDER', 'G6_LLM_MODEL', 'G6_MCP_SENSITIVE', 'PYTEST_ADDOPTS'):
        env.pop(drop, None)
    env.update(
        PYTHONPATH=os.pathsep.join([str(snapshot / 'src'), str(snapshot)] + [
            str(snapshot / 'tests' / d) for d in ('_review_wimpfubfu2r1', '_review_wimpfubfu2r2', '_review_wimpfub3')]),
        PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8', G6_DISABLE_LLM='1',
        G6_CLAUDE=r'C:\nonexistent\g6-no-host.exe', G6_CODEX=r'C:\nonexistent\g6-no-host.exe',
        FASTMCP_CHECK_FOR_UPDATES='off', FASTMCP_ENV_FILE=os.devnull,
        HOME=str(folders['HOME']), USERPROFILE=str(folders['HOME']),
        CLAUDE_CONFIG_DIR=str(folders['CLAUDE_CONFIG_DIR']), CODEX_HOME=str(folders['CODEX_HOME']),
        G6_HOME=str(folders['G6_HOME']), TMP=str(folders['TMP']), TEMP=str(folders['TMP']),
        TMPDIR=str(folders['TMP']), REVIEW_SNAPSHOT=str(snapshot), REVIEW_SCRATCH=str(run))
    command = [sys.executable, '-X', 'utf8', '-B', '-m', 'pytest', target, '-q', '-p', 'no:cacheprovider',
               '--basetemp', str(run / 'bt'), '-p', 'review_fixtures', '--rootdir', str(snapshot),
               '--confcutdir', str(snapshot), '--tb=short', '-rfEX']
    try:
        result = subprocess.run(command, cwd=snapshot, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=300)
        output, code = result.stdout.decode('utf-8', errors='replace'), result.returncode
    except subprocess.TimeoutExpired as exc:
        output, code = (exc.stdout or b'').decode('utf-8', errors='replace') + '\nPROCESS TIMEOUT 300 s', 124
    # Reports never retain local paths or account names.
    output = output.replace(str(REPO), '<worktree>').replace(str(REPO).replace('\\', '/'), '<worktree>')
    output = re.sub(r'[A-Za-z]:[\\/][^\s\x1b<>"\']+', '<local-path>', output)
    output = '\n'.join(line if len(line) <= 600 else line[:600] + ' <truncated>' for line in output.splitlines())
    (run / 'out.txt').write_text(output, encoding='utf-8', newline='\n')
    print(f'== {commit[:8]} {name} -> runs/{number}/out.txt (exit {code})')
    print('\n'.join(output.splitlines()[-25:]))
    status = status or code
raise SystemExit(status)
