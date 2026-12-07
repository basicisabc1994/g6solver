# SPDX-License-Identifier: Apache-2.0
import json
import shutil
from contextlib import nullcontext
from pathlib import Path

import pytest


def session(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    from g6.harness.completion_hook import folder
    return folder("test-session")


def manifest(**changes):
    return dict(review_sha256="a"*64, artifact_sha256="b"*64, **changes)


def test_custody_survives_scratch_and_detects_changed_byte(tmp_path, monkeypatch):
    from g6.harness.probe_custody import save, load
    root = session(tmp_path, monkeypatch)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    path = scratch / "test_probe.py"
    path.write_bytes(b"assert True\n")
    saved = save(root, path.read_bytes(), manifest())
    assert saved.status == "saved"
    shutil.rmtree(scratch)
    assert load(root, saved.check_sha256) == b"assert True\n"
    blob = root / "probe_custody" / "blobs" / (saved.check_sha256 + ".bin")
    blob.write_bytes(b"assert False\n")
    with pytest.raises(ValueError, match="digest_mismatch"):
        load(root, saved.check_sha256)


def test_outside_session_path_is_refused_without_writing(tmp_path, monkeypatch):
    from g6.harness.probe_custody import save
    session(tmp_path, monkeypatch)
    outside = tmp_path / "repository"
    assert save(outside, b"x", manifest()).reason == "unsafe_path"
    assert not outside.exists()


def test_link_refused_without_making_a_link(monkeypatch):
    """Pure safety fault injection; real links are tested separately on supported hosts."""
    from g6.core.storage import PathRefused
    from g6.harness import probe_custody
    root = Path("unused")
    def refused(*a, **kw):
        raise PathRefused("a link")
    monkeypatch.setattr(probe_custody, "contained", refused)
    result = probe_custody.save(root, b"x", manifest())
    assert (result.status, result.reason) == ("error", "unsafe_path")


def test_oversize_source_is_closed_error_without_files():
    from g6.harness.probe_custody import save
    result = save("unused", b"x" * (64*1024+1), manifest())
    assert (result.status, result.reason) == ("error", "io")


def test_review_source_cap_is_aggregate(tmp_path, monkeypatch):
    from g6.harness.probe_custody import save
    root = session(tmp_path, monkeypatch)
    for i in range(20):
        assert save(root, str(i).encode(), manifest()).status == "saved"
    result = save(root, b"twenty first", manifest())
    assert (result.status, result.reason) == ("error", "io")


def test_output_truncation_is_aggregate_and_retains_full_digest(tmp_path, monkeypatch):
    from g6.core.cloud_consent import sha256
    from g6.harness.probe_custody import save
    root = session(tmp_path, monkeypatch)
    output = b"z" * (8*1024*1024+1)
    first = save(root, b"first", manifest(outputs={"stderr": output}))
    assert first.status == "saved" and first.incomplete
    raw = json.loads((root / "probe_custody" / "manifests" / (first.manifest_sha256+".json")).read_bytes())
    retained = raw["outputs"]["stderr"]
    assert retained["sha256"] == sha256(output) and retained["incomplete"]
    assert retained["retained_bytes"] == 8*1024*1024
    second = save(root, b"second", manifest(outputs={"stdout": b"more"}))
    assert second.incomplete and second.output_bytes == 0


def test_manifest_source_paths_cannot_escape(tmp_path, monkeypatch):
    from g6.harness.probe_custody import save
    root = session(tmp_path, monkeypatch)
    result = save(root, b"x", manifest(sources={"../escape.py": b"y"}))
    assert (result.status, result.reason) == ("error", "unsafe_path")


def test_custody_off_does_not_write(monkeypatch):
    from g6.harness.probe_custody import save
    monkeypatch.setenv("G6_PROBE_CUSTODY", "off")
    result = save("unused", b"x", manifest())
    assert (result.status, result.reason) == ("error", "io")


def test_record_off_does_not_discard_result(monkeypatch):
    from g6.harness.probe_custody import Saved, record
    from g6.harness.workflow_boundary import EventBoundary
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    saved = Saved("a"*64, "b"*64, 1, 1, "saved", "none", artifact_sha256="d"*64)
    assert record(EventBoundary(None, "a"*64, "b"*32, "c"*64, "unknown"), saved).status == "off"


@pytest.fixture
def memory_store(monkeypatch):
    """Exercise save/load arithmetic with storage only replaced; not filesystem evidence."""
    from g6.harness import probe_custody as module
    files = {}
    monkeypatch.setattr(module, "_session_folder", lambda p: Path("memory"))
    monkeypatch.setattr(module, "_checked", lambda root, path: path)
    monkeypatch.setattr(Path, "mkdir", lambda *a, **kw: None)
    monkeypatch.setattr(module, "_locked", lambda p: nullcontext())
    def read(path, expected=None, cap=None):   # R-F4: the one reader takes a cap
        from g6.core.cloud_consent import sha256
        if path not in files:
            raise FileNotFoundError
        body = files[path]
        if expected is not None and sha256(body) != expected:
            raise ValueError("digest_mismatch")
        return body
    monkeypatch.setattr(module, "_read_bytes", read)
    # R-F5 (D-7): load looks for a published manifest; here the folder listing is the fixture's own store.
    monkeypatch.setattr(module, "_manifests", lambda root: sorted(
        p for p in files if p.parent.name == "manifests" and p.suffix == ".json"))
    monkeypatch.setattr(module, "_publish", lambda root, path, body: files.__setitem__(path, body))
    return module, files


def test_memory_roundtrip_and_corrupt_digest(memory_store):
    module, files = memory_store
    saved = module.save("memory", b"assert True", manifest())
    assert saved.status == "saved"
    assert module.load("memory", saved.check_sha256) == b"assert True"
    key = Path("memory/probe_custody/blobs") / (saved.check_sha256 + ".bin")
    files[key] = b"assert False"
    with pytest.raises(ValueError, match="digest_mismatch"):
        module.load("memory", saved.check_sha256)


def test_memory_review_caps_and_output_digests(memory_store):
    from g6.core.cloud_consent import sha256
    module, files = memory_store
    output = b"z" * (8*1024*1024+1)
    first = module.save("memory", b"0", manifest(outputs={"stderr": output}))
    assert first.status == "saved" and first.incomplete and first.output_bytes == 8*1024*1024
    retained = json.loads(files[Path("memory/probe_custody/manifests") / (first.manifest_sha256+".json")])
    assert retained["outputs"]["stderr"]["sha256"] == sha256(output)
    assert retained["outputs"]["stderr"]["incomplete"]
    for i in range(1, 20):
        result = module.save("memory", str(i).encode(), manifest(outputs={"stdout": b"more"}))
        assert result.status == "saved" and result.incomplete and result.output_bytes == 0
    assert module.save("memory", b"21", manifest()).reason == "io"
    assert module.save("memory", b"21", dict(review_sha256="e"*64, artifact_sha256="b"*64)).status == "saved"


@pytest.mark.parametrize("binding", ["../escape.py", "/absolute.py", "C:\\absolute.py", "a/../b.py"])
def test_memory_source_binding_refuses_paths(memory_store, binding):
    module, _ = memory_store
    result = module.save("memory", b"x", manifest(sources={binding: b"y"}))
    assert (result.status, result.reason) == ("error", "unsafe_path")


def test_memory_workflow_off_still_saves_and_loads(memory_store, monkeypatch):
    module, _ = memory_store
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    saved = module.save("memory", b"kept", manifest())
    assert saved.status == "saved" and module.load("memory", saved.check_sha256) == b"kept"


def test_missing_index_bytes_are_distinct_from_unsafe_path(monkeypatch):
    from g6.core.storage import PathRefused
    from g6.harness import probe_custody as module
    def absent(*a, **kw):
        raise FileNotFoundError
    def not_plain(*a, **kw):
        raise PathRefused("not a file there")
    monkeypatch.setattr(Path, "stat", absent)
    monkeypatch.setattr(module, "plain_file", not_plain)
    with pytest.raises(FileNotFoundError):
        module._read_bytes(Path("missing.json"))


def test_unsafe_publication_parent_refused_before_mkdir(monkeypatch):
    from g6.core.storage import PathRefused
    from g6.harness import probe_custody as module
    made = []
    monkeypatch.setattr(Path, "mkdir", lambda *a, **kw: made.append(a))
    def refuse(*a, **kw):
        raise PathRefused("linked parent")
    monkeypatch.setattr(module, "contained", refuse)
    with pytest.raises(PathRefused):
        module._publish(Path("session"), Path("session/linked/blobs/digest.bin"), b"x")
    assert not made


def test_failed_index_publication_never_publishes_probe(memory_store, monkeypatch):
    module, files = memory_store
    def interrupted(*a, **kw):
        raise OSError("interrupted reservation")
    monkeypatch.setattr(module, "_publish", interrupted)
    result = module.save("memory", b"x", manifest())
    assert result.status == "error" and not files


def test_custody_record_contains_no_raw_data(monkeypatch):
    from g6.harness.probe_custody import Saved, record
    from g6.harness.workflow import typed_schema, typed_writer
    from g6.harness.workflow_boundary import EventBoundary
    calls = []
    monkeypatch.setattr(typed_writer, "append_typed", lambda *a, **kw: calls.append((a, kw)))
    saved = Saved("a"*64, "b"*64, 42, 3, "saved", "none", artifact_sha256="d"*64)
    record(EventBoundary(None, "a"*64, "b"*32, "c"*64, "repair"), saved)
    args, kw = calls[0]
    assert args[-1] == "custody_saved" and kw["artifact_sha256"] == "d"*64
    assert not typed_schema.validate("custody_saved", dict(kw["data"], w_version=1, session_id="c"*64,
                                                          seq=0, phase="repair"))


def test_real_link_is_refused(tmp_path, monkeypatch):
    """A folder link named like a session is refused: a junction on Windows, which any account may make, else a
    symbolic link."""
    import os
    from g6.harness.probe_custody import save
    root = session(tmp_path, monkeypatch)
    root.mkdir(parents=True)
    link = root.with_name("e"*32)
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(root), str(link))
    else:
        link.symlink_to(root, target_is_directory=True)
    try:
        result = save(link, b"x", manifest())
        assert (result.status, result.reason) == ("error", "unsafe_path")
    finally:
        os.rmdir(link) if os.name == "nt" else link.unlink()


