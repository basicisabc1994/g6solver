"""Check committed changes through the reviewed tip, excluding new reviewer files."""
import json
import subprocess
from pathlib import Path


def test_inventory_covers_every_changed_committed_test_at_tip():
    from tests.s16r1.test_source_test_inventory import scan, MANIFEST

    root = Path(__file__).resolve().parents[2]
    paths = subprocess.check_output(['git', '-C', str(root), 'diff', '--name-only',
                                     '070c9285', 'd6de6ed6'], encoding='utf-8').splitlines()
    files = [root / p for p in paths if p.startswith('tests/') and p.endswith('.py')]
    actual = scan(files)
    recorded = json.loads(MANIFEST.read_text(encoding='utf-8'))
    changed = {p.relative_to(root).as_posix() for p in files}
    expected = {key for key in recorded if key.partition('::')[0] in changed}
    assert actual.keys() == expected
    for key, value in actual.items():
        assert value['fingerprint'] == recorded[key]['fingerprint'], key
        assert value['calls'] == recorded[key]['calls'], key
