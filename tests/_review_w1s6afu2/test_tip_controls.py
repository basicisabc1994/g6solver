"""Check committed inventory separately from this untracked review's extra source-bearing test."""
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]


def test_committed_tree_inventory():
    from tests.s16r1.test_source_test_inventory import scan, MANIFEST
    paths = subprocess.check_output(['git', 'ls-files', 'tests/*.py'], cwd=ROOT, encoding='utf-8').splitlines()
    assert paths
    actual = scan([ROOT / path for path in paths])
    recorded = json.loads(MANIFEST.read_text(encoding='utf-8'))
    assert actual.keys() == recorded.keys()
    for node, row in actual.items():
        assert row['fingerprint'] == recorded[node]['fingerprint'], node
        assert row['calls'] == recorded[node]['calls'], node
        assert recorded[node]['reason']
        assert recorded[node]['disposition'] in ('granted', 'withheld', 'granted-and-withheld', 'local-or-no-send')


def test_all_followup_source_paths_are_not_certificate_bound():
    changed = subprocess.check_output(['git', 'diff', '--name-only', '70e44e1d', '6faa7aef'],
                                      cwd=ROOT, encoding='utf-8').splitlines()
    sources = [path.removeprefix('src/') for path in changed if path.startswith('src/')]
    assert sources == ['g6/harness/model_free_probes.py', 'g6/harness/probe_custody.py']
    certificates = list((ROOT / 'src').glob('**/certificate/certificate.json'))
    assert len(certificates) == 5
    for path in certificates:
        body = path.read_text(encoding='utf-8')
        assert all(source not in body for source in sources), path
