"""Review 2 of W1a (1b45ba1b): findings, each with a passing control beside it. Self-contained (importlib mode)."""
import ctypes
import hashlib
import importlib.util
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def sha(body):
    return hashlib.sha256(body).hexdigest()


def manifest(**changes):
    return dict(review_sha256="a" * 64, artifact_sha256="b" * 64, **changes)


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "g6-home"
    path.mkdir()
    monkeypatch.setenv("G6_HOME", str(path))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.delenv("G6_PROBE_CUSTODY", raising=False)
    return path


@pytest.fixture
def session(home):
    from g6.harness.completion_hook import folder
    return folder("w1a2-review-session")


def junction(target, link):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def unlink_junction(link):
    os.rmdir(link) if os.name == "nt" else os.unlink(link)


def short_name(path):
    if os.name != "nt":
        return None
    buffer = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024):
        return None
    return Path(buffer.value)


def manifest_paths(session):
    return sorted((session / "probe_custody" / "manifests").glob("*.json"))


# ---------------------------------------------------------------------------------------------------------------
# W2-1. Contract (custody API): "The same folder supplied through a link or by a short name is `unsafe_path`."
# A Windows 8.3 short name for the session's own two names below the home is accepted as the session.
# ---------------------------------------------------------------------------------------------------------------
@pytest.mark.skipif(os.name != "nt", reason="8.3 short names are a Windows file-system feature")
def test_w2_1_a_short_name_of_the_session_folder_is_read_as_that_folder_as_the_contract_states(session):
    from g6.harness import probe_custody
    session.mkdir(parents=True)
    short = short_name(session)
    if short is None or short.name == session.name:
        pytest.skip("this volume makes no 8.3 names")
    alias = Path(*session.parent.parent.parts) / short_name(session.parent).name / short.name
    assert alias != session and alias.resolve() == session          # the same folder, spelled by its short names
    saved = probe_custody.save(str(alias), b"assert True\n", manifest())
    # LEAD NOTE 2026-12-01 (W2-1, contract wording; renamed and strengthened after review 3's W3-4): the code is right
    # (the files land in the real session and share its caps); the contract says a short name of the two existing
    # names below the home is read as that same folder. This node pins both the behaviour and that sentence.
    assert (saved.status, saved.reason) == ("saved", "none"), (saved.status, saved.reason)
    assert (session / "probe_custody").is_dir()
    contract = " ".join((ROOT / "docs/product_global_specs/w1_custody_contract.md").read_text(encoding="utf-8").split())
    # LEAD NOTE 2026-12-01 (W1a follow-up, R4-5; reworded under follow-up review 1's F1): the whole sentence, so
    # dropping "short name", "(on Windows)" or the POSIX clause (review 4's contract mutants CM2, CM3, CM5) fails.
    # LEAD NOTE 2026-12-01 (follow-up review 2, G2): a case variant of a short name follows the same rule.
    assert ("a short name or `..` of the two names below the home, once they exist, is read as that same folder, and "
            "so (on Windows) is a case variant of them or of their short names unless the folder holding that name "
            "is case-sensitive, when "
            "it is `unsafe_path`. A case variant of a name not yet made is `unsafe_path`; on POSIX a case variant is "
            "`unsafe_path`.") in contract


@pytest.mark.skipif(os.name != "nt", reason="8.3 short names are a Windows file-system feature")
def test_w2_1_control_a_short_name_above_the_home_is_unsafe_path(session, home):
    from g6.harness import probe_custody
    session.mkdir(parents=True)
    short_home = short_name(home)
    if short_home is None or short_home == home:
        pytest.skip("this volume makes no 8.3 names")
    alias = short_home / "completion_loop" / session.name
    saved = probe_custody.save(str(alias), b"assert True\n", manifest())
    assert (saved.status, saved.reason) == ("error", "unsafe_path")
    assert not (session / "probe_custody").exists()


# ---------------------------------------------------------------------------------------------------------------
# W2-2. R-B3's heading: "record stores only what a load can return". The rule as built checks only the class and
# admitted == (reason == "pass"), so an admitted Admission that no load can return (family unknown, no samples,
# identities the SHA256(empty) sentinel) is written as a well-formed admitted signal_calibration.
# ---------------------------------------------------------------------------------------------------------------
def _calls(monkeypatch):
    from g6.harness.workflow import typed_writer
    calls = []
    monkeypatch.setattr(typed_writer, "append_typed",
                        lambda *a, **kw: calls.append(kw) or typed_writer.WriteResult("written"))
    return calls


