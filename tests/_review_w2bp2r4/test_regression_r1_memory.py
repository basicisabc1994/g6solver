"""Review-1 assertions unchanged; memory fixture explicitly substitutes for its git/disk fixture.
Regression evidence only. The separate disk-binding diagnostic keeps its original fixture.
"""
import pytest
from g6.harness import trained_route
from tests._review_w2bp2r4.test_adversarial import rig as memory_rig  # noqa: F401
from tests._review_w2bp2r1 import test_review as original
from tests._review_w2bp2r1.test_review import mounted  # noqa: F401


@pytest.fixture
def rig(memory_rig, monkeypatch):
    monkeypatch.setattr(trained_route, "source", lambda: None)
    return memory_rig


for name in dir(original):
    if name.startswith("test_") and name != "test_disk_record_can_bind_in_this_sandbox":
        globals()[name] = getattr(original, name)
