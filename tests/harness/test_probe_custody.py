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
    def read(path, expected=None):
        from g6.core.cloud_consent import sha256
        if path not in files:
            raise FileNotFoundError
        body = files[path]
        if expected is not None and sha256(body) != expected:
            raise ValueError("digest_mismatch")
        return body
    monkeypatch.setattr(module, "_read_bytes", read)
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
