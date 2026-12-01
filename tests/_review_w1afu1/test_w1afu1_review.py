"""Review 1 of the W1a custody follow-up (194da4bb, bff54bb2). Findings with controls beside them. Self-contained."""
import ctypes
import hashlib
import os
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "docs/product_global_specs/w1_custody_contract.md"
CLOSED = {"io", "unsafe_path", "digest_mismatch"}


def sha(body):
    return hashlib.sha256(body).hexdigest()


def manifest(**changes):
    return dict(review_sha256="a" * 64, artifact_sha256="b" * 64, **changes)


def contract_text():
    return " ".join(CONTRACT.read_text(encoding="utf-8").split())


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "a-long-g6-home-name"
    path.mkdir()
    monkeypatch.setenv("G6_HOME", str(path))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.delenv("G6_PROBE_CUSTODY", raising=False)
    return path


@pytest.fixture
def session(home):
    from g6.harness.completion_hook import folder
    return folder("w1afu1-review-session")


# ---------------------------------------------------------------------------------------------------------------
# F1. Contract, rewritten sentence: "a short name, `..` or (on Windows) case variant of the two names below the home,
# once they exist, is read as that same folder (unless that folder is case-sensitive, when it is `unsafe_path`)".
# Windows's per-folder flag governs lookups of names INSIDE the flagged folder, so what decides is whether the folder
# HOLDING the name is case-sensitive, not whether the named folder ("that folder") is. Review 4's fixture flagged the
# loop folder before making the session, so both carried the flag and the two readings could not be told apart.
# ---------------------------------------------------------------------------------------------------------------
def _flag(folder, state):
    done = subprocess.run(["fsutil.exe", "file", "setCaseSensitiveInfo", str(folder), state],
                          capture_output=True, text=True)
    if done.returncode:
        pytest.skip(f"cannot set the per-folder case-sensitive flag: {done.stdout or done.stderr}")


def _flagged(folder):
    done = subprocess.run(["fsutil.exe", "file", "queryCaseSensitiveInfo", str(folder)], capture_output=True,
                          text=True)
    assert done.returncode == 0, done.stdout or done.stderr
    return "enabled" in done.stdout.lower()


windows = pytest.mark.skipif(os.name != "nt", reason="Windows per-folder case sensitivity")


@windows
def test_f1_a_variant_of_a_case_sensitive_session_in_a_plain_loop_folder_is_read_as_that_folder(session):
    # LEAD NOTE 2026-12-01 (F1, contract wording): the sentence now names the folder HOLDING the name. Here that is
    # the plain loop folder, so the session's case variant is read as the session.
    from g6.harness import probe_custody
    session.mkdir(parents=True)
    _flag(session, "enable")                        # the session is case-sensitive; the loop folder holding it is not
    assert _flagged(session) and not _flagged(session.parent)
    saved = probe_custody.save(str(session.parent / session.name.upper()), b"x", manifest())
    assert "unless the folder holding that name is case-sensitive, when it is `unsafe_path`" in contract_text()
    assert (saved.status, saved.reason) == ("saved", "none"), (saved.status, saved.reason)
    assert (session / "probe_custody").is_dir()


@windows
def test_f1_b_variant_of_a_plain_loop_folder_in_a_case_sensitive_home_is_unsafe_path(session, home):
    # LEAD NOTE 2026-12-01 (F1, contract wording): the home holds the loop folder's name and is case-sensitive, so
    # the loop folder's case variant is `unsafe_path`, as the reworded sentence says.
    from g6.harness import probe_custody
    _flag(home, "enable")                           # the home (holding the loop's name) is case-sensitive
    session.parent.mkdir()
    _flag(session.parent, "disable")
    session.mkdir()
    assert _flagged(home) and not _flagged(session.parent)
    saved = probe_custody.save(str(home / "COMPLETION_LOOP" / session.name), b"x", manifest())
    assert "unless the folder holding that name is case-sensitive, when it is `unsafe_path`" in contract_text()
    assert (saved.status, saved.reason) == ("error", "unsafe_path"), (saved.status, saved.reason)


@windows
def test_f1_c_dotdot_into_a_case_sensitive_session_folder_is_read_as_that_folder(session):
    # LEAD NOTE 2026-12-01 (F1, contract wording): the reworded sentence limits the case-sensitive exception to case
    # variants; `..` of an existing name is read as that same folder in a case-sensitive folder too.
    from g6.harness import probe_custody
    session.parent.mkdir(parents=True)
    _flag(session.parent, "enable")
    session.mkdir()                                 # made inside a flagged folder: inherits the flag
    assert _flagged(session.parent) and _flagged(session)
    alias = str(session) + os.sep + ".." + os.sep + session.name
    saved = probe_custody.save(alias, b"x", manifest())
    assert (saved.status, saved.reason) == ("saved", "none"), (saved.status, saved.reason)
    assert "a short name or `..` of the two names below the home, once they exist, is read as that same folder" in (
        contract_text())


