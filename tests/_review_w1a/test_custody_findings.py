"""Review 1 of W1a, probe custody: findings (each fails on 580695eb) with a passing control beside each."""
import ctypes
import hashlib
import os
import tracemalloc
from pathlib import Path

import pytest

CLOSED = {"unsafe_path", "digest_mismatch", "io"}


def sha(body):
    return hashlib.sha256(body).hexdigest()


def manifest(**changes):
    return dict(review_sha256="a" * 64, artifact_sha256="b" * 64, **changes)


def junction(target, link):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def unlink_junction(link):
    os.rmdir(link) if os.name == "nt" else os.unlink(link)


# ---------------------------------------------------------------------------------------------------------------
# F1. The session folder is the one completion_hook.folder() returns (built from the RESOLVED home), but
# _session_folder compares it with g6_home().absolute() (the home as SPELLED). Any home whose spelling is not its
# resolved form makes custody refuse the product's own session folder, and load lets a raw ValueError out.
# ---------------------------------------------------------------------------------------------------------------
def _dotdot_home(tmp_path, monkeypatch):
    (tmp_path / "home").mkdir()
    (tmp_path / "other").mkdir()
    monkeypatch.setenv("G6_HOME", str(tmp_path / "other" / ".." / "home"))
    monkeypatch.delenv("G6_PROBE_CUSTODY", raising=False)
    from g6.harness.completion_hook import folder
    return folder("w1a-review-session")


def test_f1a_load_raises_only_a_closed_reason_when_home_is_spelled_with_dotdot(tmp_path, monkeypatch):
    from g6.harness import probe_custody
    root = _dotdot_home(tmp_path, monkeypatch)
    assert root == tmp_path / "home" / "completion_loop" / root.name      # the product's own folder for the session
    with pytest.raises(ValueError) as caught:
        probe_custody.load(root, sha(b"never saved"))
    assert str(caught.value) in CLOSED, str(caught.value)


def test_f1b_save_accepts_the_products_session_folder_when_home_is_spelled_with_dotdot(tmp_path, monkeypatch):
    from g6.harness import probe_custody
    root = _dotdot_home(tmp_path, monkeypatch)
    saved = probe_custody.save(root, b"assert True\n", manifest())
    assert (saved.status, saved.reason) == ("saved", "none")


def test_f1c_save_accepts_the_products_session_folder_when_home_is_reached_through_a_link(tmp_path, monkeypatch):
    """completion_hook.folder() works for such a home (state_path resolves it); custody then refuses that folder."""
    from g6.harness import probe_custody
    from g6.harness.completion_hook import folder
    real, link = tmp_path / "real", tmp_path / "link"
    (real / "home").mkdir(parents=True)
    junction(real, link)
    try:
        monkeypatch.setenv("G6_HOME", str(link / "home"))
        root = folder("w1a-review-session")
        assert root == real / "home" / "completion_loop" / root.name     # no link in the folder's own spelling
        saved = probe_custody.save(root, b"assert True\n", manifest())
        assert (saved.status, saved.reason) == ("saved", "none")
    finally:
        unlink_junction(link)


def _short(path):
    buffer = ctypes.create_unicode_buffer(1024)
    size = ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024)
    return Path(buffer.value) if 0 < size < 1024 else Path(path)


@pytest.mark.skipif(os.name != "nt", reason="8.3 short names are a Windows spelling")
def test_f1d_save_accepts_the_products_session_folder_when_home_is_spelled_with_a_short_name(tmp_path, monkeypatch):
    """C:\\Users\\RUNNER~1\\... is how %TEMP% and a profile with a long name are often spelled."""
    from g6.harness import probe_custody
    from g6.harness.completion_hook import folder
    long_home = tmp_path / "a home with a long name"
    long_home.mkdir()
    short_home = _short(long_home)
    if str(short_home) == str(long_home):
        pytest.skip("this volume makes no 8.3 short names")
    monkeypatch.setenv("G6_HOME", str(short_home))
    monkeypatch.delenv("G6_PROBE_CUSTODY", raising=False)
    root = folder("w1a-review-session")
    assert root.parent.parent == long_home                               # the folder the product itself names
    saved = probe_custody.save(root, b"assert True\n", manifest())
    assert (saved.status, saved.reason) == ("saved", "none"), (str(short_home), saved.reason)


