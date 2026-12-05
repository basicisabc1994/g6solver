"""Check only committed changed test files, excluding reviewer-created evidence."""
import json
import subprocess
from pathlib import Path


def test_changed_committed_source_inventory():
    from tests.s16r1.test_source_test_inventory import scan, MANIFEST

    root = Path(__file__).resolve().parents[2]
    changed = subprocess.check_output(["git", "-C", str(root), "diff", "--name-only",
                                       "070c9285", "43f72aca"], encoding="utf-8").splitlines()
    files = [root / p for p in changed if p.startswith("tests/") and p.endswith(".py")]
    recorded = json.loads(MANIFEST.read_text(encoding="utf-8"))
    actual = scan(files)
    assert actual
    expected_nodes = {node for node in recorded if node.partition("::")[0] in {
        p.relative_to(root).as_posix() for p in files}}
    assert actual.keys() == expected_nodes
    for node, case in actual.items():
        assert recorded[node]["fingerprint"] == case["fingerprint"], node
        assert recorded[node]["calls"] == case["calls"], node


def test_no_changed_source_is_certificate_bound():
    root = Path(__file__).resolve().parents[2]
    paths = subprocess.check_output(["git", "-C", str(root), "diff", "--name-only",
                                     "070c9285", "43f72aca"], encoding="utf-8").splitlines()
    source = [p.removeprefix("src/") for p in paths if p.startswith("src/")]
    certificates = list((root / "src").glob("**/certificate/certificate.json"))
    assert len(certificates) == 5
    for certificate in certificates:
        body = certificate.read_text(encoding="utf-8")
        assert not [p for p in source if p in body], str(certificate)
