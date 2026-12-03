"""Review 1 (second half) of W1a: signal_admission.load against real files. Nothing here replaces the file system.

B1 fails on 580695eb; every other test passes and is a control or a record of what was observed."""
import hashlib
import json
import math
import os
import tracemalloc

import pytest

A, B, C, D = "a" * 64, "b" * 64, "c" * 64, "d" * 64
ZERO = hashlib.sha256(b"").hexdigest()
Z = 1.959963984540054
MIB = 1024 * 1024


def sha(body):
    return hashlib.sha256(body).hexdigest()


def wilson(k, n):
    """My own float form of the two-sided Wilson 95% upper endpoint, written from the formula."""
    p = k / n
    centre = p + Z * Z / (2 * n)
    spread = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n))
    return min(1.0, (centre + spread) / (1 + Z * Z / n))


def expected(**changes):
    from g6.harness.signal_admission import Expected
    values = dict(signal="variant", class_id=A, candidate_sha256=B, family="codex", policy_sha256=C,
                  dataset_sha256=D)
    values.update(changes)
    return Expected(**values)


def row(n=100, k=0, **changes):
    value = dict(signal="variant", class_id=A, candidate_sha256=B, family="codex", policy_sha256=C,
                 dataset_sha256=D, n_correct=n, false_declines=k, observed_rate=k / n if n else 0.0,
                 wilson_upper=wilson(k, n) if n else 1.0)
    value.update(changes)
    return value


GOOD = json.dumps(dict(version=1, classes=[row()])).encode("utf-8")


def load(path, **kw):
    from g6.harness.signal_admission import load as loader
    return loader(path, expected=kw.pop("expected", expected()), **kw)


def verdict(result):
    return result.admitted, result.reason


@pytest.fixture
def good(tmp_path):
    path = tmp_path / "calibration.json"
    path.write_bytes(GOOD)
    return path


# ------------------------------------------------------------------------------------------------------------------
# Control for the whole file: a plain file admits, with the file's own digest and the host's identities.
# ------------------------------------------------------------------------------------------------------------------
def test_control_a_plain_file_admits_with_its_own_digest(good):
    result = load(good)
    assert verdict(result) == (True, "pass")
    assert result.calibration_sha256 == sha(GOOD)
    assert (result.signal, result.class_id, result.candidate_sha256, result.family, result.policy_sha256,
            result.dataset_sha256) == ("variant", A, B, "codex", C, D)
    assert (result.n_correct, result.false_declines, result.observed_rate) == (100, 0, 0.0)
    assert result.wilson_upper == pytest.approx(wilson(0, 100), abs=1e-15)
    assert (result.n_defective, result.false_supports) == (None, None)


# ------------------------------------------------------------------------------------------------------------------
# Links, folders, missing: refused before content is read (digest stays the sentinel).
# ------------------------------------------------------------------------------------------------------------------
def junction(target, link):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def unlink_junction(link):
    os.rmdir(link) if os.name == "nt" else os.unlink(link)


