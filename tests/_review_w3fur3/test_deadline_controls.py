"""Non-candidate controls for clock sampling order, expiry and copy-to-revision joins."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from g6.harness import completion_loop as loop


@pytest.mark.parametrize("offset", [0.0, 10_000.0])
@pytest.mark.parametrize("cost", [0.0, 2.0, 40.0])
def test_copy_conversion_samples_monotonic_first_and_never_adds_read_cost(tmp_path, monkeypatch, offset, cost):
    now, ends = [100.0], []
    monkeypatch.setattr(loop.time, "monotonic", lambda: offset + now[0])

    def clock():
        now[0] += cost
        return now[0]

    monkeypatch.setattr(loop, "_clock", clock)

    @contextmanager
    def copy(*a, **kwargs):
        ends.append(kwargs["deadline"])
        yield tmp_path

    @contextmanager
    def revision(change, copy, deadline, **kwargs):
        ends.append(deadline)
        yield

    monkeypatch.setattr(loop.repo_tests, "repository_copy", copy)
    monkeypatch.setattr(loop.repo_tests, "_base_revision", revision)
    with loop._base_copy(SimpleNamespace(repo=tmp_path, base_commit="base"), 30, deadline=130):
        pass
    assert ends == [offset + 130 - cost] * 2
    assert all(end <= offset + 130 for end in ends)
    if cost == 40:
        assert ends[0] < offset + now[0], "negative remainder must stay expired, never clamp to a fresh allowance"
