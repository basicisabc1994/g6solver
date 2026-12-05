# Review 1 of "Codex reach, parts A and B" (6e859a43): the hooks-file installer and doctor's hook check.
# Every test uses a temporary home, a temporary CODEX_HOME and a temporary G6_HOME; nothing reads the person's own.
# Names: test_finding_* fail on this commit for the stated reason; test_control_* pass and guard the fixture.
import errno
import json
import os
import random
import stat
from pathlib import Path

import pytest

from g6.cli import doctor, hook_install, setup
from g6.harness import codex_hooks

FOREIGN = b'{\r\n "description" : "my hooks",\r\n "hooks": {"Stop": [ { "hooks": [{"type":"command", "command":"echo mine"}]} ]}\r\n}\r\n'


@pytest.fixture(autouse=True)
def homes(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    return home


@pytest.fixture
def target(homes):
    return homes / ".codex" / "hooks.json"


def offer(*, remove=False, answer="yes"):
    said = []
    setup.codex_hooks(lambda _: answer, said.append, remove=remove)
    return "\n".join(said)


def installed(target) -> bool:
    return target.exists() and hook_install.installed(target.read_bytes(), codex_hooks.configuration())


def receipts(tmp_path) -> list[Path]:
    return [p for p in (tmp_path / "g6").rglob("*") if p.is_file()]


# --- F1: a receipt that no longer matches the file blocks every later install and every removal ------------------

def test_control_install_remove_install_again(target):
    target.write_bytes(FOREIGN)
    assert "were written to" in offer() and installed(target)
    assert "were removed from" in offer(remove=True) and target.read_bytes() == FOREIGN
    assert "were written to" in offer() and installed(target)


@pytest.mark.skipif(os.name != "nt", reason="Windows refuses to replace a file another program holds open")
def test_finding_f1a_a_write_that_fails_leaves_a_receipt_that_blocks_install_for_good(target, tmp_path):
    """Another program holds hooks.json open while the person answers yes (Windows: the replace is refused). G6
    says it left the file alone, which is true. But the receipt it wrote first stays, so once the other program has
    let go, setup refuses to install ('remove that installation before updating') and refuses to remove ('no longer
    matches G6's write'): there is no way out through G6."""
    target.write_bytes(FOREIGN)
    with open(target, "rb"):
        first = offer()
    assert "G6_E_CODEX_HOOK_CONFIG" in first and target.read_bytes() == FOREIGN      # control: refused, untouched
    # LEAD NOTE 2026-12-01 (F1, X1): assert the reinstall before the removal; a removal that works leaves nothing installed.
    second = offer()
    assert installed(target), ("the second install, with nothing in its way, was refused:\n" + second.splitlines()[-1]
                               + f"\nreceipt left by the failed write: {[p.name for p in receipts(tmp_path)]}")
    removal = offer(remove=True)
    assert "were removed from" in removal and target.read_bytes() == FOREIGN, removal.splitlines()[-1]


def test_finding_f1b_a_cross_volume_replace_leaves_the_same_dead_end(target, tmp_path, monkeypatch):
    """G6_HOME on another volume than the Codex home (the code's own comment: 'Cross-volume replacement refuses'):
    stood in for by an os.replace that fails as the system does across volumes. Same dead end, on any platform."""
    target.write_bytes(FOREIGN)
    real = os.replace

    def cross_volume(src, dst, *a, **k):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(os, "replace", cross_volume)
    first = offer()
    assert "G6_E_CODEX_HOOK_CONFIG" in first and target.read_bytes() == FOREIGN      # control: refused, untouched
    assert not [p for p in receipts(tmp_path) if p.name.startswith(".hook-")]         # control: no temporary file left
    monkeypatch.setattr(os, "replace", real)
    second = offer()
    assert installed(target), "after a failed write, install is refused for good:\n" + second.splitlines()[-1]


def test_finding_f1c_the_person_deletes_hooks_json_and_can_never_install_again(target):
    assert "were written to" in offer() and installed(target)        # control
    target.unlink()                                                   # the person's own file, deleted by hand
    # LEAD NOTE 2026-12-01 (F1, X1): assert the reinstall before the removal; a removal that works leaves nothing installed.
    again = offer()
    assert installed(target), "reinstall refused:\n" + again.splitlines()[-1]
    removal = offer(remove=True)
    assert "were removed from" in removal and not target.exists(), removal.splitlines()[-1]


def test_finding_f1d_the_person_takes_g6s_entries_out_by_hand_and_can_never_install_again(target):
    """G6's own removal refuses once the file has any other change (the README's stated limit), so the person edits
    G6's entries out by hand. After that, setup refuses to install them again, and names no way out."""
    target.write_bytes(FOREIGN)
    assert "were written to" in offer() and installed(target)        # control
    target.write_bytes(FOREIGN)
    again = offer()
    assert installed(target), "reinstall refused:\n" + again.splitlines()[-1]


def test_finding_f1e_the_refusal_names_no_step_the_person_can_take(target, monkeypatch):
    """The message for the dead end says 'remove that installation before updating'; the removal it points to
    refuses. Neither names the one thing that would help: the receipt under G6_HOME."""
    # LEAD NOTE 2026-12-01 (F1, X2): under F1 a deleted file installs again with no refusal; the dead end that stays
    # is an earlier receipt for entries other than G6's current ones, and that refusal must name the step out.
    assert "were written to" in offer()
    other = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "another-python -m g6 stop"}]}]}}
    monkeypatch.setattr(codex_hooks, "configuration", lambda: other)
    again = offer()
    assert "earlier installation receipt exists" in again
    assert "hook_install" in again and "--remove-codex-hooks" in again, again.splitlines()[-1]


