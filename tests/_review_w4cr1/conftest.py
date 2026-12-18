"""Known limits: each node below fails on purpose and is held strict, so the run fails the moment it passes."""
from pathlib import Path

import pytest

KNOWN_LIMITS = {
    ("test_w4cr1_probes.py", "test_a_receipt_written_without_the_dialog_is_not_recorded_as_a_persons_approval"):
        "known limit (limit-improvement-approval-same-user): a process running as your user can write an approval "
        "receipt straight into the local ledger; G6 records who approved but cannot authenticate it",
}


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    here = Path(__file__).parent
    seen = {(item.path.name, getattr(item, "originalname", item.name)) for item in items if item.path.parent == here}
    if seen and all("::" not in argument for argument in config.args):
        missing = {key for key in KNOWN_LIMITS if key[0] in {name for name, _ in seen}} - seen
        if missing:
            raise pytest.UsageError("Missing expected review nodes:\n" + "\n".join(sorted("::".join(k) for k in missing)))
    for item in items:
        reason = KNOWN_LIMITS.get((item.path.name, getattr(item, "originalname", item.name)))
        if item.path.parent == here and reason:
            item.add_marker(pytest.mark.xfail(strict=True, raises=AssertionError, reason=reason))
