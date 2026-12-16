"""Offline review runner: python tests/_review_wimpfu3r6/run_review.py REV [FILE[::NODE] ...] [-- pytest options]

Snapshots REV (git archive src tests pyproject.toml) beneath this folder, copies the
review 6 probes (and review 3/4 probes found in the snapshot) to the snapshot root and
runs each named file in its own pytest process (300 s limit; 150 s per test) with fresh
HOME, USERPROFILE, CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, TMP and TEMP folders under
runs/<n>/. PYTHONPATH names only the snapshot. FILE may be a probe here (test_r6_*.py),
a review 5, 4 or 3 probe (test_r5_*.py, test_r4_*.py, test_r3_*.py), 'r2' (review 2's test_review.py) or a
snapshot-relative path. Results are written to result-<rev>-<file>.txt here.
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
LIMIT = 300


def sanitise(value):
    for raw, label in ((str(REPO), '<worktree>'), (os.environ.get('USERPROFILE', ''), '<user-home>')):
        if raw:
            pattern = r'[\\/]+'.join(re.escape(part) for part in re.split(r'[\\/]', raw))
            value = re.sub(pattern, lambda _: label, value, flags=re.I)
    return value


def snapshot_of(rev):
    commit = subprocess.check_output(['git', '-C', str(REPO), 'rev-parse', rev], text=True).strip()
    snapshot = HERE / ('snap-' + commit[:8])
    if not (snapshot / 'src').exists():
        snapshot.mkdir(exist_ok=True)
        archive = HERE / (commit[:8] + '.tar')
        subprocess.run(['git', '-C', str(REPO), 'archive', commit, 'src', 'tests', 'pyproject.toml',
                        '-o', str(archive)], check=True)
        with tarfile.open(archive) as source:
            source.extractall(snapshot, filter='data')
        archive.unlink()
    for source in [*HERE.glob('test_r6_*.py'), *HERE.glob('r6_*.py')]:
        shutil.copy2(source, snapshot / source.name)
    for folder, prefix in (('_review_wimpfu3r5', 'r5'), ('_review_wimpfu3r4', 'r4'), ('_review_wimpfu2r3', 'r3')):
        found = snapshot / 'tests' / folder
        if found.exists():
            for source in [*found.glob('test_%s_*.py' % prefix), *found.glob('%s_*.py' % prefix)]:
                shutil.copy2(source, snapshot / source.name)
    r2 = snapshot / 'tests/_review_wimpfu2r2/test_review.py'
    if r2.exists():
        shutil.copy2(r2, snapshot / 'test_review.py')
    lead = snapshot / 'tests/core/test_wire_improve_fu2_repair2.py'
    if lead.exists():
        shutil.copy2(lead, snapshot / 'regression_test_wire_improve_fu2_repair2.py')
    return commit, snapshot


def fresh_run():
    runs = HERE / 'runs'
    runs.mkdir(exist_ok=True)
    taken = [int(p.name) for p in runs.iterdir() if p.name.isdigit()]
    run = runs / str(max(taken, default=0) + 1)
    run.mkdir()
    folders = {}
    for name, folder in [('HOME', 'home'), ('USERPROFILE', 'profile'), ('CLAUDE_CONFIG_DIR', 'claude'),
                         ('CODEX_HOME', 'codex'), ('G6_HOME', 'g6'), ('TMP', 'tmp'), ('TEMP', 'tmp')]:
        (run / folder).mkdir(exist_ok=True)
        folders[name] = str(run / folder)
    return run, folders


def plugin_for(file):
    name = Path(file.split('::')[0]).name
    if name.startswith('test_r3_'):
        return 'r3_fixtures'
    if name.startswith('test_r4_') or name == 'test_review.py':
        return 'r4_fixtures'
    if name.startswith('test_r5_'):
        return 'r5_fixtures'
    return 'r6_fixtures'


def run_file(commit, snapshot, selection, extra):
    file = 'test_review.py' if selection == 'r2' else selection
    run, folders = fresh_run()
    env = dict(os.environ)
    for name in ('G6_METAHARNESS', 'G6_LLM_PROVIDER', 'G6_LLM_MODEL', 'G6_MCP_SENSITIVE', 'PYTHONHOME'):
        env.pop(name, None)
    env.update(folders)
    env.update(PYTHONPATH=os.pathsep.join([str(snapshot / 'src'), str(snapshot)]), PYTHONDONTWRITEBYTECODE='1',
               PYTHONIOENCODING='utf-8', G6_DISABLE_LLM='1', G6_CLAUDE=r'C:\nonexistent\g6-no-host.exe',
               G6_CODEX=r'C:\nonexistent\g6-no-host.exe', TMPDIR=folders['TMP'], APPDATA=folders['HOME'],
               LOCALAPPDATA=folders['HOME'], FASTMCP_CHECK_FOR_UPDATES='off', FASTMCP_ENV_FILE=os.devnull,
               REVIEW_SNAPSHOT=str(snapshot))
    command = [sys.executable, '-X', 'utf8', '-B', '-m', 'pytest', file, '-q', '-p', 'no:cacheprovider',
               '--basetemp', str(run / 'bt'), '-p', plugin_for(file), '--rootdir', str(snapshot),
               '--confcutdir', str(snapshot), '--tb=short', '-rfE', *extra]
    try:
        result = subprocess.run(command, cwd=snapshot, env=env, capture_output=True, text=True,
                                encoding='utf-8', errors='replace', timeout=LIMIT)
        output, code = result.stdout + result.stderr, result.returncode
    except subprocess.TimeoutExpired as expired:
        output = ((expired.stdout or b'').decode(errors='replace') if isinstance(expired.stdout, bytes)
                  else (expired.stdout or '')) + '\nTIMEOUT after %s s' % LIMIT
        code = 124
    output = sanitise('Revision: %s\nFile: %s\nRun: runs/%s\n' % (commit, selection, run.name) + output)
    label = re.sub(r'[^A-Za-z0-9_.-]+', '_', selection)[:80]
    (HERE / ('result-%s-%s.txt' % (commit[:8], label))).write_text(output, encoding='utf-8', newline='\n')
    tail = output.strip().splitlines()[-1:] or ['']
    print('%s %s -> exit %s: %s' % (commit[:8], selection, code, tail[0]), flush=True)
    return code


def main(argv):
    rev, *rest = argv
    extra = []
    if '--' in rest:
        index = rest.index('--')
        rest, extra = rest[:index], rest[index + 1:]
    commit, snapshot = snapshot_of(rev)
    selections = rest or sorted(p.name for p in HERE.glob('test_r6_*.py'))
    worst = 0
    for selection in selections:
        worst = max(worst, run_file(commit, snapshot, selection, extra))
    return worst


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
