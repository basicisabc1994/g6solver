# SPDX-License-Identifier: Apache-2.0
"""One complete fault-matrix node, isolated for the per-file time limit."""
import pytest

from tests.core.test_expose_inert_fu2_repair3 import (
    every_save_and_recovery_line,
    setup as _setup,
)


@pytest.fixture
def setup(monkeypatch):
    return _setup.__wrapped__(monkeypatch)


@pytest.mark.parametrize("fault", [KeyboardInterrupt])
@pytest.mark.parametrize("second", [False])
def test_every_save_and_recovery_line(monkeypatch, setup, tmp_path, fault, second):
    every_save_and_recovery_line(monkeypatch, setup, tmp_path, fault, second)
