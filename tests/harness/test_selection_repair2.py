"""Review 2: phase-specific deadline checks and admitted disk-path identity."""
from collections import deque
from types import SimpleNamespace

import pytest

from g6.workforce import repo_tests as rt, verify
from tests.harness.test_patch_review import result
from tests.harness.test_selection_repair1 import PATH, assessment, scratch as scratch, write
from tests.workforce.test_tests_touched import fixture_change


@pytest.mark.parametrize("baseline", ["timed_out", "crashed", "run_inconsistent", "untrusted", "future_verdict"])
def test_unestablished_base_result_requires_comparison(monkeypatch, baseline):
    got, _ = assessment(monkeypatch, [PATH], result(failed=[PATH + "::test_bad"]),
                        replay={"verdict": "not_run", "baseline": baseline})
    assert "derived_test_not_compared" in {reason["code"] for reason in got["reasons"]}
    assert not any("did not pass at the base commit either" in text for text in got["unknowns"])


@pytest.mark.parametrize("baseline", [rt.FAILED, "collection_error"])
def test_established_base_failure_stays_an_unknown(monkeypatch, baseline):
    got, _ = assessment(monkeypatch, [PATH], result(failed=[PATH + "::test_bad"]),
                        replay={"verdict": "not_run", "baseline": baseline})
    assert got["outcome"] == "supported_within_scope"
    assert any("did not pass at the base commit either" in text for text in got["unknowns"])


def test_clock_expires_at_breadth_first_reach(scratch, monkeypatch):
    files = {"core.py": "", "tests/test_api.py": "import core\n"}
    write(scratch, files)
    assert "tests/test_api.py" in verify.test_selection(scratch, ["core.py"], candidates=list(files))
    clock = {"expired": False, "entered": False}

    class ReachQueue(deque):
        def __init__(self, items):
            super().__init__(items)
            clock.update(expired=True, entered=True)

        def popleft(self):
            # A missing check must not be rescued by a later phase's check.
            clock["expired"] = False
            return super().popleft()

    monkeypatch.setattr(verify, "deque", ReachQueue)
    selected = verify.test_selection(scratch, ["core.py"], candidates=list(files),
                                     time_up=lambda: clock["expired"])
    assert clock["entered"]
    assert selected is None


def test_clock_expires_at_name_match(scratch, monkeypatch):
    files = {"core.py": "", "tests/test_words.py": "# core\n"}
    write(scratch, files)
    assert "tests/test_words.py" in verify.test_selection(scratch, ["core.py"], candidates=list(files))
    clock = {"expired": False, "entered": False}
    real_re = verify.re

    def compile_pattern(pattern):
        compiled = real_re.compile(pattern)
        clock.update(expired=True, entered=True)

        def search(text):
            clock["expired"] = False
            return compiled.search(text)

        return SimpleNamespace(search=search)

    monkeypatch.setattr(verify, "re", SimpleNamespace(compile=compile_pattern, escape=real_re.escape))
    selected = verify.test_selection(scratch, ["core.py"], candidates=list(files),
                                     time_up=lambda: clock["expired"])
    assert clock["entered"]
    assert selected is None


def test_interrupted_selection_discards_oversized_file_notes(scratch, monkeypatch):
    files = {"a_big.py": "#" * 1_000_001, "core.py": "", "tests/test_api.py": "import core\n"}
    change = fixture_change(scratch, monkeypatch, files, changed=("core.py",))
    full, _ = rt.derive_tests(change)
    assert full.not_read == {"a_big.py": "exceeds 1000000 bytes; not read"}
    clock = {"expired": False}
    opened = []

    def reader(path):
        opened.append(path.name)
        clock["expired"] = True
        return path.read_text(encoding="utf-8")

    selected, more = rt.derive_tests(change, read_file=reader, time_up=lambda: clock["expired"])
    assert opened == ["core.py"]
    assert selected == [] and more == 0 and selected.completed is False
    assert selected.not_read == {}


def test_reader_opens_the_admitted_disk_path(scratch, monkeypatch):
    files = {"core.py": "", "tests/test_api.py": "# no dependency\n"}
    change = fixture_change(scratch, monkeypatch, files, changed=("core.py",))
    admitted = scratch / "admitted" / "test_api.py"
    write(scratch, {"admitted/test_api.py": "import core\n"})
    real_disk = rt._disk
    monkeypatch.setattr(rt, "_disk", lambda repo, rel: admitted if rel == "tests/test_api.py" else real_disk(repo, rel))
    opened = []

    def reader(path):
        opened.append(path)
        return path.read_text(encoding="utf-8")

    selected, more = rt.derive_tests(change, read_file=reader)
    assert opened == [scratch / "core.py", admitted]
    assert selected == ["tests/test_api.py"] and more == 0