def test_f1_control_canonical_home(session):
    from g6.harness import probe_custody
    with pytest.raises(ValueError) as caught:
        probe_custody.load(session, sha(b"never saved"))
    assert str(caught.value) == "io"
    saved = probe_custody.save(session, b"assert True\n", manifest())
    assert (saved.status, saved.reason) == ("saved", "none")
    assert probe_custody.load(session, saved.check_sha256) == b"assert True\n"


# ---------------------------------------------------------------------------------------------------------------
# F2. A first reservation interrupted between write_retained's two replaces leaves the index without its completion
# digest. Every later save of that review then answers unsafe_path, though no path is unsafe.
# ---------------------------------------------------------------------------------------------------------------
def _interrupt(monkeypatch, at):
    real, seen = os.replace, []

    def replace(source, target):
        seen.append(str(target))
        if len(seen) == at:
            raise OSError("interrupted")
        return real(source, target)
    monkeypatch.setattr(os, "replace", replace)
    return seen


def test_f2_interrupted_first_reservation_is_not_reported_as_an_unsafe_path(session, monkeypatch):
    from g6.harness import probe_custody
    with monkeypatch.context() as patch:
        seen = _interrupt(patch, 2)                       # the index's completion digest never lands
        first = probe_custody.save(session, b"assert True\n", manifest())
    assert (first.status, first.reason) == ("error", "io")
    assert seen[0].endswith("a" * 64 + ".json") and seen[1].endswith("a" * 64 + ".sha256")
    again = probe_custody.save(session, b"assert True\n", manifest())
    assert again.reason in {"none", "io", "digest_mismatch"}, again


def test_f2_control_interrupted_blob_publication_recovers(session, monkeypatch):
    from g6.harness import probe_custody
    with monkeypatch.context() as patch:
        seen = _interrupt(patch, 4)                       # the first blob's completion digest never lands
        first = probe_custody.save(session, b"assert True\n", manifest())
    assert (first.status, first.reason) == ("error", "io") and seen[3].endswith(".sha256")
    again = probe_custody.save(session, b"assert True\n", manifest())
    assert (again.status, again.reason) == ("saved", "none")


# ---------------------------------------------------------------------------------------------------------------
# F3. "Bounded" custody: sources (20 x 64 KiB) and retained output (8 MiB) are capped per review, manifests are not.
# One review identity stores any number of 64 KiB manifests, and a binding name of any length enters a manifest.
# ---------------------------------------------------------------------------------------------------------------
def _stored(session):
    return sum(p.stat().st_size for p in (session / "probe_custody").rglob("*") if p.is_file())


def test_f3a_one_review_cannot_store_more_than_its_stated_caps(session):
    from g6.harness import probe_custody
    # LEAD NOTE 2026-11-30 (R-F3, D-6'): manifests have their own budget of 2 MiB per review, so the stated cap is
    # 20 x 64 KiB + 8 MiB + 2 MiB = 11,796,480. 200 saves, not 170: 170 uncapped manifests come to 11,115,332 bytes,
    # under the new cap, so with 170 the node would pass on the code it was written against.
    stated = (probe_custody.MAX_SOURCES * probe_custody.MAX_SOURCE_BYTES + probe_custody.MAX_OUTPUT_BYTES
              + probe_custody.MAX_MANIFEST_TOTAL_BYTES)
    statuses = []
    for number in range(200):
        saved = probe_custody.save(session, b"assert True\n", manifest(metadata={"n": number, "pad": "x" * 65_000}))
        statuses.append(saved.status)
    assert _stored(session) <= stated, (statuses.count("saved"), _stored(session), stated)


def test_f3b_a_binding_name_longer_than_the_metadata_cap_is_refused(session):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"assert True\n", manifest(sources={"d/" + "n" * 1_000_000: b"y"}))
    assert saved.status == "error", saved