# Repair 1 (review 1 of 580695eb)
def _repair_paths(root):
    custody = root / "probe_custody"
    return custody, custody / ("a" * 64 + ".json")


def _repair_manifest(root, saved):
    return root / "probe_custody" / "manifests" / (saved.manifest_sha256 + ".json")


def _repair_memory(request, monkeypatch):
    from g6.harness import probe_custody as pc
    # Supply the listing seam before B1's fixture also on the original code, so cap/reuse assertions run there.
    monkeypatch.setattr(pc, "_manifests", lambda root: [], raising=False)
    return request.getfixturevalue("memory_store")


def test_t1_home_with_parent_components(tmp_path, monkeypatch):
    from g6.harness import completion_hook, probe_custody as pc
    (tmp_path / "other").mkdir()
    monkeypatch.setenv("G6_HOME", str(tmp_path / "other" / ".." / "home"))
    with pytest.raises(ValueError, match="^io$"):
        pc.load(completion_hook.folder("parent-home"), "a" * 64)


def test_t2_home_link_and_session_spelling(tmp_path, monkeypatch):
    import os
    from g6.harness import completion_hook, probe_custody as pc
    home, link = tmp_path / "real", tmp_path / "link"
    home.mkdir()
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(home), str(link))
    else:
        link.symlink_to(home, target_is_directory=True)
    try:
        monkeypatch.setenv("G6_HOME", str(link))
        root = completion_hook.folder("linked-home")
        assert pc.save(root, b"kept", manifest()).status == "saved"
        before = sorted(p.relative_to(home) for p in home.rglob("*"))
        alias = link / "completion_loop" / root.name
        assert pc.save(alias, b"refused", manifest()).reason == "unsafe_path"
        with pytest.raises(ValueError, match="^unsafe_path$"):
            pc.load(alias, "a" * 64)
        assert sorted(p.relative_to(home) for p in home.rglob("*")) == before
    finally:
        os.rmdir(link) if os.name == "nt" else link.unlink()