def test_a_calibration_file_below_a_linked_folder_is_refused_unread(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (real / "calibration.json").write_bytes(GOOD)
    link = tmp_path / "link"
    junction(real, link)
    try:
        through = load(link / "calibration.json")
        assert verdict(through) == (False, "provenance") and through.calibration_sha256 == ZERO
        assert verdict(load(real / "calibration.json")) == (True, "pass")          # control: same bytes, own name
    finally:
        unlink_junction(link)


def test_a_link_whose_target_is_gone_is_provenance_not_missing(tmp_path):
    target = tmp_path / "gone"
    target.mkdir()
    link = tmp_path / "dangling"
    junction(target, link)
    target.rmdir()
    try:
        result = load(link / "calibration.json")
        assert verdict(result) == (False, "provenance") and result.calibration_sha256 == ZERO
    finally:
        unlink_junction(link)


def test_a_hard_linked_calibration_file_is_refused_under_either_name_until_the_other_name_is_gone(good, tmp_path):
    other = tmp_path / "second-name.json"
    os.link(good, other)
    for name in (good, other):
        result = load(name)
        assert verdict(result) == (False, "provenance") and result.calibration_sha256 == ZERO
    other.unlink()
    assert verdict(load(good)) == (True, "pass")


def test_a_folder_in_place_of_the_file_is_provenance(tmp_path):
    folder = tmp_path / "calibration.json"
    folder.mkdir()
    result = load(folder)
    assert verdict(result) == (False, "provenance") and result.calibration_sha256 == ZERO


@pytest.mark.parametrize("bound", [True, False])
def test_a_missing_file_or_missing_parent_is_missing_and_carries_only_host_identities(tmp_path, bound):
    for path in (tmp_path / "absent.json", tmp_path / "no-folder" / "absent.json"):
        result = load(path, expected=expected() if bound else None)
        assert verdict(result) == (False, "missing") and result.calibration_sha256 == ZERO
        assert result.class_id == (A if bound else ZERO) and result.family == ("codex" if bound else "unknown")
        assert (result.n_correct, result.false_declines, result.observed_rate, result.wilson_upper) == (0, 0, None, None)


@pytest.mark.parametrize("spell", ["upper", "slashes", "dotdot", "short", "relative"])
def test_other_spellings_of_a_plain_local_path_still_admit(good, tmp_path, monkeypatch, spell):
    text = str(good)
    if spell == "upper":
        if os.name != "nt":
            pytest.skip("names differ by case only on Windows")
        text = text.upper()
    elif spell == "slashes":
        text = text.replace("\\", "/")
    elif spell == "dotdot":
        text = str(tmp_path / "x" / ".." / good.name)
    elif spell == "short":
        if os.name != "nt":
            pytest.skip("8.3 names are a Windows form")
        import ctypes
        buffer = ctypes.create_unicode_buffer(2048)
        ctypes.windll.kernel32.GetShortPathNameW(text, buffer, 2048)
        text = buffer.value
        if not text or text == str(good):
            pytest.skip("this volume keeps no short names")
    else:
        monkeypatch.chdir(tmp_path)
        text = good.name
    result = load(text)
    assert verdict(result) == (True, "pass") and result.calibration_sha256 == sha(GOOD)


@pytest.mark.parametrize("path", [None, 5, b"calibration.json", "", "nul", "C:", "//server/share/c.json",
                                  "\\\\?\\C:\\calibration.json", "calibration.json:stream", "calibration.json."])
def test_a_path_that_is_no_plain_local_path_is_a_closed_refusal_not_an_exception(path, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "calibration.json").write_bytes(GOOD)
    result = load(path)
    assert verdict(result) == (False, "provenance") and result.calibration_sha256 == ZERO


# ------------------------------------------------------------------------------------------------------------------
# Size. B1: over the cap, calibration_sha256 is the digest of the first 1 MiB + 1 bytes: neither the artifact's
# digest (contract: "The artifact's byte SHA256 is recorded as calibration_sha256"; docstring: "hashes the exact
# enclosing bytes") nor the SHA256(empty) sentinel the contract gives for what is unavailable.
# ------------------------------------------------------------------------------------------------------------------
def padded(size):
    return GOOD + b" " * (size - len(GOOD))


def test_b1_an_oversize_file_is_not_recorded_under_a_digest_of_bytes_that_are_no_artifact(tmp_path):
    body = padded(2 * MIB)
    path = tmp_path / "calibration.json"
    path.write_bytes(body)
    result = load(path)
    assert verdict(result) == (False, "provenance")
    # observed: the digest of body[:1 MiB + 1], which names no file a later reader can find or hash
    assert result.calibration_sha256 in (sha(body), ZERO), (
        "prefix digest" if result.calibration_sha256 == sha(body[:MIB + 1]) else result.calibration_sha256)


def test_b1_control_at_the_cap_the_digest_is_the_files_and_one_byte_over_is_refused(tmp_path):
    path = tmp_path / "calibration.json"
    path.write_bytes(padded(MIB))
    at_cap = load(path)
    assert verdict(at_cap) == (True, "pass") and at_cap.calibration_sha256 == sha(padded(MIB))
    path.write_bytes(padded(MIB + 1))
    over = load(path)
    assert verdict(over) == (False, "provenance")
    # LEAD NOTE 2026-12-01 (ruling R-B1): every file over the cap gets the empty-bytes sentinel, never a digest of what
    # was read, so this control now pins the sentinel; the at-cap half above still pins the file's own digest.
    assert over.calibration_sha256 == ZERO
    assert (over.n_correct, over.observed_rate) == (0, None)


def test_a_very_large_file_is_not_read_whole(tmp_path):
    path = tmp_path / "calibration.json"
    with path.open("wb") as stream:
        stream.write(GOOD)
        stream.seek(24 * MIB)
        stream.write(b" ")
    tracemalloc.start()
    try:
        result = load(path)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert verdict(result) == (False, "provenance")
    assert peak < 4 * MIB, peak


# ------------------------------------------------------------------------------------------------------------------
# Bytes and encodings. Observed, and nowhere stated in the contract: a byte-order mark, UTF-16 and UTF-32 all decode
# and admit (json.loads detects them); the digest is always that of the exact bytes on disk.
# ------------------------------------------------------------------------------------------------------------------
TEXT = GOOD.decode("ascii")


@pytest.mark.parametrize("name,body,admitted", [
    ("utf8", GOOD, True), ("trailing newline", GOOD + b"\r\n", True), ("leading space", b" \n\t" + GOOD, True),
    ("utf8 bom", b"\xef\xbb\xbf" + GOOD, True), ("utf16 bom", TEXT.encode("utf-16"), True),
    ("utf16le", TEXT.encode("utf-16-le"), True), ("utf16be", TEXT.encode("utf-16-be"), True),
    ("utf32", TEXT.encode("utf-32"), True),
    ("empty", b"", False), ("spaces", b"   ", False), ("trailing nul", GOOD + b"\0", False),
    ("two values", GOOD + GOOD, False), ("trailing comma", GOOD[:-1] + b",}", False),
    ("not utf8", b"\xff\xfe\xfd\xfc\x00", False), ("truncated", GOOD[:-7], False),
    ("single quotes", GOOD.replace(b'"', b"'"), False), ("comment", b"// note\n" + GOOD, False),
])
def test_encodings_and_malformed_bytes(tmp_path, name, body, admitted):
    path = tmp_path / "calibration.json"
    path.write_bytes(body)
    result = load(path)
    assert verdict(result) == ((True, "pass") if admitted else (False, "provenance")), name
    assert result.calibration_sha256 == sha(body)             # the empty file's digest is the sentinel's too
    if not admitted:
        assert (result.n_correct, result.false_declines, result.observed_rate, result.wilson_upper) == (0, 0, None, None)


# ------------------------------------------------------------------------------------------------------------------
# Decoder rules on real files: duplicate keys anywhere, non-finite numbers anywhere, wrong JSON types for counts.
# ------------------------------------------------------------------------------------------------------------------
def text_row(**replace):
    """The good file's text with one member rewritten as raw JSON text (so NaN, duplicates and 1e999 can be said)."""
    members = {key: json.dumps(value) for key, value in row().items()}
    members.update(replace)
    return "{" + ",".join(f'"{key}":{value}' for key, value in members.items()) + "}"


def envelope_text(*rows, head='"version":1'):
    return ("{" + head + ',"classes":[' + ",".join(rows) + "]}").encode("utf-8")


DUPLICATES = {
    "top-level version": envelope_text(text_row(), head='"version":1,"version":1'),
    "top-level classes": envelope_text(text_row())[:-1] + b',"classes":[]}',
    "in the selected row": envelope_text(text_row()[:-1] + ',"n_correct":100}'),
    "same value twice": envelope_text(text_row()[:-1] + ',"family":"codex"}'),
    "in another row": envelope_text(text_row(), text_row(class_id=json.dumps("f" * 64))[:-1] + ',"signal":"variant"}'),
    "in a member nobody reads": envelope_text(text_row(note='{"a":1,"a":1}')),
}


@pytest.mark.parametrize("name", sorted(DUPLICATES))
def test_a_duplicate_key_anywhere_in_the_file_refuses_it(tmp_path, name):
    path = tmp_path / "calibration.json"
    path.write_bytes(DUPLICATES[name])
    assert verdict(load(path)) == (False, "provenance"), name


def test_control_the_text_builder_makes_an_admitted_file(tmp_path):
    path = tmp_path / "calibration.json"
    path.write_bytes(envelope_text(text_row(), text_row(class_id=json.dumps("f" * 64)), ))
    assert verdict(load(path)) == (True, "pass")
    path.write_bytes(envelope_text(text_row(note='{"a":1,"b":[1,2,{"c":null}]}')))
    assert verdict(load(path)) == (True, "pass")


@pytest.mark.parametrize("member,literal", [
    ("observed_rate", "NaN"), ("observed_rate", "Infinity"), ("observed_rate", "-Infinity"),
    ("wilson_upper", "NaN"), ("wilson_upper", "Infinity"), ("n_correct", "NaN"), ("false_declines", "Infinity"),
    ("note", "NaN"), ("note", "[1,{\"x\":-Infinity}]"),
    ("observed_rate", "1e999"), ("wilson_upper", "1e999"), ("n_correct", "1e999"), ("observed_rate", "-0.0"),
    ("observed_rate", "\"0.0\""), ("wilson_upper", "\"0.03699349820698568\""), ("n_correct", "\"100\""),
    ("false_declines", "\"0\""), ("n_correct", "100.0"), ("false_declines", "0.0"), ("n_correct", "1e2"),
    ("n_correct", "true"), ("false_declines", "false"), ("n_correct", "null"), ("false_declines", "null"),
    ("n_correct", "[100]"), ("false_declines", "{}"), ("observed_rate", "false"), ("observed_rate", "null"),
    ("wilson_upper", "true"), ("wilson_upper", "[0.03699349820698568]"),
])
def test_non_finite_numbers_and_wrong_json_types_refuse_the_file(tmp_path, member, literal):
    path = tmp_path / "calibration.json"
    path.write_bytes(envelope_text(text_row(**{member: literal})))
    result = load(path)
    assert verdict(result) == (False, "provenance"), (member, literal)


def test_a_bool_where_a_count_belongs_is_not_read_as_one_or_zero(tmp_path):
    """false_declines=false would be 0 of 100, and n_correct=true with k=0 a sample of one: neither may admit."""
    path = tmp_path / "calibration.json"
    path.write_bytes(envelope_text(text_row(false_declines="false")))
    assert verdict(load(path)) == (False, "provenance")
    path.write_bytes(envelope_text(text_row(n_correct="true", false_declines="0", observed_rate="0.0",
                                            wilson_upper=repr(wilson(0, 1)))))
    assert verdict(load(path)) == (False, "provenance")


# ------------------------------------------------------------------------------------------------------------------
# Nothing is cached: each load reads the file as it is then.
# ------------------------------------------------------------------------------------------------------------------
def test_a_file_that_changes_between_two_loads_is_read_again_each_time(good):
    first = load(good)
    worse = json.dumps(dict(version=1, classes=[row(n=100, k=50)])).encode()
    good.write_bytes(worse)
    second = load(good)
    good.write_bytes(b"not json")
    third = load(good)
    good.unlink()
    fourth = load(good)
    good.write_bytes(GOOD)
    fifth = load(good)
    assert [verdict(r) for r in (first, second, third, fourth, fifth)] == [
        (True, "pass"), (False, "bound"), (False, "provenance"), (False, "missing"), (True, "pass")]
    assert [r.calibration_sha256 for r in (first, second, third, fourth, fifth)] == [
        sha(GOOD), sha(worse), sha(b"not json"), ZERO, sha(GOOD)]
    assert (second.n_correct, second.false_declines, second.observed_rate) == (100, 50, 0.5)


def test_the_digest_and_the_decision_come_from_one_read(good, monkeypatch):
    """The file is opened once; a second writer between hash and parse cannot split them."""
    from pathlib import Path
    opened = []
    real_open = Path.open

    def counting(self, *args, **kw):
        if self.name == good.name:
            opened.append(args)
        return real_open(self, *args, **kw)
    monkeypatch.setattr(Path, "open", counting)
    result = load(good)
    assert verdict(result) == (True, "pass") and len(opened) == 1 and opened[0] == ("rb",)


# ------------------------------------------------------------------------------------------------------------------
# Envelope versions and the historical plain list.
# ------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("value", [
    [row()], [], [[row()]], dict(version=2, classes=[row()]), dict(version=0, classes=[row()]),
    dict(version="1", classes=[row()]), dict(version=1.0, classes=[row()]), dict(version=True, classes=[row()]),
    dict(version=None, classes=[row()]), dict(classes=[row()]), dict(Version=1, classes=[row()]), {},
    "version 1", 1, None, True, dict(version=[1], classes=[row()]), dict(version=-1, classes=[row()]),
])
def test_another_version_and_the_historical_plain_list_are_version_never_admitted(tmp_path, value):
    body = json.dumps(value).encode()
    path = tmp_path / "calibration.json"
    path.write_bytes(body)
    for bound in (expected(), None):
        result = load(path, expected=bound)
        assert verdict(result) == (False, "version"), value
        assert result.calibration_sha256 == sha(body)
        assert (result.n_correct, result.false_declines, result.observed_rate, result.wilson_upper) == (0, 0, None, None)
        assert result.class_id == (A if bound else ZERO)


def test_a_valid_envelope_with_no_host_binding_is_read_but_never_admitted(good):
    from g6.harness.signal_admission import load as loader
    for result in (loader(good), loader(good, expected=None)):
        assert verdict(result) == (False, "provenance") and result.calibration_sha256 == sha(GOOD)
        assert (result.signal, result.class_id, result.family) == ("variant", ZERO, "unknown")
        assert (result.n_correct, result.observed_rate) == (0, None)        # nothing of the file's is repeated