def _boundary():
    from g6.harness.workflow_boundary import EventBoundary
    return EventBoundary(None, "a" * 64, "b" * 32, "c" * 64, "repair")


def test_w2_2_record_does_not_store_an_admission_no_load_can_return(monkeypatch):
    from g6.harness import signal_admission as sa
    calls = _calls(monkeypatch)
    result = sa.record(_boundary(), sa.Admission(True, "pass"), artifact_sha256="d" * 64)
    # LEAD NOTE 2026-12-01 (W2-2, stated Limit): `record` checks only the exact class and that `admitted` agrees with
    # the reason (R-B3); the contract states that a hand-built admission is stored as given. This pins the Limit.
    assert result.status == "written" and len(calls) == 1 and calls[0]["data"]["admitted"] is True
    contract = (Path(__file__).resolve().parents[2] / "docs/product_global_specs/w1_custody_contract.md").read_text(
        encoding="utf-8")
    assert "is stored as given" in " ".join(contract.split())


def test_w2_2_control_a_rejected_admission_is_written_once(monkeypatch):
    from g6.harness import signal_admission as sa
    calls = _calls(monkeypatch)
    result = sa.record(_boundary(), sa.Admission(False, "provenance"), artifact_sha256="d" * 64)
    assert result.status == "written" and len(calls) == 1 and calls[0]["data"]["admitted"] is False


# ---------------------------------------------------------------------------------------------------------------
# Controls written to kill mutants of rules the contract states (mutation table). Each passes on 1b45ba1b.
# ---------------------------------------------------------------------------------------------------------------
def test_c1_a_manifest_that_exactly_fills_the_budget_is_saved_and_the_next_is_refused(session, monkeypatch):
    """Contract: a save whose manifest 'does not fit the remaining manifest budget' is refused; one that fits is not."""
    from g6.harness import probe_custody
    probe = probe_custody.save(session, b"x", dict(review_sha256="c" * 64, artifact_sha256="b" * 64))
    size = (session / "probe_custody" / "manifests" / (probe.manifest_sha256 + ".json")).stat().st_size
    monkeypatch.setattr(probe_custody, "MAX_MANIFEST_TOTAL_BYTES", size)
    first = probe_custody.save(session, b"x", manifest())
    assert (first.status, first.reason) == ("saved", "none")
    second = probe_custody.save(session, b"x", manifest())
    assert (second.status, second.reason) == ("error", "io")


def test_c2_a_manifest_whose_name_is_not_its_digest_names_nothing(session):
    """Contract: 'A manifest's completion digest and content-addressed name must agree with its bytes'."""
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"check", manifest())
    [path] = manifest_paths(session)
    other = "f" * 64
    path.rename(path.with_name(other + ".json"))
    path.with_suffix(".sha256").rename(path.with_name(other + ".sha256"))
    with pytest.raises(ValueError, match="^io$"):
        probe_custody.load(session, saved.check_sha256)


def test_c2_control_the_same_files_under_their_own_name_load(session):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"check", manifest())
    assert probe_custody.load(session, saved.check_sha256) == b"check"


def test_c3_a_manifests_folder_linked_inside_the_session_is_refused(session):
    """K2: a link at manifests is refused; here it points inside the session, so containment alone would pass it."""
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"check", manifest())
    manifests = session / "probe_custody" / "manifests"
    moved = session / "probe_custody" / "moved"
    manifests.rename(moved)
    junction(moved, manifests)
    try:
        with pytest.raises(ValueError, match="^unsafe_path$"):
            probe_custody.load(session, saved.check_sha256)
    finally:
        unlink_junction(manifests)


def test_c4_a_damaged_manifest_is_passed_over_for_a_later_one_that_names_the_source(session):
    """R-F5.2: a manifest that fails a check is passed over; a later published one still names the source."""
    from g6.harness import probe_custody
    for number in range(2):
        assert probe_custody.save(session, b"check", manifest(metadata=number)).status == "saved"
    first = manifest_paths(session)[0]
    first.write_bytes(first.read_bytes() + b" ")
    assert probe_custody.load(session, sha(b"check")) == b"check"


def _index_receipt(session):
    from g6.harness import probe_custody
    assert probe_custody.save(session, b"x", manifest()).status == "saved"
    return session / "probe_custody" / ("a" * 64 + ".sha256")


