"""A link created entirely inside the review's own scratch area."""
from pathlib import Path
from uuid import uuid4

from g6.coding_agent_gate import Evidence
from g6.coding_agent_gate.references import check_references


def test_a_named_link_cannot_escape_the_supplied_root():
    area = Path(__file__).resolve().parents[2] / '.review' / 'mut' / ('link-' + uuid4().hex)
    scope = area / 'scope'
    scope.mkdir(parents=True)
    outside = area / 'outside.py'
    outside.write_text('VALUE = 1\n', encoding='utf-8')
    link = scope / 'named.py'
    link.symlink_to(outside)
    assert check_references([Evidence('file', 'named.py')], repo_root=str(scope), paths=None) == (['named.py'], [])


def test_a_regular_named_file_inside_root_control():
    area = Path(__file__).resolve().parents[2] / '.review' / 'mut' / ('plain-' + uuid4().hex)
    area.mkdir(parents=True)
    (area / 'named.py').write_text('VALUE = 1\n', encoding='utf-8')
    assert check_references([Evidence('file', 'named.py')], repo_root=str(area), paths=None) == ([], [])
