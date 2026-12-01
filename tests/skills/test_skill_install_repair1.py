# SPDX-License-Identifier: Apache-2.0
"""Repair 1: portable payloads, bounded ownership, recovery replies and repository sync."""
from __future__ import annotations

import hashlib
import importlib.util
import inspect
import json
import os
import re
import shutil
import stat
import warnings
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.cli import main, setup
from g6.core import skills
from g6.skills import install
from tests.s16r3.json_read_census import census

ROOT = Path(__file__).resolve().parents[2]


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def payload(tmp_path):
    source = tmp_path / "instructions"
    source.write_bytes(b"new instructions\n")
    return {"SKILL.md": source}, tmp_path / "skills/mine"


@pytest.fixture
def world(tmp_path, monkeypatch):
    guide = tmp_path / "guide"
    guide.mkdir()
    (guide / "SKILL.md").write_bytes(b"new guide\n")
    monkeypatch.setattr(skills, "guide_dir", lambda: guide)
    monkeypatch.setattr(skills, "components_with_skills", lambda: [])
    monkeypatch.setattr(skills, "vendor_sources", lambda: {})
    monkeypatch.setattr(setup, "STEPS", ())
    monkeypatch.setattr(setup, "codex_agents", lambda *a: None)
    monkeypatch.setattr("g6.core.outside.find_program", lambda name: "fixture-client")
    monkeypatch.setattr("subprocess.run", lambda *a, **k: SimpleNamespace(returncode=0))
    return guide


@contextmanager
def folder_link(target, link):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)
    try:
        yield link
    finally:
        os.rmdir(link) if os.name == "nt" else link.unlink()


def snapshot(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() if p.is_file() else None
            for p in folder.rglob("*")}


def digest(tree):
    # Independent statement of the digest format; works before tree_digest exists.
    return hashlib.sha256(json.dumps(tree, sort_keys=True).encode("utf-8")).hexdigest()


def test_installer_json_census():
    assert not [row for row in census(inspect.getsource(install)) if not row[3]]


def test_load_refuses_decoder_limits(tmp_path):
    path = tmp_path / "deep.json"
    path.write_bytes(b"[" * 2000 + b"0" + b"]" * 2000)
    assert install._load(path) is None


def test_relocated_home_has_one_record(payload, tmp_path):
    files, _ = payload
    real = tmp_path / "real"
    real.mkdir()
    with folder_link(real, tmp_path / "home-link") as link:
        assert install.install_files(files, link / "skills/mine") == install.INSTALLED
        assert install.install_files(files, real / "skills/mine") == install.UPDATED
    assert len(list((tmp_path / "state/skill-installs").glob("*.json"))) == 1


def test_state_below_link_is_followed(payload, tmp_path, monkeypatch):
    files, target = payload
    real = tmp_path / "real-home"
    real.mkdir()
    with folder_link(real, tmp_path / "home-link") as link:
        monkeypatch.setenv("G6_HOME", str(link / "g6"))
        assert install.install_files(files, target) == install.INSTALLED
        assert len(list((real / "g6/skill-installs").glob("*.json"))) == 1


def test_source_below_link_is_followed(tmp_path):
    real = tmp_path / "real-package"
    (real / "guide").mkdir(parents=True)
    (real / "guide/SKILL.md").write_bytes(b"guide")
    with folder_link(real, tmp_path / "package-link") as link:
        files = install.source_files(link / "guide")
        assert install.install_files(files, tmp_path / "installed") == install.INSTALLED


def test_state_folder_link_is_named_and_cli_fails(world, tmp_path, monkeypatch, capsys):
    root, real = tmp_path / "state", tmp_path / "personal"
    root.mkdir()
    real.mkdir()
    with folder_link(real, root / "skill-installs") as link:
        with pytest.raises(OSError) as caught:
            install.install_files({"SKILL.md": world / "SKILL.md"}, tmp_path / "target")
        assert str(link) in str(caught.value)
        assert main(["skills", "install"]) == 1
        output = capsys.readouterr()
        assert "installed" not in output.out + output.err
        assert install.KEPT not in output.out + output.err
        assert list(real.iterdir()) == []


