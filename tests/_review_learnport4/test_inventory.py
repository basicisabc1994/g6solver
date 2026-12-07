"""The existing consumer census must account for repair 3's new receipt reads."""
from pathlib import Path

from g6.workforce import repo_tests
from tests.efu4.test_nothing_established_inventory import CLASSIFIED, scan


def test_new_receipt_filter_is_in_the_report_consumer_inventory():
    found = scan(Path(repo_tests.__file__).parents[1])
    assert ('workforce/receipt_store.py', 'lookup_learning') in found
    assert set(found) <= set(CLASSIFIED), sorted(set(found) - set(CLASSIFIED))


def test_control_existing_learning_consumers_are_classified():
    assert ('workforce/repo_tests.py', '_learning_binding') in CLASSIFIED
    assert ('harness/outcome_history.py', '_status') in CLASSIFIED
