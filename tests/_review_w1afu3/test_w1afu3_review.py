"""Review 3 of the W1a custody follow-up (ddb1ede2, fd1cd86b). Self-contained; findings with controls beside them."""
import ctypes
import hashlib
import itertools
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "docs/product_global_specs/w1_custody_contract.md"
windows = pytest.mark.skipif(os.name != "nt", reason="Windows per-folder case sensitivity and short names")
SENTENCE = ("a short name or `..` of the two names below the home, once they exist, is read as that same folder, and so "
            "(on Windows) is a case variant of them or of their short names unless the folder holding that name is "
            "case-sensitive, when it is `unsafe_path`.")
LIMIT = ("Limit: on Windows, a loop or session folder that was made on disk under another case (`Completion_Loop`, or a "
         "session in upper-case hex) is `unsafe_path`, even as `completion_hook.folder()` returns it.")


def sha(body):
    return hashlib.sha256(body).hexdigest()


def manifest(review="a" * 64, **changes):
    return dict(review_sha256=review, artifact_sha256="b" * 64, **changes)


def contract_text():
    return " ".join(CONTRACT.read_text(encoding="utf-8").split())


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


def _session_id():
    # a session whose 8.3 name holds a letter, so a case variant of the short name differs from it
    from g6.harness.completion_hook import folder
    for i in itertools.count():
        name = folder(f"w1afu3-{i}").name
        if any(c.isalpha() for c in name[:6]):
            return f"w1afu3-{i}"


def _dirs(top):
    # every folder below `top`, probe_custody's own contents left out (the save under each spelling adds files there)
    found = []
    for here, names, _ in os.walk(top):
        names[:] = [n for n in names if n != "probe_custody"]
        found.extend(os.path.relpath(os.path.join(here, n), top) for n in names)
    return sorted(found)


# ---------------------------------------------------------------------------------------------------------------
# W. The whole custody paragraph, every spelling, every flag combination. Four folders carry a flag: P (the folder
# holding the home), H (the home, holding the loop's name), L (the loop folder, holding the session's name), S (the
# session). The spelled path is <home part>\<loop part>\<session part>; each part is one of the spellings below.
# The paragraph says:
#   home: "A link or short name for the home or any folder above it is `unsafe_path`" (short, short-swapcase).
#         A case variant and `..` of the home are not named (expected: read unless P is case-sensitive / read).
#   loop and session: SENTENCE. Long-name exact, short, `..` (and `..` whose dropped part is a variant): read.
#         A case variant of the long name or of the short name, or `..` ending in one: read unless the HOLDING folder
#         (H for the loop, L for the session) is case-sensitive, then `unsafe_path`.
# "Read as that folder": save lands in the real session (its index is there) and load through the same spelling
# returns the bytes. `unsafe_path`: save adds no folder and no index anywhere, and load raises ValueError('unsafe_path').
# ---------------------------------------------------------------------------------------------------------------
def _flip_first_letter(name):
    i = next(i for i, c in enumerate(name) if c.isalpha())
    return name[:i] + name[i].swapcase() + name[i + 1:]


def _parts(name, short, holder_flag, *, stated_home=False):
    sep = os.sep
    rows = {"exact": (name, "read"), "dotdot": (name + sep + ".." + sep + name, "read"),
            "upper": (name.upper(), "variant"), "one-letter": (_flip_first_letter(name), "variant"),
            "dotdot-into-variant": (name + sep + ".." + sep + name.upper(), "variant"),
            "variant-dotdot-into-exact": (name.upper() + sep + ".." + sep + name, "read")}
    if short:
        rows["short"] = (short, "short-home" if stated_home else "read")
        rows["short-lower"] = (short.lower(), "short-home" if stated_home else "variant")
        rows["short-one-letter"] = (_flip_first_letter(short), "short-home" if stated_home else "variant")
        rows["short-dotdot-into-exact"] = (short + sep + ".." + sep + name, "read")
        rows["dotdot-into-short-lower"] = (name + sep + ".." + sep + short.lower(),
                                           "short-home" if stated_home else "variant")
    out = {}
    for key, (text, kind) in rows.items():
        if kind == "variant":
            out[key] = (text, not holder_flag)
        elif kind == "short-home":
            out[key] = (text, False)
        else:
            out[key] = (text, True)
    return out


@windows
@pytest.mark.parametrize("p,h,lp,s", list(itertools.product((False, True), repeat=4)),
                         ids=lambda v: "on" if v else "off")