def test_destination_link_stays_kept(payload, tmp_path):
    # R-F1 pin: the destination itself remains personal.
    files, _ = payload
    real = tmp_path / "personal"
    real.mkdir()
    (real / "SKILL.md").write_bytes(b"mine")
    with folder_link(real, tmp_path / "link") as link:
        assert install.install_files(files, link) == install.KEPT
        assert (real / "SKILL.md").read_bytes() == b"mine"


def test_link_inside_source_is_refused(tmp_path):
    # R-F1 pin: narrowing the anchor does not allow a linked source entry.
    source, personal = tmp_path / "source", tmp_path / "personal"
    source.mkdir()
    personal.mkdir()
    (personal / "SKILL.md").write_bytes(b"mine")
    with folder_link(personal, source / "linked"):
        with pytest.raises(OSError, match="G6_SKILL_SOURCE_INVALID: linked source item"):
            install.source_files(source)


@pytest.mark.parametrize("suffix", [".json", ".tmp", ".lock"])
def test_linked_state_files_are_named_refusals(payload, tmp_path, suffix):
    files, target = payload
    install.install_files(files, target)
    root = tmp_path / "state/skill-installs"
    if suffix == ".lock":
        path, = root.glob("*.lock")
    else:
        record, = root.glob("*.json")
        path = record.with_suffix(suffix)
    if path.exists():
        path.unlink()
    personal = tmp_path / "personal"
    personal.mkdir()
    with folder_link(personal, path):
        with pytest.raises(OSError, match="G6_SKILL_RECOVERY_REQUIRED") as caught:
            install.install_files(files, target)
        assert str(path) in str(caught.value)
        assert list(personal.iterdir()) == []


@pytest.mark.parametrize("tag,plain", [(0x9000001A, True), (0xA0000003, False)])
def test_only_symbolic_links_and_junctions_count_as_links(tag, plain, monkeypatch):
    monkeypatch.setattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003, raising=False)
    path = SimpleNamespace(lstat=lambda: SimpleNamespace(st_mode=stat.S_IFDIR,
                           st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
                           st_reparse_tag=tag), is_symlink=lambda: False)
    assert install._plain(path) is plain


@pytest.mark.parametrize("name", ["", "/absolute", "a//b", "a/./b", "a/../b", "notes.", "notes ",
                                  "a\\b", "ab:cd", "a\x01b", "a\x7fb", "NUL", "nul.txt", "CONIN$",
                                  "CONOUT$.txt", "COM0", "LPT9.txt", "COM¹.txt", "LPT²", "COM³",
                                  "CON .txt", "nested./data.txt", "a<b", "a>b", 'a"b', "a|b", "a?b", "a*b",
                                  ".g6-installed.json"])
def test_refused_payload_never_journals_and_next_install_works(payload, tmp_path, name):
    files, target = payload
    with pytest.raises(OSError, match="G6_SKILL_SOURCE_INVALID"):
        install.install_files({**files, name: files["SKILL.md"]}, target)
    assert not list((tmp_path / "state/skill-installs").glob("*.pending"))
    assert not list((tmp_path / "state/skill-installs").glob("*.json"))
    assert not list(target.parent.glob(".g6-install-*"))
    assert install.install_files(files, target) == install.INSTALLED


@pytest.mark.parametrize("names", [["A/x", "a/y"], ["one", "one"], ["a", "a/b"],
                                   ["a./x", "a/y"], ["a /x", "A/y"]])
def test_partwise_duplicates_are_both_oserror_and_valueerror(names):
    with pytest.raises(OSError) as caught:
        install.unique_destinations(names)
    assert isinstance(caught.value, ValueError)
    assert install.DUPLICATE in str(caught.value)