# --- F2: removal that worked is reported as 'left as it was' ------------------------------------------------------

@pytest.mark.skipif(os.name != "nt", reason="Windows refuses to delete a file another program holds open")
def test_finding_f2_a_removal_that_restored_the_file_is_reported_as_not_done(target, tmp_path):
    target.write_bytes(FOREIGN)
    offer()
    [receipt] = receipts(tmp_path)
    held, said = [], []

    def ask(_):
        held.append(open(receipt, "rb"))      # an indexer or scanner has the receipt open as the person answers
        return "yes"

    try:
        setup.codex_hooks(ask, said.append, remove=True)
    finally:
        for handle in held:
            handle.close()
    restored = target.read_bytes() == FOREIGN
    assert restored                                                   # control: the file WAS restored
    assert not any("left" in line and "as it was" in line for line in said), (
        "the file was restored to its earlier bytes, and G6 reports: " + said[-1])


# --- F3: doctor calls a valid, installed hooks file 'unreadable or malformed' ---------------------------------

def test_control_doctor_reports_installed(target):
    offer()
    assert "are installed" in doctor._codex_hook().detail


def test_finding_f3a_doctor_calls_a_read_only_installed_file_unreadable_or_malformed(target):
    offer()
    os.chmod(target, stat.S_IREAD)             # the person's own choice for their own file; Codex reads it as before
    try:
        check = doctor._codex_hook()
    finally:
        os.chmod(target, stat.S_IREAD | stat.S_IWRITE)
    assert "unreadable or malformed" not in check.detail and "are installed" in check.detail, check.detail


def test_finding_f3b_doctor_calls_an_installed_file_in_a_linked_home_unreadable_or_malformed(target, tmp_path,
                                                                                         monkeypatch):
    """A Codex home reached through a folder link (a junction here; a symlinked home or dotfiles folder elsewhere).
    Setup refusing to WRITE there is its stated caution. Doctor only reads, the bytes hold G6's exact entries, and
    it reports the file as unreadable or malformed."""
    import _winapi
    offer()
    link = tmp_path / "linked-codex"
    _winapi.CreateJunction(str(target.parent), str(link))
    try:
        monkeypatch.setenv("CODEX_HOME", str(link))
        assert (link / "hooks.json").read_bytes() == target.read_bytes()        # control: readable through the link
        check = doctor._codex_hook()
    finally:
        os.rmdir(link)
    assert "unreadable or malformed" not in check.detail, check.detail


# --- F4: doctor's summary --------------------------------------------------------------------------------------

