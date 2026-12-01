"""Review 2 of the W1a custody follow-up (b78a1cbd, c7c3c584). Self-contained; findings with controls beside them."""
import ctypes
import hashlib
import itertools
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "docs/product_global_specs/w1_custody_contract.md"
CLOSED = {"io", "unsafe_path", "digest_mismatch"}
windows = pytest.mark.skipif(os.name != "nt", reason="Windows per-folder case sensitivity and short names")


def sha(body):
    return hashlib.sha256(body).hexdigest()


def manifest(review="a" * 64, **changes):
    return dict(review_sha256=review, artifact_sha256="b" * 64, **changes)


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
    return folder("w1afu2-review-session")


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


def _short_name(path):
    buffer = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024):
        return None
    name = Path(buffer.value).name
    return None if name == path.name else name


def _tree(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))


# ---------------------------------------------------------------------------------------------------------------
# W1. The reworded sentence, word for word, over every flag combination of home (H), loop folder (L) and session (S).
# "a short name or `..` of the two names below the home, once they exist, is read as that same folder, and so (on
# Windows) is a case variant of them unless the folder holding that name is case-sensitive, when it is
# `unsafe_path`." The home holds the loop's name; the loop folder holds the session's name.
# Each spelling saves under its own review id; "read as that folder" means the save lands in the real session (its
# index is there) and load through the same spelling returns the bytes; `unsafe_path` means save writes nothing and
# load raises ValueError('unsafe_path').
# ---------------------------------------------------------------------------------------------------------------
def _make(home, session, h, lp, s):
    if h:
        _flag(home, "enable")
    session.parent.mkdir()
    _flag(session.parent, "enable" if lp else "disable")
    session.mkdir()
    _flag(session, "enable" if s else "disable")
    assert (_flagged(home), _flagged(session.parent), _flagged(session)) == (h, lp, s)


def _spellings(home, session, h, lp):
    loop, hexname = session.parent.name, session.name
    short_loop, short_session = _short_name(session.parent), _short_name(session)
    rows = {
        "exact": (home / loop / hexname, True),
        "loop-variant": (home / loop.upper() / hexname, not h),
        "session-variant": (home / loop / hexname.upper(), not lp),
        "both-variants": (home / loop.upper() / hexname.upper(), not (h or lp)),
        "dotdot-loop": (Path(str(home / loop) + os.sep + ".." + os.sep + loop) / hexname, True),
        "dotdot-session": (Path(str(session) + os.sep + ".." + os.sep + hexname), True),
    }
    if short_loop:
        rows["short-loop"] = (home / short_loop / hexname, True)
        rows["short-loop+session-variant"] = (home / short_loop / hexname.upper(), not lp)
    if short_session:
        rows["short-session"] = (home / loop / short_session, True)
        rows["loop-variant+short-session"] = (home / loop.upper() / short_session, not h)
    return rows


def _save_and_load(session, spelling, review):
    from g6.harness import probe_custody
    before = _tree(session.parent.parent)
    saved = probe_custody.save(str(spelling), b"x", manifest(review))
    landed = (session / "probe_custody" / (review + ".json")).is_file()
    wrote = _tree(session.parent.parent) != before
    try:
        loaded = ("bytes", probe_custody.load(str(spelling), sha(b"x")) == b"x")
    except ValueError as exc:
        loaded = ("ValueError", str(exc))
    return (saved.status, saved.reason), landed, wrote, loaded


@windows
@pytest.mark.parametrize("h,lp,s", list(itertools.product((False, True), repeat=3)),
                         ids=lambda v: "on" if v else "off")
def test_w1_every_spelling_in_every_flag_combination_is_as_the_reworded_sentence_says(home, session, h, lp, s):
    from g6.harness import probe_custody
    _make(home, session, h, lp, s)
    assert probe_custody.save(str(session), b"x", manifest("f" * 64)).status == "saved"   # load has a manifest
    wrong = {}
    for i, (name, (spelling, read)) in enumerate(_spellings(home, session, h, lp).items()):
        review = f"{i:x}" * 64
        saved, landed, wrote, loaded = _save_and_load(session, spelling, review[:64])
        if read:
            ok = saved == ("saved", "none") and landed and loaded == ("bytes", True)
        else:
            ok = saved == ("error", "unsafe_path") and not wrote and loaded == ("ValueError", "unsafe_path")
        if not ok:
            wrong[name] = (str(spelling), "read" if read else "unsafe_path", saved, landed, wrote, loaded)
    assert not wrong, wrong