def test_cli_handles_partwise_collision(world, monkeypatch, capsys):
    monkeypatch.setattr("g6.skills.install.source_files", lambda path: {
        "A/x": world / "SKILL.md", "a/y": world / "SKILL.md"})
    assert main(["skills", "install"]) == 1
    assert "G6_SKILL_INSTALL_FAILED" in capsys.readouterr().err


def test_generated_marker_cannot_also_be_a_payload_folder(payload, tmp_path):
    files, target = payload
    with pytest.raises(OSError, match="G6_SKILL_DUPLICATE_DESTINATION"):
        install.install_files({**files, f"{install.MARKER}/child": files["SKILL.md"]}, target)
    assert not list((tmp_path / "state/skill-installs").glob("*.pending"))
    assert not list(target.parent.glob(".g6-install-*"))
    assert install.install_files(files, target) == install.INSTALLED


def test_cli_handles_duplicate_vendored_names(world, tmp_path, monkeypatch, capsys):
    roots = {}
    for bundle, name in (("one", "Mine"), ("two", "mine")):
        root = tmp_path / bundle
        (root / name).mkdir(parents=True)
        (root / name / "SKILL.md").write_bytes(b"guide")
        roots[bundle] = root
    monkeypatch.setattr(skills, "vendor_sources", lambda: roots)
    assert main(["skills", "install"]) == 1
    assert "duplicate vendored skill" in capsys.readouterr().err


def refused_journal(tmp_path, target):
    root = tmp_path / "state/skill-installs"
    root.mkdir(parents=True)
    destination = os.path.normcase(str(target.resolve()))
    key = hashlib.sha256(destination.encode()).hexdigest()
    staging = target.parent / ".g6-install-refused"
    (staging / "new").mkdir(parents=True)
    (staging / "new/notes").write_bytes(b"retained bytes")
    after = {"version": 1, "destination": destination, "skill_id": f"skill/{target.name}",
             "tree": {"notes.": hashlib.sha256(b"retained bytes").hexdigest()}}
    pending = root / f"{key}.pending"
    install._save(pending, {"before": None, "after": after, "staging": staging.name,
                           "phase": "rolled_back", "staged": True})
    return staging, pending


def test_refused_name_journal_is_retained_then_retired(payload, tmp_path):
    files, target = payload
    staging, pending = refused_journal(tmp_path, target)
    before = snapshot(staging)
    with pytest.raises(OSError) as caught:
        install.install_files(files, target)
    message = str(caught.value)
    # LEAD NOTE 2026-12-01: the journal keeps only the normcased destination, so the message names the folder in that
    # spelling (the same folder on Windows); compare case-folded paths.
    assert repr("notes.") in message and os.path.normcase(str(staging)) in os.path.normcase(message)
    assert "Move or remove that folder" in message
    assert snapshot(staging) == before
    shutil.rmtree(staging)
    assert install.install_files(files, target) == install.INSTALLED
    assert not pending.exists()


def hold_cleanup(files, target, monkeypatch, *, published=False, skill_id=None):
    original_remove = install._remove_tree

    def remove(path):
        if path.name == "SKILL.md":
            raise OSError("fixture file held open")
        return original_remove(path)

    monkeypatch.setattr(install, "_remove_tree", remove)
    if published:
        install.install_files(files, target, skill_id=skill_id)
        files["SKILL.md"].write_bytes(b"updated again\n")
        assert install.install_files(files, target, skill_id=skill_id).startswith(install.UPDATED)
    else:
        rename = Path.rename

        def fail_publish(path, destination):
            if path.name == "new":
                raise OSError("fixture publish failed")
            return rename(path, destination)

        with monkeypatch.context() as patch:
            patch.setattr(Path, "rename", fail_publish)
            with pytest.raises(OSError, match="fixture publish failed"):
                install.install_files(files, target, skill_id=skill_id)


