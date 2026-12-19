"""Relocate existing review runners inside this review's only writable directory.

The test files are unchanged. Only ROOT in each copied runner is rebound.
All nodes receive a hard 60 second deadline, plus a whole-run deadline.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
names = sys.argv[2:] or ['_review_exposer1', '_review_exposer2', '_review_exposer3',
    '_review_exposer4', '_review_exposefu1', '_review_exposefu2', '_review_exposefu3',
    '_review_expose2fu1', '_review_expose2fu2']
results = []
for name in names:
    destination = HERE / 'prior_runs' / name
    destination.mkdir(parents=True, exist_ok=True)
    for source in (ROOT / 'tests' / name).glob('*.py'):
        shutil.copy2(source, destination / source.name)
    runner = destination / 'run_snapshot.py'
    content = runner.read_text(encoding='utf-8')
    assert 'ROOT = HERE.parents[1]' in content
    runner.write_text(content.replace('ROOT = HERE.parents[1]', f'ROOT = Path({str(ROOT)!r})'), encoding='utf-8')
    temp = destination / 'runner_tmp'
    temp.mkdir(exist_ok=True)
    env = dict(os.environ)
    env.update(PYTHONDONTWRITEBYTECODE='1', G6_DISABLE_LLM='1', G6_HOME=str(temp / 'g6'),
        CODEX_HOME=str(temp / 'codex'), CLAUDE_CONFIG_DIR=str(temp / 'claude'),
        G6_CLAUDE=str(temp / 'missing'), G6_CODEX=str(temp / 'missing'),
        TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp),
        FASTMCP_CHECK_FOR_UPDATES='off', FASTMCP_ENV_FILE=os.devnull)
    for key in ('G6_MCP_SENSITIVE', 'G6_LLM_PROVIDER', 'G6_LLM_MODEL', 'ABSTRACTION_MCP_STATE', 'ACTION_GATING_STORE_PATH'):
        env.pop(key, None)
    print('RUNNING', name, flush=True)
    try:
        run = subprocess.run([sys.executable, str(runner), sys.argv[1], '-p', 'no:cacheprovider',
            '--timeout=60', '--timeout-method=thread'], cwd=ROOT, env=env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
        output, status = run.stdout, run.returncode
    except subprocess.TimeoutExpired as exc:
        output = str(exc.stdout) + '\nWHOLE RUN DEADLINE\n'
        status = 124
    (destination / 'runner_output.txt').write_text(output, encoding='utf-8')
    results.append(f'{name}: exit={status}\n' + '\n'.join(output.splitlines()[-14:]))
    print(results[-1], flush=True)
    (HERE / 'prior_results.txt').write_text('\n\n'.join(results), encoding='utf-8')
