"""Exercise the unchanged child bootstrap for multiple named selections, without native confinement."""
import inspect
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

from g6.workforce import repo_tests as rt


def collect_many(tree, nodes, scratch):
    scratch.mkdir(parents=True)
    report, counted, loaded = (scratch / n for n in ('junit.xml', 'counted.json', 'loaded.json'))
    envfile = scratch / 'env.json'
    envfile.write_text('{}', encoding='utf-8')
    config = tree / 'pytest.ini'
    config.write_text('[pytest]\n', encoding='utf-8')
    # LEAD NOTE 2026-12-09 (w3b fu2 r2, ruling 1): a fresh per-run nonce and a Popen launch, as _run does,
    # so the capture is read with that nonce and the parent-observed child pid.
    nonce = secrets.token_hex(32)
    boot = rt._BOOT
    if hasattr(rt, '_IMPORT_NONCE'):
        boot = boot.replace('_g6_nonce = ' + repr(rt._IMPORT_NONCE), '_g6_nonce = ' + repr(nonce), 1)
    process = subprocess.Popen([sys.executable, '-I', '-B', '-X', 'utf8', '-c', boot,
        json.dumps([str(tree)]), '0', '', '', str(counted), str(envfile), str(loaded), str(rt.LOADED_LIMIT),
        *nodes, '-c', str(config), '--confcutdir', str(tree), '-p', 'no:cacheprovider', '-q',
        '--junitxml=' + str(report)], cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env={**os.environ, 'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1'})
    try:
        stdout, stderr = process.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise
    output = stdout + stderr
    (scratch / 'stdout.txt').write_text(output, encoding='utf-8')
    accepted = inspect.signature(rt._counts).parameters
    kwargs = {'capture_nonce': nonce} if 'capture_nonce' in accepted and hasattr(rt, '_IMPORT_NONCE') else {}
    if 'capture_pid' in accepted:
        kwargs['capture_pid'] = process.pid
    counts = rt._counts(report, tree, (tree,), **kwargs)
    assert counts is not None, output
    progress = rt._progress(counts, counted)
    fields = ('test_outcomes', 'collected_ids', 'failed_ids', 'setup_errors', 'omitted_ids',
              'failure_messages', 'os_errors', 'missing_modules', 'not_found_ids', 'collection_stopped')
    ran = {key: progress[key] for key in fields}
    ran.update(verdict=rt._judge(process.returncode, progress, output, []), said='', output=output,
               rootdir=rt._root(tree, progress.get('rootdir') or ''), completed=process.returncode == 0,
               seconds=0.0)
    (scratch / 'report.json').write_text(json.dumps(ran, indent=2), encoding='utf-8')
    return ran