@pytest.mark.parametrize("published", [False, True])
def test_pending_cleanup_is_not_an_install(payload, monkeypatch, published):
    files, target = payload
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        hold_cleanup(files, target, monkeypatch, published=published)
        before = snapshot(target)
        for _ in range(2):
            reply = install.install_files(files, target)
            assert reply.startswith("G6_SKILL_NOT_INSTALLED: G6_SKILL_CLEANUP_PENDING:"), reply
            assert snapshot(target) == before
    assert target.exists() is published


@pytest.mark.parametrize("command", ["skills", "setup"])
def test_pending_cleanup_fails_cli_and_setup(world, tmp_path, monkeypatch, capsys, command):
    target = tmp_path / ".claude/skills/using-g6"
    files = {"SKILL.md": world / "SKILL.md"}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        hold_cleanup(files, target, monkeypatch, skill_id="g6/using-g6")
        capsys.readouterr()
        args = (["skills", "install"] if command == "skills" else
                ["setup", "--client", "claude", "--refuse-unconfined"])
        assert main(args) == 1
    output = capsys.readouterr()
    assert "G6_SKILL_NOT_INSTALLED" in output.err and "installed in" not in output.out
    if command == "setup":
        assert "G6_SKILL_INSTALL_FAILED: client registered, but skill installation did not finish." in output.out


@pytest.mark.parametrize("kind", ["garbage", "bad-name", "relative"])
def test_unrelated_bad_journal_names_exact_path(payload, tmp_path, kind):
    files, target = payload
    root = tmp_path / "state/skill-installs"
    root.mkdir(parents=True)
    pending = root / (("bad" if kind == "bad-name" else "a" * 64) + ".pending")
    data = (json.dumps({"after": {"destination": "relative", "skill_id": "x"}}).encode()
            if kind == "relative" else b"not json")
    pending.write_bytes(data)
    with pytest.raises(OSError) as caught:
        install.install_files(files, target)
    assert str(pending) in str(caught.value)
    assert "No install runs while it is there. If no G6 install is running, move that file out of the folder" in str(caught.value)
    assert pending.read_bytes() == data and not target.exists()


def release_copy(tmp_path, target, monkeypatch, *, identity="g6/using-g6"):
    target.mkdir(parents=True)
    (target / "SKILL.md").write_bytes(b"earlier release\n")
    tree = {"SKILL.md": hashlib.sha256(b"earlier release\n").hexdigest()}
    monkeypatch.setattr(install, "release_trees", lambda: {identity: {digest(tree)}}, raising=False)
    return tree


@pytest.mark.parametrize("case", ["listed", "wrong-id", "changed", "edited-record"])
def test_only_exact_release_tree_and_identity_authorise_refresh(payload, tmp_path, monkeypatch, case):
    files, target = payload
    release_copy(tmp_path, target, monkeypatch, identity="other" if case == "wrong-id" else "g6/using-g6")
    if case == "changed":
        (target / "SKILL.md").write_bytes(b"earlier release!\n")
    if case == "edited-record":
        root = tmp_path / "state/skill-installs"
        root.mkdir(parents=True)
        destination = os.path.normcase(str(target.resolve()))
        identity = hashlib.sha256((destination + "\0g6/using-g6").encode()).hexdigest()
        install._save(root / f"{identity}.json", {"version": 1, "destination": destination,
                      "skill_id": "g6/using-g6", "tree": {"SKILL.md": "0" * 64}})
    before = snapshot(target)
    reply = install.install_files(files, target, skill_id="g6/using-g6")
    if case == "listed":
        assert reply == install.UPDATED
        assert sorted(snapshot(target)) == [install.MARKER, "SKILL.md"]
        assert (target / "SKILL.md").read_bytes() == b"new instructions\n"
        record, = (tmp_path / "state/skill-installs").glob("*.json")
        assert json.loads(record.read_bytes())["tree"] == install._tree(target)
    else:
        assert reply == install.KEPT and snapshot(target) == before