def test_control_doctor_never_reads_as_ready_whatever_the_hooks_file_holds(target, tmp_path, monkeypatch):
    """Absent, installed (trust unknown), rejected, malformed. With no receipt and no setup record the check is
    information: absent is 'ok'; the other three are 'warn'."""
    # LEAD NOTE 2026-12-01 (Doctor, D-2): with no receipt and no setup record the absent state is information ('ok').
    fine = doctor.Check("python", "ok", "fine")
    assert doctor.report([fine])["status"] == "ok"
    states = []
    states.append(doctor._codex_hook())                                          # absent
    offer()
    states.append(doctor._codex_hook())                                          # installed, trust unknown
    target.write_bytes(target.read_bytes()[:-2] + b',"Stop":[]}\n')
    states.append(doctor._codex_hook())                                          # a top-level key Codex rejects
    target.write_bytes(b"{")
    states.append(doctor._codex_hook())                                          # malformed
    assert [doctor.report([fine, check])["status"] for check in states] == ["ok", "warn", "warn", "warn"]
    assert ["not installed" in states[0].detail, "are installed" in states[1].detail,
            "installed but" in states[2].detail and "'Stop'" in states[2].detail,
            "unreadable or malformed" in states[3].detail] == [True] * 4
    assert all("Installed is not trusted; an untrusted hook is skipped without any message." in c.fix for c in states)


def test_finding_f4_doctor_in_the_terminal_says_review_is_not_allowed_right_after_setup_allowed_it(monkeypatch):
    """`g6 doctor` is run from a terminal, where G6_MCP_SENSITIVE is not set: the allowance lives in the client's
    registration. So after a plain `g6 setup --client codex` (which allowed the review), doctor warns that the
    review is not allowed and tells the person to run the setup they have just run."""
    monkeypatch.delenv("G6_MCP_SENSITIVE", raising=False)
    check = doctor._patch_review(os.environ.get("G6_MCP_SENSITIVE", ""))        # as run_checks calls it
    assert doctor._patch_review("patch_review.review").status == "ok"           # control
    # LEAD NOTE 2026-12-01 (Limits, F4; status per D-3): the doctor's own process has no allowance; it says so, says
    # where the review is allowed, and is 'ok'.
    assert ("not allowed in this G6 process" in check.detail and "keep their own allowances" in check.fix
            and check.status == "ok")


# --- F5: the suite's own doctor tests now read the real Codex home ------------------------------------------------

def test_control_doctor_reads_the_hooks_file_of_the_home_when_codex_home_is_unset(homes, monkeypatch):
    seen = []
    monkeypatch.delenv("CODEX_HOME")
    # LEAD NOTE 2026-12-01 (F3, X6): doctor reads the hooks file through hook_install.peek, no longer _checked.
    monkeypatch.setattr(hook_install, "peek", lambda path: seen.append(path))
    doctor._codex_hook()
    assert seen == [homes / ".codex" / "hooks.json"]


@pytest.mark.parametrize("name", ["core/test_doctor.py", "core/test_doctor_isolation.py", "core/test_families.py"])
def test_finding_f5_existing_doctor_tests_do_not_point_the_codex_home_at_a_temporary_folder(name):
    """run_checks() now includes _codex_hook(), which reads hooks.json in CODEX_HOME or the home's .codex. These
    files call run_checks() or `g6 doctor` and set neither, and tests/conftest.py sets G6_HOME only, so a suite run
    reads the person's real ~/.codex/hooks.json. (Read from the source only: this review did not run them.)"""
    tests = Path(__file__).parents[1]
    text = (tests / name).read_text(encoding="utf-8")
    assert "run_checks(" in text or '"doctor"' in text                          # control: the file does reach doctor
    shared = (tests / "conftest.py").read_text(encoding="utf-8")
    isolated = any("CODEX_HOME" in source or 'Path, "home"' in source for source in (text, shared))
    assert isolated, f"tests/{name} reaches doctor's Codex hook check with the real home: no CODEX_HOME, no Path.home"


# --- F6: the removal command's exit code ------------------------------------------------------------------------------