@pytest.mark.parametrize("fault,reason", [
    (ValueError("planted/private/path"), "io"), (OSError("planted/private/path"), "io"),
    (MemoryError(), "io"), (RecursionError(), "io"), (TimeoutError(), "io"), (TypeError(), "io"),
    (ValueError("digest_mismatch"), "digest_mismatch"),
])
def test_t3_closed_reasons(monkeypatch, fault, reason):
    from g6.harness import probe_custody as pc
    def fail(folder):
        raise fault
    monkeypatch.setattr(pc, "_session_folder", fail)
    with pytest.raises(ValueError, match="^" + reason + "$"):
        pc.load("unused", "a" * 64)
    assert pc.save("unused", b"x", manifest()).reason == reason


def test_t3_path_refusal(monkeypatch):
    from g6.core.storage import PathRefused
    from g6.harness import probe_custody as pc
    def fail(folder):
        raise PathRefused("private/path")
    monkeypatch.setattr(pc, "_session_folder", fail)
    assert pc.save("unused", b"x", manifest()).reason == "unsafe_path"
    with pytest.raises(ValueError, match="^unsafe_path$"):
        pc.load("unused", "a" * 64)


def test_t4_p05_load_cap_before_read(tmp_path, monkeypatch):
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    saved = pc.save(root, b"x", manifest())
    blob = root / "probe_custody" / "blobs" / (saved.check_sha256 + ".bin")
    blob.write_bytes(b"x" * (1024 * 1024))
    original = Path.open
    reads = []
    class Spy:
        def __init__(self, stream):
            self.stream = stream
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.stream.close()
        def read(self, size=-1):
            if size < 0 or size > pc.MAX_SOURCE_BYTES + 1:
                pytest.fail("source reader exceeded cap plus one")
            reads.append(size)
            return self.stream.read(size)
    def opened(path, *args, **kwargs):
        stream = original(path, *args, **kwargs)
        return Spy(stream) if path == blob else stream
    monkeypatch.setattr(Path, "open", opened)
    with pytest.raises(ValueError, match="^io$"):
        pc.load(root, saved.check_sha256)
    assert not reads


