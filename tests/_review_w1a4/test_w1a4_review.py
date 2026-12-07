"""Review 4 of W1a (2ebdf819): save catches Exception; the rewritten case-variant sentence. Self-contained."""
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
    return folder("w1a4-review-session")


class HostMapping(Mapping):
    def __init__(self, data, fail=None, error=None):
        self._data, self._fail, self._error = dict(data), fail, error

    def __getitem__(self, key):
        return self._data[key]

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)

    def items(self):
        if self._fail == "items":
            raise self._error
        return self._data.items()


def _outcome(call):
    try:
        saved = call()
    except BaseException as exc:  # noqa: BLE001 - the finding is that something escapes
        return f"raised {type(exc).__name__}"
    return (saved.status, saved.reason)


# ---------------------------------------------------------------------------------------------------------------
# R4-1. K13 "save never raises": the new handler calls _reason(exc), which reads str(exc) for a ValueError and
# isinstance(exc, PathRefused). A host object's own exception can raise from either, inside the handler.
# ---------------------------------------------------------------------------------------------------------------
class TextlessValueError(ValueError):
    def __str__(self):
        return 1  # str() then raises TypeError: __str__ returned non-string


class ClassRaising(Exception):
    @property
    def __class__(self):
        raise RuntimeError("host exception hides its class")


@pytest.mark.parametrize("make", [TextlessValueError, ClassRaising], ids=["str", "class"])
def test_r4_1_save_never_raises_for_a_host_exception_that_raises_when_read(session, make):
    from g6.harness import probe_custody
    error = make("x")
    outcome = _outcome(lambda: probe_custody.save(session, b"x", manifest(sources=HostMapping({"a": b"1"}, "items",
                                                                                              error))))
    assert outcome == ("error", "io"), outcome


@pytest.mark.parametrize("error,reason", [
    (RuntimeError("busy"), "io"),                     # the commit's fix: a class outside the old tuple
    (ValueError("planted"), "io"),
    (type("PlainValueError", (ValueError,), {})("x"), "io"),
    (ValueError("digest_mismatch"), "digest_mismatch"),  # a closed reason chosen by the host's text (review 3)
])
def test_r4_1_control_ordinary_host_exceptions_get_a_closed_reason(session, error, reason):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"x", manifest(sources=HostMapping({"a": b"1"}, "items", error)))
    assert (saved.status, saved.reason, saved.artifact_sha256) == ("error", reason, "b" * 64)
    assert not (session / "probe_custody" / "blobs").exists()


# ---------------------------------------------------------------------------------------------------------------
# R4-2. A failure after the lock (an exception outside the old tuple, mid-publication) answers io; the lock is
# released, the index and its completion digest agree, the partial blob is not loadable, and the next save works.
# (Expected to pass: what catching Exception must not hide.)
# ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("fail_at", [1, 2, 3, 4])
def test_r4_2_a_failure_mid_publication_is_io_and_leaves_custody_consistent(session, monkeypatch, fail_at):
    from g6.harness import probe_custody
    real, calls = probe_custody._publish, []

    def publish(root, path, body):
        calls.append(path)
        if len(calls) == fail_at:
            raise RuntimeError("planted after the lock")
        return real(root, path, body)

    monkeypatch.setattr(probe_custody, "_publish", publish)
    given = manifest(sources={"s/a.py": b"source"}, outputs={"o": b"out"})
    saved = probe_custody.save(session, b"check", given)
    assert (saved.status, saved.reason, saved.artifact_sha256) == ("error", "io", "b" * 64)
    assert (saved.manifest_sha256, saved.source_bytes, saved.artifacts) == (sha(b""), 0, 0)
    custody = session / "probe_custody"
    index = custody / ("a" * 64 + ".json")
    if fail_at > 1:  # the reservation was published whole: bytes and completion digest agree
        assert index.with_suffix(".sha256").read_text(encoding="ascii") == sha(index.read_bytes())
    else:
        assert not index.exists()
    assert not (custody / "manifests").exists()
    with pytest.raises(ValueError, match="^io$"):
        probe_custody.load(session, sha(b"check"))
    monkeypatch.setattr(probe_custody, "_publish", real)
    started = time.monotonic()
    again = probe_custody.save(session, b"check", given)
    assert (again.status, again.reason) == ("saved", "none")
    assert time.monotonic() - started < 4, "the lock was still held"
    assert probe_custody.load(session, sha(b"check")) == b"check"