def _args(*flags):
    import argparse
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    return parser.parse_args(list(flags))


def test_finding_f6_remove_codex_hooks_exits_zero_when_it_removed_nothing(target):
    offer()
    said = []
    assert setup.main(_args("--remove-codex-hooks"), ask=lambda _: "yes", say=said.append) == 0 and not target.exists()
    said = []                                                         # control above: a real removal exits 0
    code = setup.main(_args("--remove-codex-hooks"), ask=lambda _: "yes", say=said.append)
    assert "G6_E_CODEX_HOOK_CONFIG" in "\n".join(said)                # control: it was a refusal
    assert code != 0, "a refused removal exits 0, as a removal that worked does"


# --- F7: the copy of the person's bytes that G6 keeps ----------------------------------------------------------------

def _made_with(monkeypatch):
    made, real = {}, os.mkdir

    def mkdir(path, mode=0o777, **kw):
        made[Path(os.fspath(path)).name] = mode
        return real(path, mode, **kw)

    monkeypatch.setattr(os, "mkdir", mkdir)
    return made


def test_control_g6s_session_state_folder_is_asked_for_owner_only(monkeypatch):
    from g6.harness import completion_hook
    made = _made_with(monkeypatch)
    session = completion_hook.folder("review-reach-session")
    with completion_hook._one_prompt(session):
        pass
    assert made[session.name] == 0o700


def test_finding_f7_the_receipt_folder_is_asked_for_with_the_default_mode(target, tmp_path, monkeypatch):
    """The receipt holds the person's whole earlier hooks.json (its commands, whatever they carry), copied out of
    the Codex home. G6's other state folders are made owner-only (control); this one is made with the default mode,
    and the receipt with a plain open(): on POSIX both get the umask's bits (group and world read at 022), whatever
    the mode of the hooks file they copy. (On Windows the mode has no effect; this shows what is asked for.)"""
    made = _made_with(monkeypatch)
    target.write_bytes(FOREIGN)
    offer()
    [receipt] = receipts(tmp_path)
    assert FOREIGN.hex() != "" and receipt.parent.name == "hook_install"               # control
    assert made["hook_install"] == 0o700, oct(made["hook_install"])


# --- controls: what the installer does with the person's bytes (all pass) ---------------------------------------

def _random_json(rng, depth=0):
    kind = rng.choice("sndlob" if depth < 3 else "snb")
    if kind == "s":
        return rng.choice(["", "x", "é ☃", "a\"b\\c", "]}", " ", "Stop", "hooks", "\U0001F600"])
    if kind == "n":
        return rng.choice([0, -1, 1.5, 1e20, 5220])
    if kind == "b":
        return rng.choice([True, False, None])
    if kind == "l":
        return [_random_json(rng, depth + 1) for _ in range(rng.randrange(4))]
    return {f"k{i}{rng.choice(['', ' ', 'é'])}": _random_json(rng, depth + 1) for i in range(rng.randrange(4))}


