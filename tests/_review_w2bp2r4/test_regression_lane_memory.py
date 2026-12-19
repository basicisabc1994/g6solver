"""Lane assertions unchanged, explicit memory record fixture avoids synthetic git commits.

This is regression evidence, not reviewer-written findings or disk integration evidence.
The real-stop end-to-end test still needs its original git fixture and is not copied.
"""
import pytest
from g6.harness import trained_route
from tests._review_w2bp2r4.test_adversarial import rig as memory_rig  # noqa: F401
from tests.harness import test_w2b_part2 as original
from tests.harness.test_w2b_part2 import mounted  # noqa: F401


@pytest.fixture
def rig(memory_rig, monkeypatch):
    monkeypatch.setattr(trained_route, "source", lambda: None)
    return memory_rig


for name in dir(original):
    if name.startswith("test_") and name != "test_through_the_real_stop_review_the_reply_names_the_trained_route":
        globals()[name] = getattr(original, name)
