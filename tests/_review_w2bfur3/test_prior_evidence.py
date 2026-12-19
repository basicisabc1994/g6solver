"""Run unchanged snapshot-owned regression evidence using local temp fixtures.

These imports are regression evidence, not new review-3 findings.
"""
import pytest

pytest.importorskip("tests.harness.test_stop_ask_fu_repair2", reason="repair-2 evidence is absent in this revision")

from tests.harness.test_stop_ask_fu_repair1 import *  # noqa: F403
from tests.harness.test_stop_ask_fu_repair2 import *  # noqa: F403
from tests._review_w2bfur2.test_control_paths import *  # noqa: F403
from tests._review_w2bfur2.test_restore import *  # noqa: F403
from tests._review_w2bfur2.test_send_entry import *  # noqa: F403