def test_w_every_spelling_of_home_loop_and_session_is_as_the_paragraph_says(tmp_path, monkeypatch, p, h, lp, s):
    from g6.harness import probe_custody
    from g6.harness.completion_hook import folder
    holder = tmp_path / "holder"
    holder.mkdir()
    _flag(holder, "enable" if p else "disable")
    home = holder / "a-long-g6-home-name"
    home.mkdir()
    monkeypatch.setenv("G6_HOME", str(home))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.delenv("G6_PROBE_CUSTODY", raising=False)
    _flag(home, "enable" if h else "disable")
    session = folder(_session_id())
    session.parent.mkdir()
    _flag(session.parent, "enable" if lp else "disable")
    session.mkdir()
    _flag(session, "enable" if s else "disable")
    assert (_flagged(holder), _flagged(home), _flagged(session.parent), _flagged(session)) == (p, h, lp, s)
    shorts = {"home": _short_name(home), "loop": _short_name(session.parent), "session": _short_name(session)}
    assert all(shorts.values()), shorts                         # the 8.3 names this matrix needs were made
    assert probe_custody.save(str(session), b"x", manifest("f" * 64)).status == "saved"   # load has a manifest
    homes = _parts(home.name, shorts["home"], p, stated_home=True)
    loops = _parts(session.parent.name, shorts["loop"], h)
    sessions = _parts(session.name, shorts["session"], lp)
    wrong, counted = {}, 0
    for (hk, (ht, hr)), (lk, (lt, lr)), (sk, (st, sr)) in itertools.product(homes.items(), loops.items(),
                                                                            sessions.items()):
        if hk != "exact" and not (lk in ("exact", "upper", "short-lower") and sk in ("exact", "upper", "short-lower")):
            continue                     # every home spelling with a few loop/session ones; all loop x session pairs
        counted += 1
        spelling = str(holder) + os.sep + ht + os.sep + lt + os.sep + st
        read = hr and lr and sr
        review = sha(spelling.encode())
        before = _dirs(tmp_path)
        saved = probe_custody.save(spelling, b"x", manifest(review))
        landed = (session / "probe_custody" / (review + ".json")).is_file()
        try:
            loaded = ("bytes", probe_custody.load(spelling, sha(b"x")) == b"x")
        except ValueError as exc:
            loaded = ("ValueError", str(exc))
        if read:
            ok = (saved.status, saved.reason) == ("saved", "none") and landed and loaded == ("bytes", True)
        else:
            ok = ((saved.status, saved.reason) == ("error", "unsafe_path") and not landed and _dirs(tmp_path) == before
                  and loaded == ("ValueError", "unsafe_path"))
        if not ok:
            wrong[f"{hk}/{lk}/{sk}"] = ("read" if read else "unsafe_path", (saved.status, saved.reason), landed,
                                        loaded)
    assert counted > 150
    assert not wrong, (len(wrong), dict(list(wrong.items())[:12]))


@windows
@pytest.mark.parametrize("h,lp", list(itertools.product((False, True), repeat=2)), ids=lambda v: "on" if v else "off")
def test_w_control_case_variants_of_short_names_differ_from_the_short_names_and_the_sentence_is_whole(
        tmp_path, monkeypatch, h, lp):
    # the variant rows above are real variants (the short names hold letters), and the sentence is the one checked
    from g6.harness.completion_hook import folder
    home = tmp_path / "a-long-g6-home-name"
    home.mkdir()
    monkeypatch.setenv("G6_HOME", str(home))
    _flag(home, "enable" if h else "disable")
    session = folder(_session_id())
    session.parent.mkdir()
    _flag(session.parent, "enable" if lp else "disable")
    session.mkdir()
    for named in (session.parent, session):
        short = _short_name(named)
        assert short and short.lower() != short, (named.name, short)
    assert SENTENCE in contract_text()