@windows
def test_f1_control_review_4_setup_both_flagged_variant_is_unsafe_path_and_exact_is_saved(session):
    from g6.harness import probe_custody
    session.parent.mkdir(parents=True)
    _flag(session.parent, "enable")
    session.mkdir()
    assert _flagged(session.parent) and _flagged(session)
    variant = probe_custody.save(str(session.parent / session.name.upper()), b"x", manifest())
    assert (variant.status, variant.reason) == ("error", "unsafe_path")
    assert not (session / "probe_custody").exists()
    exact = probe_custody.save(str(session), b"x", manifest())
    assert (exact.status, exact.reason) == ("saved", "none")


@windows
def test_f1_control_a_variant_of_the_loop_in_a_plain_home_is_read_as_that_folder(session, home):
    from g6.harness import probe_custody
    session.mkdir(parents=True)
    assert not _flagged(home) and not _flagged(session.parent)
    saved = probe_custody.save(str(home / "COMPLETION_LOOP" / session.name), b"x", manifest())
    assert (saved.status, saved.reason) == ("saved", "none")
    assert (session / "probe_custody").is_dir()


def _short(path):
    buffer = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024):
        return None
    return Path(buffer.value)


@windows
def test_f1_d_a_short_name_of_a_case_sensitive_session_is_read_as_that_folder(session):
    # LEAD NOTE 2026-12-01 (F1, contract wording): as F1-c, for a short name in a case-sensitive folder.
    from g6.harness import probe_custody
    session.parent.mkdir(parents=True)
    _flag(session.parent, "enable")
    session.mkdir()
    short = _short(session)
    if short is None or short.name == session.name:
        pytest.skip("no 8.3 name made inside a case-sensitive folder")
    saved = probe_custody.save(str(session.parent / short.name), b"x", manifest())
    assert (saved.status, saved.reason) == ("saved", "none"), (short.name, saved.status, saved.reason)
    # LEAD NOTE 2026-12-01 (follow-up review 2, G4): tie the short-name clause to what this node observed.
    assert "a short name or `..` of the two names below the home, once they exist, is read as that same folder" in (
        contract_text())


# ---------------------------------------------------------------------------------------------------------------
# F2. The other `_reason` call: load's handler (probe_custody.py:264-265) calls `_reason(exc)` unguarded, and its
# tuple lets any other class through. The contract: "On refusal it raises only `ValueError` with `unsafe_path`,
# `digest_mismatch` or `io`". The host supplies `folder`; a PathLike whose __fspath__ raises is read at Path(folder).
# ---------------------------------------------------------------------------------------------------------------
class TextlessValueError(ValueError):
    def __str__(self):
        return 1


class HostFolder:
    def __init__(self, error):
        self.error = error

    def __fspath__(self):
        raise self.error


def _load_outcome(folder):
    from g6.harness import probe_custody
    try:
        probe_custody.load(folder, "a" * 64)
    except ValueError as exc:
        return ("ValueError", str(exc))
    except BaseException as exc:  # noqa: BLE001 - the finding is what escapes
        return (type(exc).__name__, "")
    return ("returned", "")


@pytest.mark.parametrize("error", [TextlessValueError("x"), RuntimeError("host")], ids=["textless", "runtime"])
def test_f2_load_raises_only_a_closed_valueerror_for_a_host_folder_that_raises(home, error):
    outcome = _load_outcome(HostFolder(error))
    assert outcome[0] == "ValueError" and outcome[1] in CLOSED, outcome


@pytest.mark.parametrize("error,reason", [(ValueError("x"), "io"), (OSError("x"), "io"),
                                          (TypeError("x"), "io")])
def test_f2_control_ordinary_host_folder_errors_give_a_closed_valueerror(home, error, reason):
    assert _load_outcome(HostFolder(error)) == ("ValueError", reason)


def test_f2_control_the_same_host_folders_never_make_save_raise(home):
    from g6.harness import probe_custody
    for error in (TextlessValueError("x"), RuntimeError("host")):
        saved = probe_custody.save(HostFolder(error), b"x", manifest())
        assert (saved.status, saved.reason, saved.artifact_sha256) == ("error", "io", "b" * 64)


