"""Offline revision runner for review expose5fu1; snapshots, homes, temps and logs stay here.

python tests/_review_expose5fu1/run_snapshot.py REV [--target tests/_review_expose5fu1/test_x.py] [pytest args]

Each target test file runs in its own process (300 s wall clock), with fresh
CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, TMP and TEMP under runs/<n>/.
Every node has a hard pytest-timeout thread deadline. Logs replace local
absolute paths with placeholders.
"""
from pathlib import Path
from uuid import uuid4
import io
import os
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sha = subprocess.check_output(['git', 'rev-parse', '--verify', sys.argv[1]], cwd=ROOT, text=True).strip()
snapshot = HERE / ('snapshot_' + sha[:8] + '_' + uuid4().hex[:6])
snapshot.mkdir()
blob = subprocess.check_output(['git', 'archive', sha, 'src', 'tests', 'pyproject.toml',
                                'README.md', 'catalog', 'site', 'validation', 'tools'], cwd=ROOT)
with tarfile.open(fileobj=io.BytesIO(blob)) as archive:
    archive.extractall(snapshot, filter='data')
cases = snapshot / 'tests' / HERE.name
cases.mkdir(exist_ok=True)
for source in HERE.glob('*.py'):
    shutil.copy2(source, cases / source.name)

extra = sys.argv[2:]
targets = []
while '--target' in extra:
    pos = extra.index('--target')
    targets.append(extra[pos + 1])
    del extra[pos:pos + 2]
if not targets:
    targets = ['tests/' + HERE.name + '/' + p.name for p in sorted(HERE.glob('test_*.py'))]

runs = HERE / 'runs'
runs.mkdir(exist_ok=True)


def scrub(text):
    out = text
    for name in sorted({str(ROOT), str(ROOT).replace('\\', '/'), str(ROOT).lower(),
                        str(ROOT).lower().replace('\\', '/'), str(ROOT).lower().replace('\\', '\\\\'),
                        str(ROOT).replace('\\', '\\\\')}, key=len, reverse=True):
        out = out.replace(name, '<REVTREE>')
    home = os.environ.get('USERPROFILE') or os.path.expanduser('~')
    for variant in sorted({home, home.replace('\\', '/'), home.lower(), home.replace('\\', '/').lower()},
                          key=len, reverse=True):
        if variant:
            out = out.replace(variant, '<HOME>')
    user = os.environ.get('USERNAME') or ''
    if len(user) > 2:
        out = out.replace(user, '<USER>')
    return out


status_all = 0
for target in targets:
    n = 1 + max([int(p.name) for p in runs.iterdir() if p.name.isdigit()] or [0])
    n = max(n, int(os.environ.get('X7_RUN_BASE', '0') or 0))
    while True:
        # Concurrent runners claim distinct fresh run folders.
        try:
            (runs / str(n)).mkdir()
            break
        except FileExistsError:
            n += 1
    run_dir = runs / str(n)
    for sub in ('claude', 'codex', 'g6home', 'tmp'):
        (run_dir / sub).mkdir(parents=True)
    env = dict(os.environ)
    env.update(PYTHONPATH=os.pathsep.join([str(snapshot / 'src'), str(snapshot), str(cases), str(snapshot / Path(target).parent)]),
               PYTHONDONTWRITEBYTECODE='1', G6_DISABLE_LLM='1', G6_HOME=str(run_dir / 'g6home'),
               CODEX_HOME=str(run_dir / 'codex'), CLAUDE_CONFIG_DIR=str(run_dir / 'claude'),
               G6_CLAUDE='C:\\nonexistent\\g6-no-host.exe', G6_CODEX='C:\\nonexistent\\g6-no-host.exe',
               TEMP=str(run_dir / 'tmp'), TMP=str(run_dir / 'tmp'), TMPDIR=str(run_dir / 'tmp'),
               FASTMCP_CHECK_FOR_UPDATES='off', FASTMCP_ENV_FILE=os.devnull)
    for key in ('G6_MCP_SENSITIVE', 'G6_LLM_PROVIDER', 'G6_LLM_MODEL', 'ABSTRACTION_MCP_STATE',
                'ABSTRACTION_MCP_DIR', 'ACTION_GATING_STORE_PATH'):
        env.pop(key, None)
    cmd = [sys.executable, '-m', 'pytest', target, '-q', '-ra', '--tb=short',
           '-p', 'no:cacheprovider', '-p', 'no:tmpdir', '-p', 'local_temps',
           '--timeout=120', '--timeout-method=thread', *extra]
    try:
        run = subprocess.run(cmd, cwd=snapshot, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, timeout=300)
        output, status = run.stdout, run.returncode
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout.decode(errors='replace') if isinstance(exc.stdout, bytes) else (exc.stdout or '')
        output += '\nHARD RUN DEADLINE (300 seconds)\n'
        status = 124
    status_all = status_all or status
    text = scrub(f'revision={sha}\nrun={n}\nsnapshot={snapshot.name}\ntarget={target}\nextra={extra!r}\n'
                 + output)
    log = HERE / ('result_' + sha[:8] + '_' + Path(target).stem + '_' + uuid4().hex[:6] + '.txt')
    log.write_bytes(text.replace('\r\n', '\n').encode('utf-8'))
    print('LOG:', log.name, flush=True)
    print(text, flush=True)
raise SystemExit(status_all)