# ---------------------------------------------------------------------------------------------------------------
# NY. Names not yet made, every flag of the folders that exist: "A case variant of a name not yet made is
# `unsafe_path`", for save and load, and the refused save makes nothing.
# ---------------------------------------------------------------------------------------------------------------
@windows
@pytest.mark.parametrize("h,lp", list(itertools.product((False, True), repeat=2)), ids=lambda v: "on" if v else "off")
def test_ny_a_case_variant_of_a_name_not_yet_made_is_unsafe_path(tmp_path, monkeypatch, h, lp):
    from g6.harness import probe_custody
    from g6.harness.completion_hook import folder
    home = tmp_path / "a-long-g6-home-name"
    home.mkdir()
    monkeypatch.setenv("G6_HOME", str(home))
    _flag(home, "enable" if h else "disable")
    session = folder(_session_id())
    loop, hexname = session.parent.name, session.name
    wrong = {}
    # nothing made: loop variant (session exact or variant)
    cases = [("loop-not-made", home / loop.upper() / hexname), ("loop-and-session-not-made", home / loop.upper()
                                                                / hexname.upper())]
    for key, spelling in cases:
        saved = probe_custody.save(str(spelling), b"x", manifest())
        if (saved.status, saved.reason) != ("error", "unsafe_path") or _dirs(tmp_path) != ["a-long-g6-home-name"]:
            wrong[key] = (saved.status, saved.reason, _dirs(tmp_path))
    session.parent.mkdir()
    _flag(session.parent, "enable" if lp else "disable")
    for key, spelling in [("session-not-made", home / loop / hexname.upper()),
                          ("session-not-made-swapcase", home / loop / hexname.swapcase())]:
        before = _dirs(tmp_path)
        saved = probe_custody.save(str(spelling), b"x", manifest())
        try:
            probe_custody.load(str(spelling), sha(b"x"))
            loaded = "returned"
        except ValueError as exc:
            loaded = str(exc)
        if (saved.status, saved.reason, loaded) != ("error", "unsafe_path", "unsafe_path") or _dirs(tmp_path) != before:
            wrong[key] = (saved.status, saved.reason, loaded)
    assert not wrong, wrong


# ---------------------------------------------------------------------------------------------------------------
# LIM. The new Limit: "on Windows, a loop or session folder that was made on disk under another case
# (`Completion_Loop`, or a session in upper-case hex) is `unsafe_path`, even as `completion_hook.folder()` returns it."
# Which folders, which reply (save and load), and does folder() return it in every flag combination?
# ---------------------------------------------------------------------------------------------------------------
def _home(tmp_path, monkeypatch, h):
    home = tmp_path / "a-long-g6-home-name"
    home.mkdir()
    monkeypatch.setenv("G6_HOME", str(home))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.delenv("G6_PROBE_CUSTODY", raising=False)
    _flag(home, "enable" if h else "disable")
    return home


def _replies(given):
    from g6.harness import probe_custody
    saved = probe_custody.save(given, b"x", manifest())
    try:
        probe_custody.load(given, sha(b"x"))
        loaded = "returned"
    except ValueError as exc:
        loaded = str(exc)
    return (saved.status, saved.reason), loaded


@windows
@pytest.mark.parametrize("which", ["Completion_Loop", "COMPLETION_LOOP", "session-upper", "session-first-upper",
                                   "both"])
def test_lim_a_folder_made_in_another_case_in_a_plain_holder_is_unsafe_path_for_save_and_load(tmp_path, monkeypatch,
                                                                                              which):
    from g6.harness.completion_hook import folder
    home = _home(tmp_path, monkeypatch, False)
    sid = _session_id()
    hexname = folder(sid).name
    first = next(i for i, c in enumerate(hexname) if c.isalpha())
    loop = {"Completion_Loop": "Completion_Loop", "COMPLETION_LOOP": "COMPLETION_LOOP", "both": "Completion_Loop"}.get(
        which, "completion_loop")
    name = {"session-upper": hexname.upper(), "both": hexname.upper(),
            "session-first-upper": hexname[:first] + hexname[first].upper() + hexname[first + 1:]}.get(which, hexname)
    made = home / loop / name
    made.mkdir(parents=True)
    given = folder(sid)
    assert given.relative_to(home).parts == (loop, name)                   # folder() returns the folder on disk
    replies = {"folder()": _replies(given), "as made": _replies(str(made)),
               "lower words": _replies(str(home / "completion_loop" / hexname))}
    assert replies == {k: (("error", "unsafe_path"), "unsafe_path") for k in replies}, replies
    assert not any(made.iterdir())                                          # nothing saved into it
    assert LIMIT in contract_text()


@windows
@pytest.mark.parametrize("which", ["loop", "session"])
def test_lim_in_a_case_sensitive_holder_folder_returns_a_new_folder_and_save_accepts_it(tmp_path, monkeypatch, which):
    # The Limit is worded without the holding-folder condition. When the folder HOLDING the other-case name is
    # case-sensitive, folder() returns the lower-case words (a folder not yet made), and save makes it and saves:
    # folder()'s answer is not refused. The other-case folder itself stays refused, under every spelling of it.
    from g6.harness.completion_hook import folder
    home = _home(tmp_path, monkeypatch, which == "loop")
    sid = _session_id()
    hexname = folder(sid).name
    if which == "loop":
        made = home / "Completion_Loop" / hexname
        made.mkdir(parents=True)
    else:
        (home / "completion_loop").mkdir()
        _flag(home / "completion_loop", "enable")
        made = home / "completion_loop" / hexname.upper()
        made.mkdir()
    given = folder(sid)
    assert given.relative_to(home).parts == ("completion_loop", hexname)   # not the folder made in another case
    assert _replies(given) == (("saved", "none"), "returned")
    assert _replies(str(made)) == (("error", "unsafe_path"), "unsafe_path")
    assert not any(made.iterdir())
    assert sorted(p.name for p in given.parent.iterdir()) == sorted({hexname, made.name})