# ---------------------------------------------------------------------------------------------------------------
# R4-5 (pre-existing, outside this commit's lines). The contract's Limit names only the FIRST reservation:
# "a review whose first reservation was interrupted between its two writes keeps no further custody; later saves
# for that review answer `io`". A LATER reservation interrupted between its two writes (index bytes replaced, the
# completion digest not yet) also ends the review's custody, and later saves answer digest_mismatch, not io.
# ---------------------------------------------------------------------------------------------------------------
def _interrupt_index_write(monkeypatch, probe_custody):
    real = probe_custody.write_retained

    def write(path, body):
        if path.suffix == ".json" and path.parent.name == "probe_custody":
            path.with_name(path.name + ".new").write_bytes(body)
            os.replace(path.with_name(path.name + ".new"), path)   # content replaced, digest not yet
            raise RuntimeError("interrupted between the index's two writes")
        return real(path, body)

    monkeypatch.setattr(probe_custody, "write_retained", write)
    return real


def test_r4_5_a_later_reservation_interrupted_between_its_two_writes_ends_custody_as_the_limit_states(session,
                                                                                                         monkeypatch):
    # LEAD NOTE 2026-12-01 (ruling R4-6, a Limit): the code is unchanged; the Limit now states that a later
    # reservation interrupted this way also ends custody, its later saves answering `digest_mismatch`.
    from g6.harness import probe_custody
    assert probe_custody.save(session, b"one", manifest()).status == "saved"
    real = _interrupt_index_write(monkeypatch, probe_custody)
    interrupted = probe_custody.save(session, b"two", manifest())
    assert (interrupted.status, interrupted.reason) == ("error", "io")
    monkeypatch.setattr(probe_custody, "write_retained", real)
    later = probe_custody.save(session, b"three", manifest())
    assert (later.status, later.reason) == ("error", "digest_mismatch"), (later.status, later.reason)
    assert ("its later saves answer `io` (first reservation) or `digest_mismatch` (a later one)."
            in " ".join(CONTRACT.read_text(encoding="utf-8").split()))


def test_r4_5_control_the_first_reservation_interrupted_leaves_later_saves_io_as_the_limit_states(session,
                                                                                                  monkeypatch):
    from g6.harness import probe_custody
    real = _interrupt_index_write(monkeypatch, probe_custody)
    interrupted = probe_custody.save(session, b"two", manifest())
    assert (interrupted.status, interrupted.reason) == ("error", "io")
    monkeypatch.setattr(probe_custody, "write_retained", real)
    later = probe_custody.save(session, b"three", manifest())
    assert (later.status, later.reason) == ("error", "io")


# ---------------------------------------------------------------------------------------------------------------
# R4-3. Contract sentence 1 (rewritten): "a short name, `..` or (on Windows) case variant of the two names below the
# home, once they exist, is read as that same folder. A case variant of a session folder not yet made is
# `unsafe_path`". The spelling home/COMPLETION_LOOP/<hex> with the loop folder made and the session not yet made
# is a case variant of a session folder not yet made, and the code saves it.
# ---------------------------------------------------------------------------------------------------------------
@pytest.mark.skipif(os.name != "nt", reason="Windows: case-insensitive names")
def test_r4_3_the_loop_name_variant_with_the_exact_session_name_is_saved_as_the_contract_states(session, home):
    # LEAD NOTE 2026-12-01 (ruling R4-2, wording): the loop folder exists, so its case variant is read as that
    # folder; the session name is spelled exactly, so it is no case variant. The contract now says "A case variant
    # of a name not yet made is `unsafe_path`", which this spelling is not: it is saved into the real session.
    from g6.harness import probe_custody
    session.parent.mkdir(parents=True)
    assert not session.exists()
    alias = home / "COMPLETION_LOOP" / session.name
    saved = probe_custody.save(str(alias), b"x", manifest())
    assert (saved.status, saved.reason) == ("saved", "none"), (saved.status, saved.reason, session.exists())
    assert session.is_dir()
    assert "A case variant of a name not yet made is `unsafe_path`" in " ".join(
        CONTRACT.read_text(encoding="utf-8").split())