def test_c5_a_receipt_longer_than_a_digest_is_digest_mismatch(session):
    """R-F4.2: 'A receipt that is there but is not such a digest is digest_mismatch.'"""
    from g6.harness import probe_custody
    receipt = _index_receipt(session)
    receipt.write_bytes(receipt.read_bytes() + b"\n")
    saved = probe_custody.save(session, b"y", manifest())
    assert (saved.status, saved.reason) == ("error", "digest_mismatch")


def test_c5_control_a_receipt_of_64_other_bytes_is_digest_mismatch(session):
    from g6.harness import probe_custody
    receipt = _index_receipt(session)
    receipt.write_bytes(b"z" * 64)
    saved = probe_custody.save(session, b"y", manifest())
    assert (saved.status, saved.reason) == ("error", "digest_mismatch")


def test_c6_a_large_receipt_is_not_read_whole(session):
    """R-F4.1/2: the receipt is read with _read_capped(receipt, 64), never more than 65 bytes."""
    import tracemalloc
    from g6.harness import probe_custody
    receipt = _index_receipt(session)
    receipt.write_bytes(b"a" * (8 * 1024 * 1024))
    tracemalloc.start()
    try:
        saved = probe_custody.save(session, b"y", manifest())
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert saved.reason == "digest_mismatch" and peak < 2 * 1024 * 1024, (saved.reason, peak)


class Bytes(bytes):
    pass


@pytest.mark.parametrize("position", ["source", "quote"])
def test_c7_a_bytes_subclass_is_not_bytes_for_a_quote_record(monkeypatch, position):
    """R-F7.2: type(source) is bytes and type(quote) is bytes; check() itself never matches a subclass."""
    from g6.harness import source_quotes as sq
    calls = _calls(monkeypatch)
    source, quote = (Bytes(b"text"), b"text") if position == "source" else (b"text", Bytes(b"text"))
    result = sq.record(_boundary(), source, quote, 0, "caller", artifact_sha256="d" * 64)
    assert (result.status, result.missing, calls) == ("missing", ("field_type",), [])


def test_c7_an_admission_subclass_is_not_an_admission_for_a_record(monkeypatch):
    """R-B3: unless type(admission) is Admission, record answers missing with field_type."""
    from dataclasses import dataclass
    from g6.harness import signal_admission as sa

    @dataclass(frozen=True)
    class Forged(sa.Admission):
        pass
    calls = _calls(monkeypatch)
    result = sa.record(_boundary(), Forged(False, "provenance"), artifact_sha256="d" * 64)
    assert (result.status, result.missing, calls) == ("missing", ("field_type",), [])


# ---------------------------------------------------------------------------------------------------------------
# R-X1: the two inventory rows the lead added are true of the code and are real equality checks.
# ---------------------------------------------------------------------------------------------------------------
def _module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_x1_disclosure_inventory_row_is_true_of_the_three_modules():
    inventory = _module(ROOT / "tests/s16r3/test_disclosure_inventory.py", "_w1a2_disclosure")
    files = [ROOT / "src/g6/harness" / n for n in ("probe_custody.py", "source_quotes.py", "signal_admission.py")]
    assert inventory.receipt_consumers(files) == {"probe_custody.py:_publish": {"write_retained"}}


def test_x1_roots_inventory_row_is_true_of_the_three_modules():
    roots = _module(ROOT / "tests/s16r1/test_roots.py", "_w1a2_roots")
    found = {site for site in roots.source_sites() if site.rsplit(".", 1)[0].endswith(
        ("probe_custody", "source_quotes", "signal_admission")) or ".probe_custody." in site}
    assert found == {"g6.harness.probe_custody._publish"}
    assert "g6.harness.probe_custody._publish" in roots.SOURCE_SITES


# ---------------------------------------------------------------------------------------------------------------
# W2-3. K13 "save never raises": a host Mapping that raises a KeyError or AttributeError escapes save.
# (Pre-existing at 580695eb; the repair's S-1 tuple did not change it.)
# ---------------------------------------------------------------------------------------------------------------
class Faulty(dict):
    def items(self):
        raise KeyError("planted")


def test_w2_3_save_answers_a_closed_reason_for_a_mapping_that_fails(session):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"x", manifest(sources=Faulty(a=b"1")))
    assert (saved.status, saved.reason) == ("error", "io")


def test_w2_3_control_a_plain_mapping_is_saved(session):
    from g6.harness import probe_custody
    assert probe_custody.save(session, b"x", manifest(sources={"a": b"1"})).status == "saved"
