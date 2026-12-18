"""Offline revision runner; all extracted production, temp state and logs stay here.

python tests/_review_expose2fu3/run_snapshot.py REV [--target PATH] [pytest args]
Every node has a hard pytest-timeout thread deadline (including Windows).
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
snapshot.mkdir(exist_ok=True)
blob = subprocess.check_output(['git', 'archive', sha, 'src', 'tests', 'pyproject.toml',
                                'README.md', 'catalog', 'site', 'validation', 'tools'], cwd=ROOT)
with tarfile.open(fileobj=io.BytesIO(blob)) as archive:
    archive.extractall(snapshot, filter='data')
cases = snapshot / 'tests' / HERE.name
cases.mkdir(exist_ok=True)
for source in HERE.glob('*.py'):
    shutil.copy2(source, cases / source.name)
temp = cases / 'review_tmp' / uuid4().hex[:10]
temp.mkdir(parents=True)
env = dict(os.environ)
env.update(PYTHONPATH=os.pathsep.join([str(snapshot / 'src'), str(snapshot), str(cases),
    *[str(snapshot / 'tests' / d) for d in ('_review_expose2fu2', '_review_expose2fu1',
    '_review_exposefu3', '_review_exposefu2', '_review_exposefu1', '_review_exposer4',
    '_review_exposer3', '_review_exposer2', '_review_exposer1')]]),
    PYTHONDONTWRITEBYTECODE='1', G6_DISABLE_LLM='1', G6_HOME=str(temp / 'home'),
    CODEX_HOME=str(temp / 'codex'), CLAUDE_CONFIG_DIR=str(temp / 'claude'),
    G6_CLAUDE=str(temp / 'missing'), G6_CODEX=str(temp / 'missing'),
    TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp),
    FASTMCP_CHECK_FOR_UPDATES='off', FASTMCP_ENV_FILE=os.devnull)
for key in ('G6_MCP_SENSITIVE', 'G6_LLM_PROVIDER', 'G6_LLM_MODEL', 'ABSTRACTION_MCP_STATE', 'ACTION_GATING_STORE_PATH'):
    env.pop(key, None)
extra = sys.argv[2:]
targets = []
while '--target' in extra:
    pos = extra.index('--target')
    targets.append(extra[pos + 1])
    del extra[pos:pos + 2]
if not targets:
    targets = ['tests/' + HERE.name + '/' + p.name for p in sorted(HERE.glob('test_*.py'))]
cmd = [sys.executable, '-m', 'pytest', *targets, '-q', '-ra', '--tb=short',
       '-p', 'no:cacheprovider', '-p', 'no:tmpdir', '-p', 'local_temps',
       '--timeout=60', '--timeout-method=thread', *extra]
try:
    run = subprocess.run(cmd, cwd=snapshot, env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, timeout=1800)
    output, status = run.stdout, run.returncode
except subprocess.TimeoutExpired as exc:
    output = (exc.stdout or b'').decode(errors='replace') if isinstance(exc.stdout, bytes) else (exc.stdout or '')
    output += '\nHARD RUN DEADLINE (1800 seconds)\n'
    status = 124
log = HERE / ('result_' + sha[:8] + '_' + uuid4().hex[:6] + '.txt')
log.write_text(f'revision={sha}\ncwd={snapshot}\ncommand={cmd!r}\n' + output, encoding='utf-8')
print('LOG:', log, flush=True)
print(output, flush=True)
raise SystemExit(status)