# ---------------------------------------------------------------------------------------------------------------
# Interrupts from the new inner handler and from inside the lock: they propagate (expected to pass; these kill the
# mutant "inner handler catches BaseException", which the committed follow-up test does not reach).
# ---------------------------------------------------------------------------------------------------------------
class HostManifest(dict):
    def __init__(self, key, error, **extra):
        super().__init__(review_sha256="a" * 64, artifact_sha256="b" * 64, **extra)
        self.key, self.error = key, error

    def get(self, key, default=None):
        if key == self.key:
            raise self.error
        return super().get(key, default)


def _interrupting_text(interrupt):
    class Interrupting(ValueError):
        def __str__(self):
            raise interrupt
    return Interrupting


def _interrupting_class(interrupt):
    class Interrupting(Exception):
        @property
        def __class__(self):
            raise interrupt
    return Interrupting


@pytest.mark.parametrize("make", [_interrupting_text, _interrupting_class], ids=["str", "class"])
@pytest.mark.parametrize("kind", [KeyboardInterrupt, SystemExit])
def test_s1_an_interrupt_raised_while_reading_the_host_exception_propagates(home, make, kind):
    from g6.harness import probe_custody
    interrupt = kind("while reading")
    error = make(interrupt)("host failure")
    with pytest.raises(kind) as raised:
        probe_custody.save(None, b"x", HostManifest("sources", error))
    assert raised.value is interrupt


class SecondItems(Mapping):
    """Answers items() once, then raises: the second call is inside the lock (save line 195)."""

    def __init__(self, data, error):
        self._data, self._error, self._calls = dict(data), error, 0

    def __getitem__(self, key):
        return self._data[key]

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)

    def items(self):
        self._calls += 1
        if self._calls > 1:
            raise self._error
        return self._data.items()


@pytest.mark.parametrize("kind", [KeyboardInterrupt, SystemExit])
def test_s2_an_interrupt_inside_the_lock_propagates_and_releases_it(session, kind):
    from g6.harness import probe_custody
    interrupt = kind("inside the lock")
    with pytest.raises(kind) as raised:
        probe_custody.save(session, b"x", manifest(outputs=SecondItems({"o": b"out"}, interrupt)))
    assert raised.value is interrupt
    started = time.monotonic()
    again = probe_custody.save(session, b"x", manifest(outputs={"o": b"out"}))
    assert (again.status, again.reason) == ("saved", "none")
    assert time.monotonic() - started < 4


# ---------------------------------------------------------------------------------------------------------------
# Closed answers for odd host exceptions read by the new guard (expected to pass).
# ---------------------------------------------------------------------------------------------------------------
class EqRaises(str):
    def __eq__(self, other):
        class Truthless:
            def __bool__(self):
                raise RuntimeError("no truth")
        return Truthless()

    __hash__ = str.__hash__


class OddText(ValueError):
    def __str__(self):
        return EqRaises("digest_mismatch")


class RecursiveText(ValueError):
    def __str__(self):
        return str(self)


class LookupText(ValueError):
    def __str__(self):
        raise KeyError("host text table")


class SpoofsRefusal(Exception):
    @property
    def __class__(self):
        from g6.core.storage import PathRefused
        return PathRefused


@pytest.mark.parametrize("error,reason", [(OddText("x"), "io"), (RecursiveText("x"), "io"),
                                          (LookupText("x"), "io"), (SpoofsRefusal("x"), "unsafe_path")],
                         ids=["truthless-eq", "recursive-str", "lookup-str", "spoofed-class"])
def test_s3_odd_host_exceptions_give_a_closed_reason(home, error, reason):
    from g6.harness import probe_custody
    saved = probe_custody.save(None, b"x", HostManifest("sources", error))
    assert (saved.status, saved.reason, saved.artifact_sha256) == ("error", reason, "b" * 64)
    assert saved.reason in CLOSED


# ---------------------------------------------------------------------------------------------------------------
# The widened Limit, both arms, on Windows (expected to pass).
# ---------------------------------------------------------------------------------------------------------------
def test_s4_the_limit_sentence_is_the_same_in_the_docstring_and_the_contract():
    from g6.harness import probe_custody
    sentence = ("Limit: a review whose reservation was interrupted between the index's two writes keeps no further "
                "custody; its later saves answer `io` (first reservation) or `digest_mismatch` (a later one).")
    assert sentence in probe_custody.__doc__ and sentence in CONTRACT.read_text(encoding="utf-8")