@windows
def test_lim_control_a_home_made_in_another_case_is_accepted_as_folder_returns_it(tmp_path, monkeypatch):
    # The Limit names only the loop and session folders: a home whose name on disk differs in case from G6_HOME is
    # resolved by state_path on both sides, so folder()'s answer is accepted.
    from g6.harness import probe_custody
    from g6.harness.completion_hook import folder
    (tmp_path / "A-Long-G6-Home-Name").mkdir()
    monkeypatch.setenv("G6_HOME", str(tmp_path / "a-long-g6-home-name"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    given = folder(_session_id())
    assert given.parent.parent.name == "A-Long-G6-Home-Name"
    given.mkdir(parents=True)
    saved = probe_custody.save(given, b"x", manifest())
    assert (saved.status, saved.reason) == ("saved", "none")
    assert probe_custody.load(given, sha(b"x")) == b"x"


# ---------------------------------------------------------------------------------------------------------------
# G. "the folder is accepted however G6_HOME is spelled, including through a link or a short name", with the folder
# given as folder() returns it; the holder of the home plain or case-sensitive.
# ---------------------------------------------------------------------------------------------------------------
@windows
@pytest.mark.parametrize("p", [False, True], ids=["plain", "sensitive"])
@pytest.mark.parametrize("spell", ["exact", "short", "dotdot", "junction", "upper", "short-lower"])
def test_g_folder_returned_is_accepted_however_g6_home_is_spelled(tmp_path, monkeypatch, p, spell):
    from g6.harness import probe_custody
    from g6.harness.completion_hook import folder
    holder = tmp_path / "holder"
    holder.mkdir()
    _flag(holder, "enable" if p else "disable")
    home = holder / "a-long-g6-home-name"
    home.mkdir()
    short = _short_name(home)
    assert short
    if spell == "junction":
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / "jn"), str(home)], capture_output=True,
                              text=True)
        assert done.returncode == 0, done.stdout or done.stderr
    text = {"exact": str(home), "short": str(holder / short), "dotdot": str(home) + "\\..\\" + home.name,
            "junction": str(tmp_path / "jn"), "upper": str(holder / home.name.upper()),
            "short-lower": str(holder / short.lower())}[spell]
    monkeypatch.setenv("G6_HOME", text)
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    given = folder(_session_id())
    saved = probe_custody.save(given, b"x", manifest())
    assert (saved.status, saved.reason) == ("saved", "none"), (spell, str(given), saved.reason)
    assert probe_custody.load(given, sha(b"x")) == b"x"
    if spell == "junction":
        subprocess.run(["cmd", "/c", "rmdir", str(tmp_path / "jn")], capture_output=True)


