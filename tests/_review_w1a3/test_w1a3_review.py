"""Review 3 of W1a (7bc9ad77): save's new guard and the two contract sentences. Self-contained (importlib mode)."""
import ctypes
import hashlib
import json
import os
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
    return folder("w1a3-review-session")


def short_name(path):
    if os.name != "nt":
        return None
    buffer = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024):
        return None
    return Path(buffer.value)


def junction(target, link):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def unlink_junction(link):
    os.rmdir(link) if os.name == "nt" else os.unlink(link)


# ---------------------------------------------------------------------------------------------------------------
# W3-1. K13 "save never raises"; PR comment: "A host mapping whose methods raise now gets a closed reason".
# The guard and the main tuple name five/eight exception classes; a host mapping raising any other Exception
# (RuntimeError, NotImplementedError, OverflowError from len()) still escapes save.
# ---------------------------------------------------------------------------------------------------------------
class HostMapping(Mapping):
    """A host Mapping backed by a dict; `fail` names the method that raises and `error` what it raises."""

    def __init__(self, data, fail=None, error=None):
        self._data, self._fail, self._error = dict(data), fail, error

    def _maybe(self, name):
        if self._fail == name:
            raise self._error

    def __getitem__(self, key):
        self._maybe("getitem")
        return self._data[key]

    def __iter__(self):
        self._maybe("iter")
        return iter(self._data)

    def __len__(self):
        self._maybe("len")
        return 2 ** 64 if self._fail == "huge_len" else len(self._data)

    def get(self, key, default=None):
        self._maybe("get")
        return self._data.get(key, default)

    def items(self):
        self._maybe("items")
        return self._data.items()


def _outcome(call):
    try:
        saved = call()
    except BaseException as exc:  # noqa: BLE001 - the finding is that something escapes
        return f"raised {type(exc).__name__}"
    return (saved.status, saved.reason)


@pytest.mark.parametrize("where,fail,error", [
    ("manifest", "get", RuntimeError("host map busy")),                    # before the try: the guard's tuple
    ("manifest", "iter", RuntimeError("dictionary changed size during iteration")),
    ("sources", "items", NotImplementedError("host stub")),
    ("sources", "huge_len", None),                                          # len() raises OverflowError
])
def test_w3_1_save_never_raises_for_a_host_mapping_that_raises(session, where, fail, error):
    from g6.harness import probe_custody
    if where == "manifest":
        given = HostMapping(manifest(), fail, error)
    else:
        given = manifest(sources=HostMapping({"a": b"1"}, fail, error))
    outcome = _outcome(lambda: probe_custody.save(session, b"x", given))
    assert outcome == ("error", "io"), outcome


@pytest.mark.parametrize("where,fail,error", [
    ("manifest", "get", KeyError("planted")),
    ("manifest", "get", AttributeError("planted")),
    ("manifest", "get", TypeError("planted")),
    ("manifest", "get", ValueError("planted")),
    ("manifest", "get", RecursionError("planted")),
    ("manifest", "iter", LookupError("planted")),
    ("sources", "items", KeyError("planted")),
    ("sources", "items", AttributeError("planted")),
])
def test_w3_1_control_the_named_classes_get_io_and_write_nothing(session, where, fail, error):
    from g6.harness import probe_custody
    if where == "manifest":
        given = HostMapping(manifest(), fail, error)
    else:
        given = manifest(sources=HostMapping({"a": b"1"}, fail, error))
    saved = probe_custody.save(session, b"x", given)
    assert (saved.status, saved.reason) == ("error", "io")
    assert saved.artifact_sha256 == ("" if (where, fail) == ("manifest", "get") else "b" * 64)
    assert not (session / "probe_custody" / "blobs").exists()


class HostFolder:
    def __init__(self, path, error=None):
        self._path, self._error = path, error

    def __fspath__(self):
        if self._error is not None:
            raise self._error
        return str(self._path)


def test_w3_1_save_never_raises_for_a_host_folder_that_raises(session):
    from g6.harness import probe_custody
    outcome = _outcome(lambda: probe_custody.save(HostFolder(session, RuntimeError("busy")), b"x", manifest()))
    assert outcome == ("error", "io"), outcome


def test_w3_1_control_a_host_folder_is_saved_and_one_raising_a_named_class_is_io(session):
    from g6.harness import probe_custody
    assert probe_custody.save(HostFolder(session), b"x", manifest()).status == "saved"
    saved = probe_custody.save(HostFolder(session, ValueError("x")), b"x", manifest())
    assert (saved.status, saved.reason, saved.artifact_sha256) == ("error", "io", "b" * 64)