def test_f3_control_source_and_output_caps_hold(session):
    from g6.harness import probe_custody
    for number in range(20):
        assert probe_custody.save(session, b"%d" % number, manifest()).status == "saved"
    assert probe_custody.save(session, b"twenty-first", manifest()).status == "error"
    over = probe_custody.save(session, b"0", manifest(metadata={"pad": "x" * 70_000}))
    assert (over.status, over.reason) == ("error", "io")


# ---------------------------------------------------------------------------------------------------------------
# F4. load() reads the whole file before it looks at the 64 KiB cap, and lets MemoryError and TypeError out.
# ---------------------------------------------------------------------------------------------------------------
def _peak_of_load(session, digest):
    from g6.harness import probe_custody
    tracemalloc.start()
    try:
        try:
            probe_custody.load(session, digest)
        except ValueError as refusal:
            reason = str(refusal)
        else:
            reason = "returned"
        return reason, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def test_f4a_load_does_not_read_a_file_far_over_the_cap(session):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"assert True\n", manifest())
    blob = session / "probe_custody" / "blobs" / (saved.check_sha256 + ".bin")
    blob.write_bytes(b"\0" * (32 * 1024 * 1024))
    reason, peak = _peak_of_load(session, saved.check_sha256)
    assert reason in CLOSED
    assert peak <= 4 * probe_custody.MAX_SOURCE_BYTES, peak


def test_f4a_control_load_of_a_full_size_source_stays_small(session):
    from g6.harness import probe_custody
    body = b"s" * probe_custody.MAX_SOURCE_BYTES
    saved = probe_custody.save(session, body, manifest())
    reason, peak = _peak_of_load(session, saved.check_sha256)
    assert reason == "returned" and peak <= 4 * probe_custody.MAX_SOURCE_BYTES, (reason, peak)


def test_f4b_load_answers_memory_exhaustion_with_a_closed_reason(session, monkeypatch):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"assert True\n", manifest())

    # LEAD NOTE 2026-11-30 (R-F4, D-4): load reads through the module's one capped reader and no longer through
    # read_retained (which the module does not import), so the fault is planted in that reader.
    def exhausted(path, cap):
        raise MemoryError
    monkeypatch.setattr(probe_custody, "_read_capped", exhausted)
    with pytest.raises(ValueError) as caught:
        probe_custody.load(session, saved.check_sha256)
    assert str(caught.value) in CLOSED


def test_f4c_load_answers_a_folder_that_is_no_path_with_a_closed_reason(home):
    from g6.harness import probe_custody
    with pytest.raises(ValueError) as caught:
        probe_custody.load(None, "a" * 64)
    assert str(caught.value) in CLOSED


def test_f4bc_control_save_closes_the_same_faults(session, monkeypatch):
    from g6.harness import probe_custody
    refused = probe_custody.save(None, b"x", manifest())
    assert (refused.status, refused.reason) == ("error", "io")

    def exhausted(*a, **kw):
        raise MemoryError
    monkeypatch.setattr(probe_custody, "write_retained", exhausted)
    assert probe_custody.save(session, b"x", manifest()).reason == "io"


# ---------------------------------------------------------------------------------------------------------------
# F5. A save that answered status=error (its manifest was never written) leaves its blob behind, and load returns it.
# ---------------------------------------------------------------------------------------------------------------
def test_f5_load_refuses_the_source_of_a_save_that_answered_error(session, monkeypatch):
    from g6.harness import probe_custody
    real = probe_custody._publish

    def no_manifest(root, path, body):
        if path.parent.name == "manifests":
            raise OSError("no space left")
        return real(root, path, body)
    with monkeypatch.context() as patch:
        patch.setattr(probe_custody, "_publish", no_manifest)
        failed = probe_custody.save(session, b"assert True\n", manifest())
    assert (failed.status, failed.reason) == ("error", "io")
    assert not list((session / "probe_custody").glob("manifests/*.json"))
    with pytest.raises(ValueError):
        probe_custody.load(session, failed.check_sha256)


def test_f5_control_a_saved_source_loads_and_an_unsaved_one_does_not(session):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"assert True\n", manifest())
    assert probe_custody.load(session, saved.check_sha256) == b"assert True\n"
    with pytest.raises(ValueError, match="io"):
        probe_custody.load(session, sha(b"another"))
