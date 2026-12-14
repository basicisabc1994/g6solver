from pathlib import Path

import pytest

_FILE = "tests/_review_w2bfu6own/test_marker_fault_after_cancelled_start.py"


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    known_limits = {
        f"{_FILE}::test_marker_fault_after_cancelled_newer_start_is_not_sticky":
            "known limit (L1, direct API only): a marker fault after a cancelled newer start is a sticky refusal",
    }
    review_file = (config.rootpath / _FILE).resolve()
    whole_file_requested = any(
        "::" not in argument and review_file.is_relative_to(Path(config.invocation_params.dir, argument).resolve())
        for argument in config.args
    )
    if whole_file_requested:
        missing = set(known_limits) - {item.nodeid for item in items}
        if missing:
            raise pytest.UsageError("Missing expected review nodes:\n" + "\n".join(sorted(missing)))

    for item in items:
        reason = known_limits.get(item.nodeid)
        if reason:
            item.add_marker(pytest.mark.xfail(strict=True, reason=reason))


@pytest.fixture(autouse=True)
def unmount():
    yield
    from g6.harness import question_transport as qt

    qt.mount(None)
