"""Exercise the unchanged child bootstrap for multiple named selections, without native confinement."""
import json
import os
from pathlib import Path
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
    process = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', rt._BOOT,
        json.dumps([str(tree)]), '0', '', '', str(counted), str(envfile), str(loaded), str(rt.LOADED_LIMIT),
        *nodes, '-c', str(config), '--confcutdir', str(tree), '-p', 'no:cacheprovider', '-q',
        '--junitxml=' + str(report)], cwd=tree, capture_output=True, text=True, timeout=30,
        env={**os.environ, 'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1'})
    output = process.stdout + process.stderr
    (scratch / 'stdout.txt').write_text(output, encoding='utf-8')
    counts = rt._counts(report, tree, (tree,))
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
