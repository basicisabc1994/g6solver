import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    known_limits = {
        "tests/_review_w2bfu6own/test_marker_fault_after_cancelled_start.py::test_marker_fault_after_cancelled_newer_start_is_not_sticky",
    }
    whole_file_requested = any(
        "::" not in argument and "test_marker_fault_after_cancelled_start.py" in argument
        for argument in config.args
    )
    if whole_file_requested:
        missing = known_limits - {item.nodeid for item in items}
        if missing:
            raise pytest.UsageError("Missing expected review nodes:\n" + "\n".join(sorted(missing)))

    for item in items:
        if item.nodeid in known_limits:
            item.add_marker(
                pytest.mark.xfail(
                    strict=True,
                    reason="known limit (L1, direct API only): a marker fault after a cancelled newer start is a sticky refusal",
                )
            )


@pytest.fixture(autouse=True)
def unmount():
    yield
    from g6.harness import question_transport as qt

    qt.mount(None)
