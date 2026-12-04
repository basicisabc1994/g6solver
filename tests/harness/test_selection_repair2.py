"""Review 2: phase-specific deadline checks and admitted disk-path identity."""
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.bundles import agent_change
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


# --- review 3 ------------------------------------------------------------------------------------------------------

def test_issuer_reservation_sentences_stay_in_the_module_docstring():
    from g6.harness import patch_review

    words = " ".join(patch_review.__doc__.split())
    # repair 3 (2026-12-02): pin the issuer reservation sentence
    assert "A stated check's verdict seen in such a run reaches the issuer as ``changed_code_not_loaded``." in words
    # repair 3 (2026-12-02): pin the issuer reservation sentence
    assert ("so a failure seen between two passes reaches the issuer too, as ``changed_code_not_loaded`` when that "
            "run's complete inventory lacks the changed code; none of it decides a field.") in words


@pytest.mark.parametrize("raw, why", [
    (b"# coding: latin-1\nimport core\ncaf\xe9 = 1\n", None),
    (b"import core\n\nname = '\xff'\n", "could not be decoded as Python source (UnicodeDecodeError); not read"),
    (b"# coding: no-such-codec\nimport core\n", "could not be decoded as Python source (SyntaxError); not read"),
    (b"import core\ndef broken(:\n", "does not parse as Python (SyntaxError); its imports not read"),
], ids=["cookie", "undecodable", "unknown_cookie", "unparsable"])
def test_python_source_is_decoded_as_python_decodes_it_or_named_as_not_read(scratch, monkeypatch, raw, why):
    files = {"core.py": "", "api.py": "", "tests/test_api.py": "import api\n"}
    change = fixture_change(scratch, monkeypatch, files, changed=("core.py",))
    (scratch / "api.py").write_bytes(raw)
    selected, more = rt.derive_tests(change)
    assert selected.completed is True and more == 0
    if why is None:
        assert selected == ["tests/test_api.py"] and selected.not_read == {}
        assert selected.reasons["tests/test_api.py"] == [{"rule": "imports", "distance": 2}]
    else:
        assert selected == [] and selected.not_read == {"api.py": why}
        assert f"api.py: {why}" in rt.selection_notes(selected)


def test_an_empty_selection_with_unread_files_keeps_their_notes(monkeypatch):
    selection = rt.TestSelection({}, rt.MAX_DERIVED)
    selection.completed, selection.not_read = True, {"test_big.py": "exceeds 1000000 bytes; not read"}
    monkeypatch.setattr(rt, "checked_repo", lambda *a: Path.cwd())
    monkeypatch.setattr(rt, "change", lambda *a: SimpleNamespace(files=("calc.py",)))
    monkeypatch.setattr(rt, "derive_tests", lambda *a, **kw: (selection, 0))
    out = agent_change.run({"repo": ".", "task": "keep VALUE", "answer": "changed calc"})
    assert out.code == "G6_E_NO_TESTS" and out.completion_state == "blocked-escalated"
    assert "test_big.py: exceeds 1000000 bytes; not read" in out.notes
    assert "No test was selected" in out.summary and "not read" in out.summary
    assert "No test touches this change" not in out.summary


@pytest.mark.parametrize("loading, withheld", [
    ({}, None),
    ({"loaded_outside": {"calc": "elsewhere/calc.py"}}, "foreign_code"),
    ({"loaded_inside": {}, "loaded_complete": False}, "loading_unknown"),
], ids=["own", "foreign", "unknown"])
def test_a_base_failure_keeps_whose_code_failed(scratch, monkeypatch, loading, withheld):
    @contextmanager
    def copy(repo, **kw):
        yield scratch

    @contextmanager
    def restore(*args, **kw):
        yield

    inventory = {"loaded_complete": True, "loaded_inside": {"calc": "calc.py"}, "loaded_outside": {}, **loading}
    monkeypatch.setattr(rt, "repository_copy", copy)
    monkeypatch.setattr(rt, "_base_revision", restore)
    monkeypatch.setattr(rt, "interpreter", lambda repo: "recorded-python")
    monkeypatch.setattr(rt, "_run", lambda *a, **kw: {**result(failed=[PATH + "::test_bad"]), **inventory})
    change = rt.Change(scratch, "HEAD", "a" * 40, "a" * 40, ("calc.py",), {PATH: "import calc\n"}, {},
                       ("calc.py",), ())
    replay = rt.run_before(change, timeout_s=3)[PATH]
    assert replay["baseline"] == rt.FAILED and replay.get("baseline_withheld") == withheld
    got, _ = assessment(monkeypatch, [PATH], result(failed=[PATH + "::test_bad"]), replay=replay)
    codes = {reason["code"] for reason in got["reasons"]}
    said = any("did not pass at the base commit either" in text for text in got["unknowns"])
    assert (said, "derived_test_not_compared" in codes) == ((True, False) if withheld is None else (False, True))
