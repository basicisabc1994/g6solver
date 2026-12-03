"""Read-only inventory derivation; no repository fixture or generated files."""
import json
from pathlib import Path

from tests.repair_question6.test_reply_inventory import return_paths


def test_reply_path_inventory_matches_current_source_control():
    root = Path(__file__).resolve().parents[2]
    inventory = json.loads((root / 'tests/repair_question6/reply_paths.json').read_text(encoding='utf-8'))
    for path, expected in inventory.items():
        only = ({'reviewed', 'bound'} if path.endswith('/behaviour.py') else
                {'g6_review_patch'} if path.endswith('/__init__.py') else None)
        assert return_paths((root / path).read_text(encoding='utf-8'), only) == expected, path