# ---------------------------------------------------------------------------------------------------------------
# P. The rest of the paragraph: "A link or short name for the home or any folder above it is `unsafe_path`"; "Other
# folders, linked ancestors in the supplied spelling, reparse points ... are refused"; "A folder that is no path is
# `io`". The holder above the home has a long name here, so it has a short name of its own.
# ---------------------------------------------------------------------------------------------------------------
@windows
def test_p_links_and_short_names_above_or_of_the_home_and_other_folders_are_refused(tmp_path, monkeypatch):
    from g6.harness import probe_custody
    from g6.harness.completion_hook import folder
    holder = tmp_path / "a-long-holder-folder"
    home = holder / "a-long-g6-home-name"
    home.mkdir(parents=True)
    monkeypatch.setenv("G6_HOME", str(home))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    session = folder(_session_id())
    session.mkdir(parents=True)
    loop, hexname = session.parent.name, session.name
    for name, target in (("jholder", holder), ("jhome", home), ("jloop", session.parent), ("jsession", session)):
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / name), str(target)], capture_output=True,
                              text=True)
        assert done.returncode == 0, done.stdout or done.stderr
    inner = home / "completion_loop" / ("1" * 32)
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(inner), str(session)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout or done.stderr
    short_holder = _short_name(holder)
    assert short_holder
    other = home / "completion_loop" / ("0" * 32)
    other.mkdir()
    refused = {
        "short-above": tmp_path / short_holder / home.name / loop / hexname,
        "short-above-lower": tmp_path / short_holder.lower() / home.name / loop / hexname,
        "link-above": tmp_path / "jholder" / home.name / loop / hexname,
        "link-home": tmp_path / "jhome" / loop / hexname,
        "link-loop": tmp_path / "jloop" / hexname,
        "link-session": tmp_path / "jsession",
        "junction-as-session-inside": inner,
        "home-itself": home,
        "loop-itself": session.parent,
        "deeper": session / "probe_custody",
        "other-namespace": home / "other_loop" / hexname,
        "outside": tmp_path,
    }
    wrong = {}
    for key, spelling in refused.items():
        before = _dirs(tmp_path)
        saved = probe_custody.save(str(spelling), b"x", manifest())
        try:
            probe_custody.load(str(spelling), sha(b"x"))
            loaded = "returned"
        except ValueError as exc:
            loaded = str(exc)
        if (saved.status, saved.reason, loaded) != ("error", "unsafe_path", "unsafe_path") or _dirs(tmp_path) != before:
            wrong[key] = (saved.status, saved.reason, loaded)
    # controls: a well-formed session name that holds nothing yet is accepted (only its words are checked); the
    # session as folder() returns it is accepted; a folder that is no path is io
    controls = (probe_custody.save(str(other), b"x", manifest()).status,
                probe_custody.save(str(session), b"x", manifest()).status,
                probe_custody.save(None, b"x", manifest()).reason)
    for name in ("jholder", "jhome", "jloop", "jsession"):
        subprocess.run(["cmd", "/c", "rmdir", str(tmp_path / name)], capture_output=True)
    subprocess.run(["cmd", "/c", "rmdir", str(inner)], capture_output=True)
    assert not wrong, wrong
    assert controls == ("saved", "saved", "io")


# ---------------------------------------------------------------------------------------------------------------
# H. save's handlers (probe_custody.py:156-160, 223-228). Two one-line mutants survive every committed file:
#   S02 `except (Exception, GeneratorExit) as exc` at line 223 (save's committed interrupt tests use KeyboardInterrupt
#       and SystemExit only; load's l1 has GeneratorExit, which kills the same mutant of load's line 264);
#   S12 the error result's `artifact_sha256=error.artifact_sha256` at line 228 replaced by the unfiltered `patch`.
# These pass on fd1cd86b and kill those mutants.
# ---------------------------------------------------------------------------------------------------------------
class RaisingFolder:
    def __init__(self, error):
        self.error = error

    def __fspath__(self):
        raise self.error


@pytest.mark.parametrize("kind", [GeneratorExit, KeyboardInterrupt, SystemExit])
def test_h1_an_interrupt_from_the_host_folder_propagates_out_of_save(tmp_path, monkeypatch, kind):
    from g6.harness import probe_custody
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("G6_PROBE_CUSTODY", raising=False)
    interrupt = kind("host")
    caught = None
    try:
        probe_custody.save(RaisingFolder(interrupt), b"x", manifest())
    except BaseException as exc:  # noqa: BLE001 - what escapes is the observation
        caught = exc
    same, name, caught = caught is interrupt, type(caught).__name__, None
    assert same, name


class PatchThenFail(dict):
    """A host mapping: artifact_sha256 is host text (no digest), and reading review_sha256 then fails."""

    def __init__(self, patch):
        super().__init__(review_sha256="a" * 64, artifact_sha256=patch)

    def get(self, key, default=None):
        if key == "review_sha256":
            raise RuntimeError("host mapping fails")
        return super().get(key, default)


@pytest.mark.parametrize("patch", ["C:\\host\\path\\text", "B" * 64, 7])
def test_h2_a_failing_save_never_carries_a_patch_that_is_no_digest(tmp_path, monkeypatch, patch):
    from g6.harness import probe_custody
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("G6_PROBE_CUSTODY", raising=False)
    saved = probe_custody.save(None, b"x", PatchThenFail(patch))
    assert (saved.status, saved.reason, saved.artifact_sha256) == ("error", "io", "")


def test_h2_control_a_failing_save_keeps_a_digest_patch(tmp_path, monkeypatch):
    from g6.harness import probe_custody
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("G6_PROBE_CUSTODY", raising=False)
    saved = probe_custody.save(None, b"x", PatchThenFail("b" * 64))
    assert (saved.status, saved.reason, saved.artifact_sha256) == ("error", "io", "b" * 64)