def _spaced(rng, value, ascii_only):
    """value as JSON text with random legal whitespace between tokens, and either line-end style."""
    pad = lambda: rng.choice(["", " ", "\t", "\n", "\r\n", "  \r\n\t"])  # noqa: E731
    if isinstance(value, dict):
        return "{" + pad() + ("," + pad()).join(
            json.dumps(k, ensure_ascii=ascii_only) + pad() + ":" + pad() + _spaced(rng, v, ascii_only) + pad()
            for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + pad() + ("," + pad()).join(_spaced(rng, v, ascii_only) + pad() for v in value) + "]"
    return json.dumps(value, ensure_ascii=ascii_only)


def _documents():
    rng = random.Random(20261130)
    for number in range(300):
        root = {}
        if rng.random() < 0.5:
            root["description"] = _random_json(rng, 3)
        if rng.random() < 0.8:
            events = rng.sample(["Stop", "UserPromptSubmit", "PreToolUse", "SessionStart", "Other é"], rng.randrange(5))
            root["hooks"] = {event: [{"matcher": "x", "hooks": [_random_json(rng) for _ in range(rng.randrange(3))]}
                                     for _ in range(rng.randrange(3))] for event in events}
        if rng.random() < 0.5:
            root = dict(reversed(list(root.items())))
        ascii_only = rng.random() < 0.5
        text = rng.choice(["", " ", "\r\n"]) + _spaced(rng, root, ascii_only) + rng.choice(["", "\n", "\r\n\r\n ", "\t"])
        yield number, (b"\xef\xbb\xbf" if rng.random() < 0.3 else b"") + text.encode("utf-8")


def test_control_merge_only_inserts_and_keeps_every_original_byte_in_order():
    config = codex_hooks.configuration()
    for number, before in _documents():
        after = hook_install.merge(before, config)
        rest = iter(after)
        assert all(any(old == new for new in rest) for old in before), (number, before)
        assert after.startswith(b"\xef\xbb\xbf") == before.startswith(b"\xef\xbb\xbf"), number
        was, now = json.loads(before.decode("utf-8-sig")), json.loads(after.decode("utf-8-sig"))
        assert hook_install.contains(now, config), number
        assert now.get("description") == was.get("description") and set(now) <= {"description", "hooks"}, number
        for event, entries in was.get("hooks", {}).items():       # the person's entries: all there, first, in order
            assert now["hooks"][event][:len(entries)] == entries, (number, event)
        assert list(now["hooks"])[:len(was.get("hooks", {}))] == list(was.get("hooks", {})), number
        assert hook_install.merge(after, config) == after, number


def test_control_install_then_remove_restores_the_exact_bytes(target):
    for number, before in list(_documents())[:40]:
        target.write_bytes(before)
        assert "were written to" in offer(), number
        assert target.read_bytes() != before and installed(target), number
        assert "installed in" in offer()                              # a second install: nothing asked, nothing changed
        assert "were removed from" in offer(remove=True), number
        assert target.read_bytes() == before, number


@pytest.mark.parametrize("content", [b"", b" ", b"\xef\xbb\xbf", b"{}x", b"{} // comment", b"/* c */{}", b"{,}",
                                     b'{"hooks":{},}', b"[" * 100_000, b'{"a":' * 100_000, b"\xff\xfe{\x00}\x00",
                                     b'{"hooks":{"Stop":[]},"Stop":[]}', b'{"hooks":{"a":1,"a":2}}', b'{"hooks":[]}',
                                     b'{"x":Infinity}', b"{}\x00", b'{"hooks":{"Stop":[{"hooks":[],"hooks":[]}]}}'])
def test_control_a_file_g6_cannot_edit_is_refused_untouched_and_nothing_is_asked(target, tmp_path, content):
    target.write_bytes(content)
    said = []
    setup.codex_hooks(lambda _: pytest.fail("a refused file must not be offered a write"), said.append)
    assert target.read_bytes() == content and "G6_E_CODEX_HOOK_CONFIG" in "\n".join(said)
    assert sorted(p.name for p in target.parent.iterdir()) == ["hooks.json"] and receipts(tmp_path) == []
    # LEAD NOTE 2026-12-01 (Doctor, D-2): no receipt and no setup record, so the check is information ('ok').
    assert doctor._codex_hook().status == "ok"


def test_control_a_folder_a_hard_link_a_read_only_file_and_a_linked_home_are_refused_untouched(target, tmp_path,
                                                                                               monkeypatch):
    import _winapi
    refuse = lambda: offer(answer="yes")  # noqa: E731
    target.mkdir()
    assert "it is not a plain file" in refuse()
    target.rmdir()
    other = tmp_path / "other.json"
    other.write_bytes(b"{}")
    os.link(other, target)
    assert "hard-linked" in refuse() and other.read_bytes() == b"{}"
    target.unlink()
    target.write_bytes(b"{}")
    os.chmod(target, stat.S_IREAD)
    try:
        assert "read-only" in refuse() and target.read_bytes() == b"{}"
    finally:
        os.chmod(target, stat.S_IREAD | stat.S_IWRITE)
    link = tmp_path / "linked-codex"
    _winapi.CreateJunction(str(target.parent), str(link))
    try:
        monkeypatch.setenv("CODEX_HOME", str(link))
        assert "link or reparse point" in refuse() and target.read_bytes() == b"{}"
    finally:
        os.rmdir(link)
    assert receipts(tmp_path) == []


def test_control_a_file_changed_while_the_person_answers_is_left_as_the_other_program_wrote_it(target, tmp_path):
    target.write_bytes(FOREIGN)
    said = []

    def ask(_):
        target.write_bytes(FOREIGN + b" ")
        return "yes"

    setup.codex_hooks(ask, said.append)
    assert target.read_bytes() == FOREIGN + b" " and "changed while setup waited" in "\n".join(said)
    assert receipts(tmp_path) == []


@pytest.mark.parametrize("answer", ["", " ", "n", "no", "maybe", "yes please", "ok", "1", "true", EOFError(), OSError()])
def test_control_anything_but_a_yes_writes_nothing(target, tmp_path, answer):
    """The builder's tests answer only 'no' and 'yes': the mutant that treats every answer but n/no as a yes
    survives them (H16 in the mutation table). This holds the rule at this commit."""
    target.write_bytes(FOREIGN)
    said = []

    def ask(_):
        if isinstance(answer, Exception):
            raise answer
        return answer

    setup.codex_hooks(ask, said.append)
    assert target.read_bytes() == FOREIGN and receipts(tmp_path) == [] and "Nothing was written" in said[-1]


@pytest.mark.parametrize("answer", ["y", "Y", "yes", " YES \n"])
def test_control_a_yes_writes(target, answer):
    target.write_bytes(FOREIGN)
    assert "were written to" in offer(answer=answer) and installed(target)


def test_control_a_second_configuration_never_overwrites_the_rollback_receipt(target, tmp_path, monkeypatch):
    """After an install, another G6 (another interpreter, another timeout) offers other entries: refused, the
    receipt keeps the person's earlier bytes, and removal by the first still restores them. (Mutants H14 and H22
    each survive the builder's tests; together they would overwrite the only copy of those bytes.)"""
    target.write_bytes(FOREIGN)
    offer()
    [receipt] = receipts(tmp_path)
    kept, first = receipt.read_bytes(), target.read_bytes()
    real = codex_hooks.configuration()
    other = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "another-python -m g6 stop"}]}]}}
    monkeypatch.setattr(codex_hooks, "configuration", lambda: other)
    said = offer()
    assert "earlier installation receipt exists" in said and target.read_bytes() == first
    assert receipt.read_bytes() == kept
    monkeypatch.setattr(codex_hooks, "configuration", lambda: real)
    assert "were removed from" in offer(remove=True) and target.read_bytes() == FOREIGN


