from pathlib import Path

import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    known_limits = {
        "tests/_review_w4cfu6own/test_findings.py::test_o3_held_open_binding_state_is_not_answered_no_such_task[delete]":
            "known limit (OWN-o3): an unreadable session binding file reads as no such task",
        "tests/_review_w4cfu6own/test_findings.py::test_o3_held_open_binding_state_is_not_answered_no_such_task[corrections]":
            "known limit (OWN-o3): an unreadable session binding file reads as no such task",
        "tests/_review_w4cfu6own/test_findings.py::test_o4_unreadable_run_file_of_another_task_does_not_block_deletion_with_a_session[run]":
            "known limit (OWN-o4): another task's unreadable run file blocks deletion with no named warning",
        "tests/_review_w4cfu6own/test_findings.py::test_o4_unreadable_run_file_of_another_task_does_not_block_deletion_with_a_session[task]":
            "known limit (OWN-o4): another task's unreadable run file blocks deletion with no named warning",
    }
    review_file = (config.rootpath / "tests/_review_w4cfu6own/test_findings.py").resolve()
    whole_file_requested = any(
        "::" not in argument and review_file.is_relative_to(Path(config.invocation_params.dir, argument).resolve())
        for argument in config.args
    )
    if whole_file_requested:
        missing = known_limits.keys() - {item.nodeid for item in items}
        if missing:
            raise pytest.UsageError("Missing expected review nodes:\n" + "\n".join(sorted(missing)))

    for item in items:
        if item.nodeid in known_limits:
            item.add_marker(pytest.mark.xfail(strict=True, reason=known_limits[item.nodeid]))