def test_t5_index_without_receipt_stays_closed(tmp_path, monkeypatch):
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    assert pc.save(root, b"x", manifest()).status == "saved"
    _, index = _repair_paths(root)
    index.with_suffix(".sha256").unlink()
    for _ in range(2):
        result = pc.save(root, b"y", manifest())
        assert (result.status, result.reason) == ("error", "io")


def test_t6_reader_detects_growth(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from g6.harness import probe_custody as pc
    path = tmp_path / "grown"
    path.write_bytes(b"12345")
    monkeypatch.setattr(pc, "plain_file", lambda path: SimpleNamespace(st_size=4))
    with pytest.raises(ValueError, match="^io$"):
        pc._read_capped(path, 4)


def test_t7_interruption_limit_is_stated():
    from g6.harness import probe_custody as pc
    # LEAD NOTE 2026-12-01 (ruling R4-6 of the W1a follow-up): review 4 showed a later reservation interrupted
    # the same way also ends custody, with `digest_mismatch`; the Limit was widened to say so.
    sentence = ("Limit: a review whose reservation was interrupted between the index's two writes keeps no further "
                "custody; its later saves answer `io` (first reservation) or `digest_mismatch` (a later one).")
    assert sentence in pc.__doc__
    contract = Path(__file__).resolve().parents[2] / "docs/product_global_specs/w1_custody_contract.md"
    assert sentence in contract.read_text(encoding="utf-8")


@pytest.mark.parametrize("folder", [None, 5])
def test_t8_nonpaths_and_single_reader(folder):
    from g6.harness import probe_custody as pc
    with pytest.raises(ValueError, match="^io$"):
        pc.load(folder, "a" * 64)
    assert not hasattr(pc, "read_retained")


def _repair_spend_manifests(pc, root):
    _, index = _repair_paths(root)
    for number in range(33):
        before = index.read_bytes() if index.exists() else None
        files = sorted(root.rglob("*")) if root.exists() else []
        saved = pc.save(root, b"same", manifest(metadata={"n": number, "text": "x" * 65000}))
        if number < 32:
            assert saved.status == "saved"
        else:
            assert (saved.status, saved.reason) == ("error", "io")
            assert index.read_bytes() == before
            assert sorted(root.rglob("*")) == files
    return index


def test_t9_manifest_reservation_is_aggregate(tmp_path, monkeypatch):
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    index = _repair_spend_manifests(pc, root)
    state = json.loads(index.read_bytes())
    total = sum(p.stat().st_size for p in (root / "probe_custody/manifests").glob("*.json"))
    assert state["manifest_bytes"] == total <= pc.MAX_MANIFEST_TOTAL_BYTES
    assert state["output_bytes"] == 0
    other = dict(review_sha256="c" * 64, artifact_sha256="b" * 64)
    assert pc.save(root, b"new review", other).status == "saved"


@pytest.mark.parametrize("field", ["sources", "outputs"])
def test_t10_name_limit(tmp_path, monkeypatch, field):
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    assert pc.save(root, b"x", manifest(**{field: {"n" * 256: b"y"}})).status == "saved"
    before = sorted(root.rglob("*"))
    result = pc.save(root, b"x", manifest(**{field: {"n" * 257: b"y"}}))
    assert (result.status, result.reason) == ("error", "io")
    assert sorted(root.rglob("*")) == before


def test_t11_budgets_are_independent(tmp_path, monkeypatch):
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    index = _repair_spend_manifests(pc, root)
    before = index.read_bytes()
    assert pc.save(root, b"x", manifest(outputs={"out": b"unreserved"},
                    metadata={"text": "x" * 65000})).reason == "io"
    assert index.read_bytes() == before
    saved = pc.save(root, b"x", dict(review_sha256="c" * 64, artifact_sha256="b" * 64,
                                    outputs={"out": b"z" * (8 * 1024 * 1024 + 1)}))
    state = json.loads(index.with_name("c" * 64 + ".json").read_bytes())
    assert saved.output_bytes == state["output_bytes"] == pc.MAX_OUTPUT_BYTES
    assert state["manifest_bytes"] == _repair_manifest(root, saved).stat().st_size


def test_t12_largest_manifest_stays_loadable(tmp_path, monkeypatch):
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    names = [chr(0x10000 + i) * 256 for i in range(69)]
    saved = pc.save(root, b"check", manifest(sources={n: b"extra" for n in names[:19]},
                    outputs={n: b"output" for n in names[19:]}, metadata="x" * 65534))
    assert saved.status == "saved"
    assert _repair_manifest(root, saved).stat().st_size <= pc.MAX_MANIFEST_BYTES
    assert pc.load(root, saved.check_sha256) == b"check"


@pytest.mark.parametrize("budget", [None, -1, True, 2 * 1024 * 1024 + 1])
def test_t13_invalid_manifest_budget(tmp_path, monkeypatch, budget):
    from g6.core.cloud_consent import write_retained
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    custody, index = _repair_paths(root)
    custody.mkdir(parents=True)
    state = dict(version=1, review_sha256="a" * 64, sources=[], output_bytes=0)
    if budget is not None:
        state["manifest_bytes"] = budget
    write_retained(index, json.dumps(state).encode())
    assert pc.save(root, b"x", manifest()).reason == "io"


def test_t14_manifest_publication_controls_reuse(tmp_path, monkeypatch):
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    original = pc._publish
    def interrupted(root, path, body):
        if path.parent.name == "manifests":
            raise OSError("interrupted")
        original(root, path, body)
    with monkeypatch.context() as patch:
        patch.setattr(pc, "_publish", interrupted)
        saved = pc.save(root, b"orphan", manifest())
    assert saved.status == "error"
    with pytest.raises(ValueError, match="^io$"):
        pc.load(root, saved.check_sha256)
    assert pc.save(root, b"orphan", manifest()).status == "saved"
    assert pc.load(root, saved.check_sha256) == b"orphan"


def test_t15_manifest_receipt_controls_reuse(tmp_path, monkeypatch):
    import os
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    original = os.replace
    def interrupted(source, target):
        if Path(target).parent.name == "manifests" and Path(target).suffix == ".sha256":
            raise OSError("interrupted receipt")
        original(source, target)
    monkeypatch.setattr(os, "replace", interrupted)
    saved = pc.save(root, b"orphan", manifest())
    assert saved.status == "error"
    with pytest.raises(ValueError, match="^io$"):
        pc.load(root, saved.check_sha256)


def test_t16_extra_source_loads(tmp_path, monkeypatch):
    from g6.core.cloud_consent import sha256
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    assert pc.save(root, b"check", manifest(sources={"extra": b"extra"})).status == "saved"
    assert pc.load(root, sha256(b"extra")) == b"extra"


def test_t17_damaged_and_unpublished_manifests_do_not_admit(tmp_path, monkeypatch):
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    saved = pc.save(root, b"check", manifest())
    path = _repair_manifest(root, saved)
    body = path.read_bytes()
    path.write_bytes(body + b" ")
    (path.parent / "other.json").write_bytes(body)
    with pytest.raises(ValueError, match="^io$"):
        pc.load(root, saved.check_sha256)


def test_t18_hard_linked_manifest_is_unsafe(tmp_path, monkeypatch):
    import os
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    saved = pc.save(root, b"check", manifest())
    alias = tmp_path / "alias"
    os.link(_repair_manifest(root, saved), alias)
    try:
        with pytest.raises(ValueError, match="^unsafe_path$"):
            pc.load(root, saved.check_sha256)
    finally:
        alias.unlink()


def test_t19_manifest_search_stops_on_first_match(tmp_path, monkeypatch):
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    for number in range(2):
        assert pc.save(root, b"check", manifest(metadata=number)).status == "saved"
    original = pc._read_bytes
    reads = []
    def read(path, expected=None, cap=None):
        if path.parent.name == "manifests":
            reads.append(path)
        return original(path, expected, **({"cap": cap} if cap is not None else {}))
    monkeypatch.setattr(pc, "_read_bytes", read)
    assert pc.load(root, pc.sha256(b"check")) == b"check"
    assert len(reads) == 1


@pytest.mark.skipif(__import__("os").name == "nt", reason="Windows folders carry no POSIX mode bits")
def test_t24_session_mode(tmp_path, monkeypatch):
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    assert pc.save(root, b"check", manifest()).status == "saved"
    assert root.stat().st_mode & 0o077 == 0


def test_t27_full_output_keeps_later_source(tmp_path, monkeypatch):
    from g6.harness import probe_custody as pc
    root = session(tmp_path, monkeypatch)
    first = pc.save(root, b"first", manifest(outputs={"out": b"z" * (8 * 1024 * 1024)}))
    assert first.output_bytes == pc.MAX_OUTPUT_BYTES
    later = pc.save(root, b"later", manifest(outputs={"out": b"more"}))
    assert (later.status, later.output_bytes, later.incomplete) == ("saved", 0, True)
    descriptor = json.loads(_repair_manifest(root, later).read_bytes())["outputs"]["out"]
    assert descriptor == dict(sha256=pc.sha256(b"more"), bytes=4, retained_sha256=pc.sha256(b""),
                              retained_bytes=0, incomplete=True)
    assert pc.load(root, later.check_sha256) == b"later"


@pytest.mark.parametrize("digest", ["", "../escape", "A" * 64, "a" * 63, None, 5])
def test_p06_digest_spelling_precedes_path_checks(monkeypatch, digest):
    from g6.harness import probe_custody as pc
    monkeypatch.setattr(pc, "_session_folder", lambda folder: pytest.fail("bad digest reached folder"))
    with pytest.raises(ValueError, match="^unsafe_path$"):
        pc.load("unused", digest)


@pytest.mark.parametrize("part", ["elsewhere/" + "a" * 32, "completion_loop/not-a-session"], ids=["P08", "P26"])
def test_p08_p26_session_namespace(monkeypatch, part):
    from g6.harness import probe_custody as pc
    from g6.core.storage import PathRefused
    home = Path(".build/memory-home").absolute()
    monkeypatch.setattr(pc, "state_path", lambda: home, raising=False)
    monkeypatch.setattr(pc, "g6_home", lambda: home, raising=False)
    monkeypatch.setattr(pc, "contained", lambda root, path, **kw: path)
    with pytest.raises(PathRefused):
        pc._session_folder(home / part)


def test_p10_checked_refuses_link_traversal(monkeypatch):
    from g6.core.storage import PathRefused
    from g6.harness import probe_custody as pc
    def guard(root, path, *, refuse_links=False):
        if refuse_links:
            raise PathRefused("linked fixture")
        return path
    monkeypatch.setattr(pc, "contained", guard)
    with pytest.raises(PathRefused):
        pc._checked(Path("memory"), Path("memory/linked"))


@pytest.mark.parametrize("field,body", [
    ("sources", {"extra": b"z" * 65537}),
    ("outputs", {str(i): b"" for i in range(51)}),
    ("metadata", "z" * 65535),
], ids=["P12", "P13", "P14"])
def test_p12_p13_p14_per_save_caps(monkeypatch, field, body):
    from g6.harness import probe_custody as pc
    monkeypatch.setattr(pc, "_session_folder", lambda folder: pytest.fail("limit reached filesystem"))
    result = pc.save("unused", b"x", manifest(**{field: body}))
    assert (result.status, result.reason) == ("error", "io")


def test_p15_receipt_without_index_does_not_refill(monkeypatch):
    from g6.harness import probe_custody as pc
    def absent(*args, **kwargs):
        raise FileNotFoundError
    monkeypatch.setattr(pc, "_read_bytes", absent)
    monkeypatch.setattr(Path, "exists", lambda path: True)
    with pytest.raises(ValueError):
        pc._index(Path(".build/absent-index.json"), "a" * 64)


def test_p18_tampered_index_is_digest_mismatch(request, monkeypatch):
    pc, _ = _repair_memory(request, monkeypatch)
    def tampered(*args):
        raise ValueError("digest_mismatch")
    monkeypatch.setattr(pc, "_index", tampered)
    assert pc.save("memory", b"y", manifest()).reason == "digest_mismatch"


def test_p20_checked_refuses_existing_nonplain_file(monkeypatch):
    from g6.core.storage import PathRefused
    from g6.harness import probe_custody as pc
    monkeypatch.setattr(pc, "contained", lambda root, path, **kw: path)
    monkeypatch.setattr(Path, "exists", lambda path: True)
    def refuse(path):
        raise PathRefused("hard linked target")
    monkeypatch.setattr(pc, "plain_file", refuse)
    with pytest.raises(PathRefused):
        pc._checked(Path("memory"), Path("memory/file"))


def test_p24_artifacts_include_manifest(request, monkeypatch):
    pc, _ = _repair_memory(request, monkeypatch)
    saved = pc.save("memory", b"check", manifest(sources={"extra": b"extra"}, outputs={"out": b"out"}))
    assert saved.status == "saved" and saved.artifacts == 4


def test_p25_load_keeps_path_refusal_reason(monkeypatch):
    from g6.core.storage import PathRefused
    from g6.harness import probe_custody as pc
    def refuse(folder):
        raise PathRefused("private/path")
    monkeypatch.setattr(pc, "_session_folder", refuse)
    with pytest.raises(ValueError, match="^unsafe_path$"):
        pc.load("unused", "a" * 64)


@pytest.mark.parametrize("reported", [4, 5])
def test_capped_reader_refuses_overflow_without_oversize_requests(monkeypatch, reported):
    import io
    from types import SimpleNamespace
    from g6.harness import probe_custody as pc
    class Reader(io.BytesIO):
        def read(self, size=-1):
            assert 0 <= size <= 5
            return super().read(size)
    def opened(*args, **kwargs):
        assert reported <= 4, "oversize file was opened"
        return Reader(b"12345")
    with monkeypatch.context() as patch:
        patch.setattr(Path, "stat", lambda path: SimpleNamespace(st_size=reported))
        patch.setattr(pc, "plain_file", lambda path: SimpleNamespace(st_size=reported))
        patch.setattr(Path, "open", opened)
        with pytest.raises(ValueError, match="^io$"):
            pc._read_capped(Path("fixture"), 4)


def test_unpublished_memory_source_cannot_load(request, monkeypatch):
    pc, files = _repair_memory(request, monkeypatch)
    publish = pc._publish
    def interrupted(root, path, body):
        if path.parent.name == "manifests":
            raise OSError("manifest not published")
        publish(root, path, body)
    monkeypatch.setattr(pc, "_publish", interrupted)
    saved = pc.save("memory", b"orphan", manifest())
    assert saved.status == "error" and files
    with pytest.raises(ValueError, match="^io$"):
        pc.load("memory", saved.check_sha256)


def test_memory_manifest_budget_is_reserved_before_publication(request, monkeypatch):
    pc, files = _repair_memory(request, monkeypatch)
    index = Path("memory/probe_custody") / ("a" * 64 + ".json")
    for number in range(32):
        assert pc.save("memory", b"same", manifest(metadata={"n": number, "text": "x" * 65000})).status == "saved"
    before = dict(files)
    refused = pc.save("memory", b"new", manifest(metadata={"n": 32, "text": "x" * 65000}, outputs={"out": b"more"}))
    assert (refused.status, refused.reason) == ("error", "io")
    assert files == before
    state = json.loads(files[index])
    total = sum(len(body) for path, body in files.items() if path.parent.name == "manifests")
    assert state["manifest_bytes"] == total <= pc.MAX_MANIFEST_TOTAL_BYTES
    assert state["output_bytes"] == 0


def test_contract_event_cut_limit():
    contract = Path(__file__).resolve().parents[2] / "docs/product_global_specs/w1_custody_contract.md"
    assert ("Limit: an event alone does not show that retained output was cut; the manifest does."
            in contract.read_text(encoding="utf-8"))


def test_session_uses_shared_home(monkeypatch):
    from g6.harness import probe_custody as pc
    home = Path(".build/shared-home").absolute()
    root = home / "completion_loop" / ("a" * 32)
    monkeypatch.setattr(pc, "state_path", lambda: home, raising=False)
    monkeypatch.setattr(pc, "contained", lambda home, path, **kw: path)
    assert pc._session_folder(root) == root


@pytest.mark.parametrize("field", ["sources", "outputs"])
def test_long_names_refused_before_filesystem(monkeypatch, field):
    from g6.harness import probe_custody as pc
    monkeypatch.setattr(pc, "_session_folder", lambda folder: pytest.fail("long name reached filesystem"))
    result = pc.save("unused", b"x", manifest(**{field: {"n" * 257: b"y"}}))
    assert (result.status, result.reason) == ("error", "io")


def test_missing_receipt_is_incomplete_not_path_refusal(monkeypatch):
    from types import SimpleNamespace
    from g6.core.storage import PathRefused
    from g6.harness import probe_custody as pc
    class Body:
        def stat(self):
            return SimpleNamespace(st_size=1)
        def with_suffix(self, suffix):
            return Path("fixture" + suffix)
    body = Body()
    def plain(path):
        if path is body:
            return SimpleNamespace(st_size=1)
        raise PathRefused("missing receipt")
    def absent(path):
        raise FileNotFoundError
    with monkeypatch.context() as patch:
        patch.setattr(pc, "plain_file", plain)
        patch.setattr(Path, "stat", absent)
        with pytest.raises(ValueError, match="^incomplete$") as failure:
            pc._read_bytes(body)
        assert type(failure.value) is ValueError