def test_release_refresh_publish_failure_restores_bytes_and_record(payload, tmp_path, monkeypatch):
    files, target = payload
    tree = release_copy(tmp_path, target, monkeypatch)
    rename = Path.rename

    def fail(path, destination):
        result = rename(path, destination)
        if path.name == "new" and Path(destination) == target:
            raise OSError("publish interrupted")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", fail)
        with pytest.raises(OSError, match="publish interrupted"):
            install.install_files(files, target, skill_id="g6/using-g6")
    assert snapshot(target) == {"SKILL.md": b"earlier release\n"}
    record, = (tmp_path / "state/skill-installs").glob("*.json")
    assert json.loads(record.read_bytes())["tree"] == tree
    assert install.install_files(files, target, skill_id="g6/using-g6") == install.UPDATED


@pytest.mark.parametrize("flags", [["--user"], ["--client", "codex"], ["--user", "--client", "codex"]])
def test_kept_cli_names_refresh_command(world, tmp_path, capsys, flags):
    client = "codex" if "codex" in flags else "claude"
    target = tmp_path / f".{client}/skills/using-g6"
    target.mkdir(parents=True)
    (target / "SKILL.md").write_bytes(b"mine")
    assert main(["skills", "install", *flags]) == 0
    output = capsys.readouterr().out
    assert "left as is" in output and "using-g6: not refreshed:" in output
    assert str(target) in output
    suffix = (" --user" if "--user" in flags else "") + (" --client codex" if client == "codex" else "")
    assert f"g6 skills install using-g6{suffix}" in output


def test_force_help_explains_compatibility(capsys):
    with pytest.raises(SystemExit) as caught:
        main(["skills", "install", "--help"])
    assert caught.value.code == 0
    assert "accepted for older scripts and changes nothing" in " ".join(capsys.readouterr().out.split())


def test_shipped_release_list_shape_and_tags():
    data = (ROOT / "src/g6/skills/release_trees.json").read_bytes()
    value = json.loads(data)
    assert b"\r" not in data and value["version"] == 1
    for trees in value["trees"].values():
        assert all(re.fullmatch("[0-9a-f]{64}", key) for key in trees)
    guide_sources = {source for sources in value["trees"]["g6/using-g6"].values() for source in sources}
    assert {"v0.1.0", "v0.2.0", "v0.3.0", "1744ed4004ad"} <= guide_sources


def test_shipped_release_list_matches_git(capsys):
    tool = module("release_skill_trees")
    code = tool.main(["--check"])
    if code == 2:
        pytest.skip("git or a release source cannot be read: " + capsys.readouterr().err)
    assert code == 0, capsys.readouterr()


@pytest.mark.parametrize("extra", [None, "stale.md", ".g6-installed.json"])
def test_repository_write_replaces_drift_without_state(tmp_path, extra):
    sync = module("sync_plugin_skill")
    source, shipped = tmp_path / "source", tmp_path / "plugin"
    source.mkdir()
    shipped.mkdir()
    (source / "SKILL.md").write_bytes(b"source")
    (shipped / "SKILL.md").write_bytes(b"drift")
    if extra:
        (shipped / extra).write_bytes(b"forged or stale")
    sync.write(source, shipped)
    assert snapshot(shipped) == {"SKILL.md": b"source"}
    assert not (tmp_path / "state").exists()


def test_repository_write_checks_records_before_replacement(tmp_path):
    # R-F4 pin: bundle validation still precedes replacement.
    sync = module("sync_plugin_skill")
    source, shipped = tmp_path / "source", tmp_path / "plugin"
    source.mkdir()
    shipped.mkdir()
    (source / "SKILL.md").write_bytes(b"source")
    (shipped / "SKILL.md").write_bytes(b"mine")
    with pytest.raises(OSError, match="G6_SKILL_SOURCE_RECORD_MISSING"):
        sync.write(source, shipped, whole=True)
    assert snapshot(shipped) == {"SKILL.md": b"mine"}


