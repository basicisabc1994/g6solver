"""Read-only inventory controls for the whole committed change at 4c9bb569."""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def changed_paths():
    return subprocess.check_output(['git', '-C', str(ROOT), 'diff', '--name-only',
                                    '070c9285', '4c9bb569'], encoding='utf-8').splitlines()


def test_no_changed_source_is_certificate_bound():
    changed = [p.removeprefix('src/') for p in changed_paths() if p.startswith('src/')]
    certificates = list((ROOT / 'src').glob('**/certificate/certificate.json'))
    assert len(certificates) == 5
    for certificate in certificates:
        text = certificate.read_text(encoding='utf-8')
        assert not [p for p in changed if p in text], certificate


def test_source_inventory_covers_changed_committed_tests_through_4c9bb569():
    from tests.s16r1.test_source_test_inventory import scan, MANIFEST

    files = [ROOT / p for p in changed_paths() if p.startswith('tests/') and p.endswith('.py')]
    actual = scan(files)
    recorded = json.loads(MANIFEST.read_text(encoding='utf-8'))
    changed = {p.relative_to(ROOT).as_posix() for p in files}
    expected = {node for node in recorded if node.partition('::')[0] in changed}
    assert actual.keys() == expected
    for node, entry in actual.items():
        assert entry['fingerprint'] == recorded[node]['fingerprint'], node
        assert entry['calls'] == recorded[node]['calls'], node