def test_w3_1_control_a_well_behaved_host_mapping_is_saved(session):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"x", HostMapping(manifest(sources=HostMapping({"a": b"1"}))))
    assert (saved.status, saved.reason) == ("saved", "none") and saved.artifact_sha256 == "b" * 64


# ---------------------------------------------------------------------------------------------------------------
# Did the new guard change an earlier answer? (controls; each must pass)
# ---------------------------------------------------------------------------------------------------------------
def _expected_manifest_digest(check, patch, sources=None, metadata=None):
    body = dict(version=1, review_sha256="a" * 64, artifact_sha256=patch, check_sha256=sha(check),
                sources={k: sha(v) for k, v in (sources or {}).items()}, outputs={}, metadata=metadata or {})
    return sha(json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8"))


def test_g1_a_valid_manifest_is_saved_with_the_digest_of_its_canonical_body(session):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"check", manifest(sources={"s/a.py": b"1"}, metadata={"k": [1]}))
    assert (saved.status, saved.reason, saved.artifact_sha256) == ("saved", "none", "b" * 64)
    assert saved.manifest_sha256 == _expected_manifest_digest(b"check", "b" * 64, {"s/a.py": b"1"}, {"k": [1]})
    assert (session / "probe_custody" / "manifests" / (saved.manifest_sha256 + ".json")).is_file()


def test_g2_a_mapping_proxy_manifest_is_saved_as_a_dict_is(session):
    from types import MappingProxyType
    from g6.harness import probe_custody
    first = probe_custody.save(session, b"check", manifest())
    second = probe_custody.save(session, b"check", MappingProxyType(manifest()))
    assert (second.status, second.manifest_sha256) == ("saved", first.manifest_sha256)


@pytest.mark.parametrize("given,patch", [
    (dict(review_sha256="bad", artifact_sha256="b" * 64), "b" * 64),       # patch kept on an error
    (dict(review_sha256="a" * 64, artifact_sha256="B" * 64), ""),           # not lowercase: no patch
    (dict(review_sha256="a" * 64), ""),
    (["artifact_sha256"], ""),                                             # not a Mapping
])
def test_g3_error_results_keep_the_patch_only_when_it_is_a_digest(session, given, patch):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"x", given)
    assert (saved.status, saved.reason, saved.artifact_sha256) == ("error", "io", patch)
    assert (saved.manifest_sha256, saved.source_bytes, saved.artifacts) == (sha(b""), 0, 0)


class NotAMapping:
    """Has get() but is no Mapping: the guard must not read its patch."""

    def get(self, key, default=None):
        return "b" * 64

    def __iter__(self):
        return iter(["review_sha256", "artifact_sha256"])


def test_g4_an_object_with_get_that_is_no_mapping_carries_no_patch(session):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"x", NotAMapping())
    assert (saved.status, saved.reason, saved.artifact_sha256) == ("error", "io", "")


def test_g5_an_unsafe_folder_keeps_the_patch_on_its_error(home):
    from g6.harness import probe_custody
    saved = probe_custody.save(home / "elsewhere", b"x", manifest())
    assert (saved.status, saved.reason, saved.artifact_sha256) == ("error", "unsafe_path", "b" * 64)


def test_g6_a_host_mapping_raising_later_keeps_the_patch_it_gave(session):
    """The guard read a valid patch; a later raise (items) still answers io with that patch."""
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"x", manifest(sources=HostMapping({"a": b"1"}, "items", KeyError("x"))))
    assert (saved.status, saved.reason, saved.artifact_sha256) == ("error", "io", "b" * 64)


# ---------------------------------------------------------------------------------------------------------------
# W3-2. Contract sentence 1: "a short name, `..` or case variant of the two names below the home is read as that
# same folder." A case variant of a session folder that is not made yet is refused as unsafe_path, while the
# folder as completion_hook.folder() returns it is made and saved.
# ---------------------------------------------------------------------------------------------------------------
@pytest.mark.skipif(os.name != "nt", reason="Windows: case-insensitive names")
def test_w3_2_a_case_variant_of_a_session_folder_not_made_yet_is_unsafe_path_as_the_contract_states(session):
    from g6.harness import probe_custody
    assert not session.exists()
    alias = session.parent / session.name.upper()
    saved = probe_custody.save(str(alias), b"x", manifest())
    # LEAD NOTE 2026-12-01 (W3-2, contract wording): the contract now says a case variant of a session folder not
    # yet made is `unsafe_path` (only existing names are read through a variant); this pins that, and the sentence.
    assert (saved.status, saved.reason) == ("error", "unsafe_path"), (saved.status, saved.reason)
    assert not session.exists()
    contract = " ".join((Path(__file__).resolve().parents[2] / "docs/product_global_specs/w1_custody_contract.md")
                        .read_text(encoding="utf-8").split())
    # LEAD NOTE 2026-12-01 (W1a follow-up, R4-2 and R4-5): renamed to what it pins; the sentence now reads "a name".
    assert "A case variant of a name not yet made is `unsafe_path`" in contract


