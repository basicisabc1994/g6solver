"""Run the revision's unchanged _BOOT and read its real reports; no confinement claim.

The native _run test is kept separately: Windows denies its TemporaryDirectory.
This adapter changes only process/folder allocation. Verdicts, progress, collection
ownership and module inventories all come from the snapshot's production code.
"""
import json
import os
from pathlib import Path
import subprocess
import sys

from g6.workforce import repo_tests as rt


def collect(tree, node, scratch, *, roots=()):
    scratch.mkdir(parents=True)
    junit = scratch / 'junit.xml'
    counted = scratch / 'counted.json'
    variables = scratch / 'env.json'
    loaded = scratch / 'loaded.json'
    variables.write_text('{}', encoding='utf-8')
    config = tree / 'pytest.ini'
    if not config.exists():
        config.write_text('[pytest]\n', encoding='utf-8')
    entries = [*(str(tree / r) for r in roots), str(tree),
               *([str(tree / 'src')] if (tree / 'src').is_dir() else [])]
    process = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', rt._BOOT,
        json.dumps(entries), '0', '', '', str(counted), str(variables), str(loaded), str(rt.LOADED_LIMIT),
        node, '-c', str(config), '--confcutdir', str(tree), '-p', 'no:cacheprovider', '-q',
        '--junitxml=' + str(junit)], cwd=tree, capture_output=True, text=True,
        timeout=30, env={**os.environ, 'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1'})
    output = process.stdout + process.stderr
    (scratch / 'stdout.txt').write_text(output, encoding='utf-8')
    assert process.returncode in (0, 1, 2, 4), output
    counts = rt._counts(junit, tree, tuple(Path(p) for p in entries))
    assert counts is not None, output
    progress = rt._progress(counts, counted)
    verdict = rt._judge(process.returncode, progress, output, [])
    inventory, whole = rt._loaded(loaded)
    fields = ('test_outcomes', 'collected_ids', 'failed_ids', 'setup_errors', 'omitted_ids',
              'failure_messages', 'os_errors', 'missing_modules', 'not_found_ids', 'collection_stopped')
    ran = {key: progress[key] for key in fields}
    ran.update(verdict=verdict, said='', output=output, rootdir=rt._root(tree, progress.get('rootdir') or ''),
        completed=process.returncode == 0 and progress.get('expected') == progress.get('finished'),
        seconds=0.0, source_before='d' * 64, python=sys.executable,
        import_path=[Path(p).relative_to(tree).as_posix() for p in entries],
        loaded_outside=inventory, loaded_complete=whole, loaded_inside=rt._loaded_inside(loaded))
    (scratch / 'report.json').write_text(json.dumps(ran, indent=2), encoding='utf-8')
    return ran
