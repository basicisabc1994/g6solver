"""Review wlearn-fu 2, question (d): the Windows alias rule (lead ruling F3) compared with what this machine's NTFS
does. Each test checks the rule's claim on the path it serves: a granted tree that materializes as a different tree (an
alias merged), and a valid repository refused (an alias that NTFS does not have)."""
import os

import pytest

import fu2_helpers as h
from g6.workforce import api, bench, coding, coding_learning as cl

PROBE = {"module": "policymodule.py", "function": "accepts", "input": 3, "expected": True}


@pytest.mark.parametrize("grant", ["recorded", "door"])
def test_short_name_alias_is_refused_before_any_materialization(tmp_path, monkeypatch, grant):
    """F2/F3: a replay runs only when the tree it actually runs is the granted one, and an alias is refused with a
    stable code, nothing merged or written. ``policy~1.py`` is NTFS's 8.3 alias of ``policymodule.py`` (generated on
    the system volume by default): written after it (str order puts 'm' before '~'), it overwrites the module."""
    if not h.short_names_here():
        pytest.skip("TEMP's volume generates no 8.3 short names (stopped: environment)")
    wf = h.bind(tmp_path, monkeypatch)
    mid, standard, _ = h.frozen_world(wf, {"policymodule.py": h.BASE}, permitted=["policymodule.py", "policy~1.py"])
    files = {"policy~1.py": h.PATCH.decode()}
    granted = {"policymodule.py": h.BASE, "policy~1.py": h.PATCH}
    if grant == "door":
        if not h.door_takes_a_patch():
            pytest.skip("this revision's door takes no patch grant")
        try:
            got = api.allow_execution(wf, "project", lambda lines: "Ada", mission_id=mid, files=files)
        except ValueError as exc:
            assert str(exc).startswith(h.CHANGED)
            return  # refused before consent: the alias never reaches a grant
        assert got["digest"] == h.tree_digest(granted)
    else:
        # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 2): this digest-only grant for the alias tree is now
        # refused with its stable code and records nothing; the replay then runs nothing (no grant exists).
        with pytest.raises(ValueError, match="^" + h.CHANGED):
            h.permit(wf, standard, h.tree_digest(granted))
        assert list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)) == []
        seen = h.executing(monkeypatch)
        result = cl._replay(wf, standard, PROBE, files)
        assert result["executed"] is False and seen == [] and result["reason"].startswith("G6_E_")
        return
    seen = h.executing(monkeypatch)
    result = cl._replay(wf, standard, PROBE, files)
    if result["executed"]:
        assert seen == [granted], "the tree that ran is not the granted tree: an alias was merged on disk"
    else:
        assert result["reason"].startswith(h.CHANGED)
        assert seen == []


def _distinct_here(tmp_path, a, b):
    folder = tmp_path / ("d" + os.urandom(3).hex())
    folder.mkdir()
    (folder / a).write_bytes(b"1")
    (folder / b).write_bytes(b"2")
    return sorted(os.listdir(folder)) == sorted([a, b])


@pytest.mark.parametrize("a,b", [("strasse.py", "straße.py"), ("kelvin.py", "Kelvin.py")],
                         ids=["sharp_s", "kelvin_sign"])
def test_names_ntfs_keeps_apart_do_not_block_a_clean_repository(tmp_path, monkeypatch, a, b):
    """str.casefold equates names NTFS's upcase table keeps apart (on this machine both files exist side by side, and
    git commits both). The person's grant through the product door (execution_terms -> content_digest) and every
    coding mission's snapshot digest (bench._digest: start, _prepare, advance) must still work on such a repository."""
    if not _distinct_here(tmp_path, a, b):
        pytest.skip("this file system merges the two names")
    wf = h.bind(tmp_path, monkeypatch)
    files = {"policy.py": h.BASE, a: b"A = 1\n", b: b"B = 2\n"}
    source = api.repository_dir(wf) / "project"
    source.mkdir(parents=True)
    h.write_tree(source, files)
    h.git(source, "init", "-q")
    h.git(source, "add", "-A")
    h.git(source, "commit", "-q", "-m", "base")
    assert len(h.git(source, "ls-files").splitlines()) == 3  # git tracks the two names as two files
    allowed = api.allow_execution(wf, "project", lambda lines: "Ada", reason="review")
    assert allowed["digest"] == h.tree_digest(files)
    assert bench._digest(source) == h.tree_digest(files)


@pytest.mark.parametrize("name", ["aux.py", "pkg/con.py", "nul.txt"])
def test_a_device_stem_file_does_not_block_every_coding_mission(tmp_path, name):
    """The alias rule now runs inside bench._tree_digest, so every clean repository digest refuses a device stem with
    the learned-probe code. On POSIX (and on this Windows 11, where Python creates ``aux.py`` as an ordinary file) a
    repository holding ``aux.py`` is valid: content_digest (the person's grant, coding.start) and bench._digest (the
    snapshot's baseline_digest) must give its digest rather than G6_E_WORKFORCE_PROBE_CONTENT_CHANGED."""
    folder = tmp_path / "repo"
    files = {"policy.py": h.BASE, name: b"X = 1\n"}
    try:
        h.write_tree(folder, files)
    except OSError:
        pytest.skip("this system treats the name as a device (stopped: environment)")
    if sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()) != sorted(files):
        pytest.skip("this system does not keep the name as an ordinary file")
    assert coding.content_digest(folder) == h.tree_digest(files)
    assert bench._digest(folder) == h.tree_digest(files)


@pytest.mark.parametrize("name", ["COM¹.py", "lpt².txt", "COM³", "com0.py", "LPT0"])
def test_grant_refuses_every_reserved_device_name(tmp_path, monkeypatch, name):
    """F3 refuses reserved device names; this is the lane's own test_grant_refuses_device_and_stream_paths with the
    names it leaves out. Microsoft's naming rules list COM0-COM9, COM¹-COM³, LPT0-LPT9 and LPT¹-LPT³
    (each also followed by an extension); bench._windows_key's pattern is com[1-9]|lpt[1-9] only."""
    if not h.door_takes_a_patch():
        pytest.skip("this revision's door takes no patch grant")
    wf = h.bind(tmp_path, monkeypatch)
    mid, standard, _ = h.frozen_world(wf, {"policy.py": h.BASE}, permitted=[name])
    before = list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED))
    # LEAD NOTE 2026-12-09 (wlearn-fu repair 3 step 3, rule 3): refused BEFORE the person is asked (the consent double
    # fails if called), no grant recorded, no EXECUTION_ALLOWED. Same outcome and code as before step 3.
    with pytest.raises(ValueError, match="G6_E_WORKFORCE_PROBE_CONTENT_CHANGED"):
        api.allow_execution(wf, "project", lambda lines: pytest.fail("a device name reached the person"),
                            mission_id=mid, files={name: "text"})
    assert list(wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)) == before