@pytest.mark.skipif(os.name != "nt", reason="Windows: case-insensitive names")
def test_r4_3_control_the_loop_variant_of_a_folder_with_no_loop_yet_is_unsafe_path(session, home):
    from g6.harness import probe_custody
    assert not session.parent.exists()
    saved = probe_custody.save(str(home / "COMPLETION_LOOP" / session.name), b"x", manifest())
    assert (saved.status, saved.reason) == ("error", "unsafe_path")
    assert not session.parent.exists()


# ---------------------------------------------------------------------------------------------------------------
# R4-4. Same sentence, "(on Windows) case variant of the two names below the home, once they exist, is read as that
# same folder": not in a folder carrying Windows's per-folder case-sensitive flag (any user may set it on an empty
# folder they own). The variant is refused (unsafe_path): the outcome is safe, the sentence is not true there.
# ---------------------------------------------------------------------------------------------------------------
def _case_sensitive(folder):
    done = subprocess.run(["fsutil.exe", "file", "setCaseSensitiveInfo", str(folder), "enable"],
                          capture_output=True, text=True)
    if done.returncode:
        pytest.skip(f"cannot set the per-folder case-sensitive flag: {done.stdout or done.stderr}")


@pytest.mark.skipif(os.name != "nt", reason="Windows per-folder case sensitivity")
def test_r4_4_a_case_variant_in_a_case_sensitive_loop_folder_is_unsafe_path_as_the_contract_states(session):
    # LEAD NOTE 2026-12-01 (ruling R4-3, a Limit): the code is unchanged; the contract now says a variant is read
    # as that folder "(unless that folder is case-sensitive, when it is `unsafe_path`)".
    from g6.harness import probe_custody
    session.parent.mkdir(parents=True)
    _case_sensitive(session.parent)
    session.mkdir()
    saved = probe_custody.save(str(session.parent / session.name.upper()), b"x", manifest())
    assert (saved.status, saved.reason) == ("error", "unsafe_path"), (saved.status, saved.reason)
    # Follow-up review 1 (F1): the rule is the folder holding the name; here the loop folder holds it.
    assert "unless the folder holding that name is case-sensitive, when it is `unsafe_path`" in " ".join(
        CONTRACT.read_text(encoding="utf-8").split())


@pytest.mark.skipif(os.name != "nt", reason="Windows per-folder case sensitivity")
def test_r4_4_control_the_exact_spelling_in_a_case_sensitive_loop_folder_is_saved(session):
    from g6.harness import probe_custody
    session.parent.mkdir(parents=True)
    _case_sensitive(session.parent)
    session.mkdir()
    saved = probe_custody.save(str(session), b"x", manifest())
    assert (saved.status, saved.reason) == ("saved", "none")
    assert not (session.parent / session.name.upper()).exists()


# ---------------------------------------------------------------------------------------------------------------
# Controls on the rewritten sentence (each must pass on Windows).
# ---------------------------------------------------------------------------------------------------------------
@pytest.mark.skipif(os.name != "nt", reason="Windows: case-insensitive names")
@pytest.mark.parametrize("spell", ["upper_session", "both"])
def test_c_case_variants_naming_the_session_not_made_yet_are_unsafe_path_and_make_nothing(session, home, spell):
    from g6.harness import probe_custody
    session.parent.mkdir(parents=True)
    loop = "COMPLETION_LOOP" if spell == "both" else "completion_loop"
    saved = probe_custody.save(str(home / loop / session.name.upper()), b"x", manifest())
    assert (saved.status, saved.reason) == ("error", "unsafe_path")
    assert list(session.parent.iterdir()) == []


def test_c_the_rewritten_sentence_is_in_the_contract_whole():
    # LEAD NOTE 2026-12-01 (rulings R4-2, R4-3, R4-4; reworded under follow-up review 1's F1): the sentence, whole.
    # LEAD NOTE 2026-12-01 (follow-up review 2, G2): a case variant of a short name follows the same rule.
    text = " ".join(CONTRACT.read_text(encoding="utf-8").split())
    assert ("a short name or `..` of the two names below the home, once they exist, is read as that same folder, and "
            "so (on Windows) is a case variant of them or of their short names unless the folder holding that name "
            "is case-sensitive, when "
            "it is `unsafe_path`. A case variant of a name not yet made is `unsafe_path`; on POSIX a case variant is "
            "`unsafe_path`.") in text