@windows
@pytest.mark.parametrize("h,lp", list(itertools.product((False, True), repeat=2)), ids=lambda v: "on" if v else "off")
def test_w2_names_not_yet_made_in_every_flag_combination(home, session, h, lp):
    # "A case variant of a name not yet made is `unsafe_path`": the session is not made; the loop folder is.
    from g6.harness import probe_custody
    if h:
        _flag(home, "enable")
    session.parent.mkdir()
    _flag(session.parent, "enable" if lp else "disable")
    loop, hexname = session.parent.name, session.name
    variant = probe_custody.save(str(home / loop / hexname.upper()), b"x", manifest())
    assert (variant.status, variant.reason) == ("error", "unsafe_path")
    assert not session.exists() and _tree(home) == [loop]
    # the loop's case variant names a folder that exists: read as it unless the home (holding it) is case-sensitive
    loop_variant = probe_custody.save(str(home / loop.upper() / hexname), b"x", manifest())
    expected = ("error", "unsafe_path") if h else ("saved", "none")
    assert (loop_variant.status, loop_variant.reason) == expected
    assert session.exists() is (not h)


@windows
def test_w3_control_nothing_made_both_names_variant_is_unsafe_path_and_exact_is_saved(home, session):
    from g6.harness import probe_custody
    variant = probe_custody.save(str(home / "COMPLETION_LOOP" / session.name), b"x", manifest())
    assert (variant.status, variant.reason) == ("error", "unsafe_path") and _tree(home) == []
    exact = probe_custody.save(str(session), b"x", manifest())
    assert (exact.status, exact.reason) == ("saved", "none")


@windows
def test_w4_a_short_name_of_the_home_is_unsafe_path_as_the_first_clause_says(home, session):
    from g6.harness import probe_custody
    session.mkdir(parents=True)
    short = _short_name(home)
    if not short:
        pytest.skip("no 8.3 name for the home")
    saved = probe_custody.save(str(home.parent / short / session.parent.name / session.name), b"x", manifest())
    assert (saved.status, saved.reason) == ("error", "unsafe_path")
    assert "A link or short name for the home or any folder above it is `unsafe_path`" in contract_text()


# ---------------------------------------------------------------------------------------------------------------
# F-A. A short name spelled in another case. The sentence says "a short name ... of the two names below the home ... is
# read as that same folder" with no condition, and puts only "a case variant of them" (the two names) under the
# case-sensitive exception. A lower-case short name in a case-sensitive holding folder is `unsafe_path`.
# ---------------------------------------------------------------------------------------------------------------
@windows
def test_fa_a_lower_case_short_name_of_the_loop_in_a_case_sensitive_home_is_unsafe_path_as_the_contract_states(
        home, session):
    # LEAD NOTE 2026-12-01 (ruling G2): the sentence now puts a case variant of a short name under the holding-folder
    # rule ("a case variant of them or of their short names unless the folder holding that name is case-sensitive"),
    # so this spelling in a case-sensitive home is `unsafe_path`, as observed.
    from g6.harness import probe_custody
    _flag(home, "enable")
    session.mkdir(parents=True)
    short = _short_name(session.parent)
    if not short or short.lower() == short:
        pytest.skip("no 8.3 name with letters for the loop folder")
    saved = probe_custody.save(str(home / short.lower() / session.name), b"x", manifest())
    assert ("a case variant of them or of their short names unless the folder holding that name is case-sensitive, "
            "when it is `unsafe_path`") in contract_text()
    assert (saved.status, saved.reason) == ("error", "unsafe_path"), (short.lower(), saved.status, saved.reason)
    assert not (session / "probe_custody").exists()