def test_control_setup_writes_only_the_hooks_file_and_g6s_own_state(target, homes, tmp_path):
    before = {p for p in tmp_path.rglob("*")}
    offer()
    new = {p for p in tmp_path.rglob("*")} - before
    assert target in new and all(p == target or (tmp_path / "g6") in p.parents or p == tmp_path / "g6" for p in new), new
    offer(remove=True)
    assert not target.exists() and receipts(tmp_path) == []


def test_control_a_large_file_is_edited_and_restored(target):
    entries = ",".join(json.dumps({"matcher": f"tool{i}", "hooks": [{"type": "command", "command": "echo " + "x" * 200}]})
                       for i in range(8000))
    before = ('{"hooks": {"PreToolUse": [' + entries + "]}}\n").encode("utf-8")
    assert len(before) > 2_000_000
    target.write_bytes(before)
    assert "were written to" in offer() and installed(target)
    assert "were removed from" in offer(remove=True) and target.read_bytes() == before


def test_control_the_hooks_file_comes_from_codex_home_or_the_home_and_nothing_else(homes, monkeypatch, tmp_path):
    assert codex_hooks.hook_path() == homes / ".codex" / "hooks.json"
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "elsewhere"))
    assert codex_hooks.hook_path() == tmp_path / "elsewhere" / "hooks.json"
    monkeypatch.delenv("CODEX_HOME")
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".codex").mkdir()
    assert codex_hooks.hook_path() == homes / ".codex" / "hooks.json"      # never the project's own .codex folder
