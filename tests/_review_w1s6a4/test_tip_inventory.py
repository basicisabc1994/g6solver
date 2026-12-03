"""Read-only inventories cover the actual reviewed HEAD, not a prior repair."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def paths():
    return subprocess.check_output(['git', '-C', str(ROOT), 'diff', '--name-only',
                                    '070c9285', '70e44e1d'], encoding='utf-8').splitlines()


def test_no_changed_source_is_certificate_bound():
    changed = [p.removeprefix('src/') for p in paths() if p.startswith('src/')]
    certificates = list((ROOT / 'src').glob('**/certificate/certificate.json'))
    assert len(certificates) == 5
    for certificate in certificates:
        body = certificate.read_text(encoding='utf-8')
        assert not [p for p in changed if p in body], certificate


def test_changed_committed_test_inventory_at_tip():
    from tests.s16r1.test_source_test_inventory import scan, MANIFEST
    files = [ROOT / p for p in paths() if p.startswith('tests/') and p.endswith('.py')]
    actual = scan(files)
    recorded = json.loads(MANIFEST.read_text(encoding='utf-8'))
    changed = {p.relative_to(ROOT).as_posix() for p in files}
    assert actual.keys() == {node for node in recorded if node.partition('::')[0] in changed}
    for node, entry in actual.items():
        assert entry['fingerprint'] == recorded[node]['fingerprint'], node
        assert entry['calls'] == recorded[node]['calls'], node