@windows
def test_fa_control_the_short_name_as_made_in_a_case_sensitive_home_and_lower_case_in_a_plain_home_are_read(
        home, session):
    from g6.harness import probe_custody
    _flag(home, "enable")
    session.mkdir(parents=True)
    short = _short_name(session.parent)
    if not short:
        pytest.skip("no 8.3 name for the loop folder")
    exact = probe_custody.save(str(home / short / session.name), b"x", manifest())
    assert (exact.status, exact.reason) == ("saved", "none")
    _flag(home, "disable")
    lower = probe_custody.save(str(home / short.lower() / session.name), b"x", manifest("c" * 64))
    assert (lower.status, lower.reason) == ("saved", "none")


# ---------------------------------------------------------------------------------------------------------------
# F-B (pre-existing, outside this diff). "save accepts the folder returned by completion_hook.folder(session_id)":
# folder() answers the name on disk (state_path resolves it), so when the loop or session folder was made in another
# case, folder()'s own answer is refused.
# ---------------------------------------------------------------------------------------------------------------
@windows
@pytest.mark.parametrize("which", ["loop", "session"])
def test_fb_a_folder_made_on_disk_in_another_case_is_unsafe_path_as_the_limit_states(home, which):
    # LEAD NOTE 2026-12-01 (ruling G3, pre-existing): stated as a Limit in the contract, not changed in code; only the
    # same user can make the folder in another case, and the refusal saves nothing.
    from g6.harness import probe_custody
    from g6.harness.completion_hook import folder
    hexname = folder("fb").name
    made = home / "Completion_Loop" / hexname if which == "loop" else home / "completion_loop" / hexname.upper()
    made.mkdir(parents=True)
    given = folder("fb")
    saved = probe_custody.save(given, b"x", manifest())
    assert (saved.status, saved.reason) == ("error", "unsafe_path"), (str(given.relative_to(home)), saved.reason)
    assert ("Limit: on Windows, a loop or session folder that was made on disk under another case (`Completion_Loop`, "
            "or a session in upper-case hex) is `unsafe_path`, even as `completion_hook.folder()` returns it.") in (
        contract_text())


def test_fb_control_the_folder_completion_hook_returns_is_accepted(home):
    from g6.harness import probe_custody
    from g6.harness.completion_hook import folder
    folder("fb").mkdir(parents=True)
    saved = probe_custody.save(folder("fb"), b"x", manifest())
    assert (saved.status, saved.reason) == ("saved", "none")


# ---------------------------------------------------------------------------------------------------------------
# L. load's new handler (probe_custody.py:264-269): `except Exception`, `_reason` read guarded, `io` if that raises.
# ---------------------------------------------------------------------------------------------------------------
class HostFolder:
    def __init__(self, error):
        self.error = error

    def __fspath__(self):
        raise self.error


def _outcome(folder, digest="a" * 64):
    from g6.harness import probe_custody
    try:
        return ("returned", probe_custody.load(folder, digest))
    except ValueError as exc:
        return (type(exc).__name__, str(exc), exc.__cause__, exc.__suppress_context__)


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
def test_l1_an_interrupt_raised_while_load_reads_the_host_exception_propagates(home, make, kind):
    from g6.harness import probe_custody
    interrupt = kind("while reading")
    caught = None
    try:   # not pytest.raises: its isinstance check reads a raw escaping host exception's __class__, which interrupts
        probe_custody.load(HostFolder(make(interrupt)("host failure")), "a" * 64)
    except BaseException as exc:  # noqa: BLE001 - what escapes is the observation
        caught = exc
    same, name, caught = caught is interrupt, type(caught).__name__, None   # no repr of a raw host exception
    assert same, name