@pytest.mark.parametrize("kind", ["empty", "unreadable"])
def test_repository_write_reads_whole_source_before_removing_copy(tmp_path, monkeypatch, kind):
    sync = module("sync_plugin_skill")
    source, shipped = tmp_path / "source", tmp_path / "plugin"
    source.mkdir()
    shipped.mkdir()
    (shipped / "SKILL.md").write_bytes(b"mine")
    if kind == "unreadable":
        (source / "SKILL.md").write_bytes(b"source")
        read = Path.read_bytes

        def unreadable(path):
            if path == source / "SKILL.md":
                raise OSError("fixture source unreadable")
            return read(path)

        monkeypatch.setattr(Path, "read_bytes", unreadable)
    with pytest.raises(OSError, match="empty payload" if kind == "empty" else "fixture source unreadable"):
        sync.write(source, shipped)
    assert snapshot(shipped) == {"SKILL.md": b"mine"}


def test_repository_write_rechecks_remaining_differences(tmp_path, monkeypatch, capsys):
    sync = module("sync_plugin_skill")
    monkeypatch.setattr(sync, "ROOT", tmp_path)
    for constant, name in (("SOURCE", "guide"), ("SHIPPED", "plugin"),
                           ("BUNDLE_SOURCE", "bundle"), ("BUNDLE_SHIPPED", "bundle-plugin")):
        monkeypatch.setattr(sync, constant, tmp_path / name)
    source = tmp_path / "guide"
    source.mkdir()
    (source / "SKILL.md").write_bytes(b"guide")
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    for name in ("LICENSE", "VENDORED.md", "SKILL.md"):
        (bundle / name).write_bytes(b"bundle")
    monkeypatch.setattr(sync, "write", lambda *a, **k: None)
    assert sync.main(["--write"]) == 1
    assert "is missing" in capsys.readouterr().out


def test_repository_command_reports_source_read_errors(monkeypatch, capsys):
    sync = module("sync_plugin_skill")

    def unreadable(*args, **kwargs):
        raise OSError("fixture source unreadable")

    monkeypatch.setattr(sync, "write", unreadable)
    monkeypatch.setattr(sync, "problems", unreadable)
    assert sync.main(["--write"]) == 1
    assert "G6_SKILL_INSTALL_FAILED: fixture source unreadable" in capsys.readouterr().err


def test_edit_at_lock_never_enters_transaction(payload, tmp_path, monkeypatch):
    # R-D7 pin: dropping the under-lock ownership check must fail this test.
    files, target = payload
    assert install.install_files(files, target) == install.INSTALLED
    original_lock = install._lock

    @contextmanager
    def locked(path):
        with original_lock(path):
            (target / "SKILL.md").write_bytes(b"edit as lock is taken")
            yield

    monkeypatch.setattr(install, "_lock", locked)
    monkeypatch.setattr(install, "_install", lambda *a: pytest.fail("transaction started after ownership changed"))
    files["SKILL.md"].write_bytes(b"different source")
    assert install.install_files(files, target) == install.KEPT
    assert (target / "SKILL.md").read_bytes() == b"edit as lock is taken"
    assert not list((tmp_path / "state/skill-installs").glob("*.pending"))
    assert not list(target.parent.glob(".g6-install-*"))


def check_vendor_folder(folder):
    for entry in folder.iterdir():
        if entry.name == "__pycache__":
            continue
        assert entry.is_dir(), entry.name
        for name in ("LICENSE", "VENDORED.md"):
            assert (entry / name).is_file() and (entry / name).stat().st_size, entry.name


def test_vendor_roots_hold_only_recorded_bundles(tmp_path):
    # R-D7 pin: loose vendor files do not escape every bundle inventory.
    for folder in (ROOT / "src/g6/skills/vendor", ROOT / "plugins/g6/vendor"):
        check_vendor_folder(folder)
    planted = tmp_path / "vendor"
    planted.mkdir()
    (planted / "loose.py").write_bytes(b"loose")
    with pytest.raises(AssertionError, match="loose.py"):
        check_vendor_folder(planted)