@pytest.mark.skipif(os.name != "nt", reason="Windows: case-insensitive names")
def test_w3_2_control_the_same_spelling_of_a_folder_not_made_yet_is_saved(session):
    from g6.harness import probe_custody
    assert not session.exists()
    saved = probe_custody.save(session, b"x", manifest())
    assert (saved.status, saved.reason) == ("saved", "none")


@pytest.mark.skipif(os.name != "nt", reason="Windows: case-insensitive names")
@pytest.mark.parametrize("spell", ["upper_session", "upper_loop", "both"])
def test_w3_2_control_a_case_variant_of_an_existing_session_folder_is_that_folder(session, home, spell):
    from g6.harness import probe_custody
    session.mkdir(parents=True)
    loop = "COMPLETION_LOOP" if spell in ("upper_loop", "both") else "completion_loop"
    name = session.name.upper() if spell in ("upper_session", "both") else session.name
    saved = probe_custody.save(str(home / loop / name), b"x", manifest())
    assert (saved.status, saved.reason) == ("saved", "none")
    assert (session / "probe_custody" / "manifests" / (saved.manifest_sha256 + ".json")).is_file()


@pytest.mark.parametrize("made", [True, False])
def test_w3_2_control_dot_dot_below_the_home_is_that_folder(session, home, made):
    from g6.harness import probe_custody
    if made:
        session.mkdir(parents=True)
    alias = f"{home}{os.sep}completion_loop{os.sep}{session.name}{os.sep}..{os.sep}{session.name}"
    saved = probe_custody.save(alias, b"x", manifest())
    assert (saved.status, saved.reason) == ("saved", "none")
    assert (session / "probe_custody").is_dir()


@pytest.mark.skipif(os.name != "nt", reason="8.3 short names are a Windows file-system feature")
def test_w3_2_control_a_short_name_of_a_folder_above_the_home_is_unsafe_path(session, home):
    from g6.harness import probe_custody
    session.mkdir(parents=True)
    above = home.parent
    short = short_name(above)
    if short is None or short == above:
        pytest.skip("no 8.3 name for the folder above the home")
    saved = probe_custody.save(str(short / home.name / "completion_loop" / session.name), b"x", manifest())
    assert (saved.status, saved.reason) == ("error", "unsafe_path")
    assert not (session / "probe_custody").exists()


@pytest.mark.parametrize("level", ["home", "above"])
def test_w3_2_control_a_link_for_the_home_or_a_folder_above_it_is_unsafe_path(session, home, tmp_path, level):
    from g6.harness import probe_custody
    session.mkdir(parents=True)
    link = tmp_path / "link"
    target = home if level == "home" else home.parent
    junction(target, link)
    try:
        spelled = link / "completion_loop" / session.name if level == "home" else \
            link / home.name / "completion_loop" / session.name
        saved = probe_custody.save(str(spelled), b"x", manifest())
    finally:
        unlink_junction(link)
    assert (saved.status, saved.reason) == ("error", "unsafe_path")
    assert not (session / "probe_custody").exists()


# ---------------------------------------------------------------------------------------------------------------
# Contract sentence 2 (Limit on signal_admission.record): true against the real registry, not only a fake writer.
# ---------------------------------------------------------------------------------------------------------------
def test_s2_a_hand_built_admitted_admission_passes_the_real_registry_schema(monkeypatch):
    from g6.harness import signal_admission as sa
    from g6.harness.workflow import typed_schema, typed_writer
    from g6.harness.workflow_boundary import EventBoundary
    calls = []
    monkeypatch.setattr(typed_writer, "append_typed", lambda *a, **kw: calls.append(kw) or typed_writer.WriteResult(
        "written"))
    sa.record(EventBoundary(None, "a" * 64, "b" * 32, "c" * 64, "repair"), sa.Admission(True, "pass"),
              artifact_sha256="d" * 64)
    [kw] = calls
    data = kw["data"]
    assert not typed_schema.validate("signal_calibration", dict(data, w_version=1, session_id="c" * 64, seq=0,
                                                                phase="repair"))
    assert data["admitted"] is True and data["family"] == "unknown" and data["n_correct"] == 0


def test_s2_control_the_limit_sentence_names_the_record_it_limits():
    text = " ".join(CONTRACT.read_text(encoding="utf-8").split())
    at = text.index("Limit: `record` does not check that an admission is one `load` could return")
    assert "`signal_admission.record` requires the exact `Admission` class" in text[max(0, at - 300):at]