@pytest.mark.parametrize("kind", [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_l1_an_interrupt_from_the_host_folder_itself_propagates(home, kind):
    from g6.harness import probe_custody
    interrupt = kind("host")
    caught = None
    try:
        probe_custody.load(HostFolder(interrupt), "a" * 64)
    except BaseException as exc:  # noqa: BLE001 - what escapes is the observation
        caught = exc
    same, name, caught = caught is interrupt, type(caught).__name__, None   # no repr of a raw host exception
    assert same, name


class TextlessValueError(ValueError):
    def __str__(self):
        return 1


class LookupText(ValueError):
    def __str__(self):
        raise KeyError("host text table")


class RecursiveText(ValueError):
    def __str__(self):
        return str(self)


class DigestText(ValueError):
    def __str__(self):
        return "digest_mismatch"


class SpoofsRefusal(Exception):
    @property
    def __class__(self):
        from g6.core.storage import PathRefused
        return PathRefused


def _refusal():
    from g6.core.storage import PathRefused
    return PathRefused("host refusal")


@pytest.mark.parametrize("error,reason", [
    (TextlessValueError("x"), "io"), (LookupText("x"), "io"), (RecursiveText("x"), "io"),
    (RuntimeError("host"), "io"), (LookupError("host"), "io"), (StopIteration(), "io"),
    (ExceptionGroup("host", [OSError("x")]), "io"), (DigestText("x"), "digest_mismatch"),
    (SpoofsRefusal("x"), "unsafe_path"), (_refusal(), "unsafe_path")],
    ids=["textless", "lookup-str", "recursive-str", "runtime", "lookup", "stopiteration", "group", "digest-text",
         "spoofed-class", "pathrefused"])
def test_l2_a_host_folder_failure_is_exactly_its_closed_reason_and_hides_the_host_exception(home, error, reason):
    outcome = _outcome(HostFolder(error))
    assert outcome == ("ValueError", reason, None, True), outcome


def test_l3_control_a_refused_path_is_unsafe_path_not_io(home, session, tmp_path):
    from g6.harness import probe_custody
    session.mkdir(parents=True)
    saved = probe_custody.save(str(session), b"x", manifest())
    assert saved.status == "saved"
    assert _outcome(str(tmp_path), saved.check_sha256)[:2] == ("ValueError", "unsafe_path")       # outside
    assert _outcome(str(session), "A" * 64)[:2] == ("ValueError", "unsafe_path")                  # digest spelling
    assert _outcome(None, saved.check_sha256)[:2] == ("ValueError", "io")                          # no path
    assert _outcome(str(session), sha(b"never saved"))[:2] == ("ValueError", "io")                 # not named
    assert _outcome(str(session), saved.check_sha256) == ("returned", b"x")


def test_l4_a_hard_linked_blob_is_unsafe_path_and_a_changed_blob_is_digest_mismatch(home, session):
    from g6.harness import probe_custody
    session.mkdir(parents=True)
    saved = probe_custody.save(str(session), b"x", manifest())
    blob = session / "probe_custody" / "blobs" / (saved.check_sha256 + ".bin")
    blob.write_bytes(b"y")
    assert _outcome(str(session), saved.check_sha256)[:2] == ("ValueError", "digest_mismatch")
    blob.write_bytes(b"x")
    os.link(blob, session / "second-name")
    assert _outcome(str(session), saved.check_sha256)[:2] == ("ValueError", "unsafe_path")


@pytest.mark.parametrize("change", ["changed", "oversized", "ok"])
def test_l5_load_leaves_no_file_open_while_its_refusal_is_held(home, session, change):
    # The raised ValueError keeps the host exception as __context__ (suppressed, not dropped), and with it the frames
    # that read the blob. Replacing the blob fails on Windows while any handle to it is still open.
    from g6.harness import probe_custody
    session.mkdir(parents=True)
    saved = probe_custody.save(str(session), b"x", manifest())
    blob = session / "probe_custody" / "blobs" / (saved.check_sha256 + ".bin")
    if change == "changed":
        blob.write_bytes(b"y")
    elif change == "oversized":
        blob.write_bytes(b"x" * (64 * 1024 + 1))
    held = None
    try:
        held = probe_custody.load(str(session), saved.check_sha256)
    except ValueError as exc:
        held = exc
    assert (change == "ok") is (held == b"x")
    other = session / "replacement"
    other.write_bytes(b"x")
    os.replace(other, blob)                         # raises PermissionError if load left the blob open
    assert blob.read_bytes() == b"x" and held is not None
