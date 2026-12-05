"""Review 1 of W1a, probe custody: what was checked on a real file system and found sound (all pass on 580695eb)."""
import hashlib
import json
import os
import threading

import pytest


def sha(body):
    return hashlib.sha256(body).hexdigest()


def manifest(**changes):
    return dict(review_sha256="a" * 64, artifact_sha256="b" * 64, **changes)


def junction(target, link):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def unlink_junction(link):
    os.rmdir(link) if os.name == "nt" else os.unlink(link)


def files(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


@pytest.mark.parametrize("part", ["probe_custody", "probe_custody/blobs", "probe_custody/manifests"])
def test_a_link_at_any_part_below_the_session_is_refused_and_nothing_goes_through_it(session, tmp_path, part):
    from g6.harness import probe_custody
    outside = tmp_path / "outside"
    outside.mkdir()
    link = session.joinpath(*part.split("/"))
    link.parent.mkdir(parents=True, exist_ok=True)
    junction(outside, link)
    try:
        saved = probe_custody.save(session, b"assert True\n", manifest())
        assert (saved.status, saved.reason) == ("error", "unsafe_path")
        assert files(outside) == []
        # LEAD NOTE 2026-11-30 (R-F5, D-7): load returns a source only when a published manifest names it, so the
        # manifests case is refused like the other two.
        with pytest.raises(ValueError, match="unsafe_path|io"):
            probe_custody.load(session, sha(b"assert True\n"))
    finally:
        unlink_junction(link)


def test_a_session_folder_that_is_a_link_is_refused_for_save_and_load(session, tmp_path):
    from g6.harness import probe_custody
    outside = tmp_path / "outside"
    outside.mkdir()
    session.parent.mkdir(parents=True)
    junction(outside, session)
    try:
        assert probe_custody.save(session, b"x", manifest()).reason == "unsafe_path"
        assert files(outside) == []
        with pytest.raises(ValueError, match="unsafe_path"):
            probe_custody.load(session, sha(b"x"))
    finally:
        unlink_junction(session)


def test_a_hard_linked_blob_is_refused_by_load_and_by_a_second_save(session, tmp_path):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"assert True\n", manifest())
    blob = session / "probe_custody" / "blobs" / (saved.check_sha256 + ".bin")
    os.link(blob, tmp_path / "second-name.bin")
    with pytest.raises(ValueError, match="unsafe_path"):
        probe_custody.load(session, saved.check_sha256)
    assert probe_custody.save(session, b"assert True\n", manifest()).reason == "unsafe_path"


@pytest.mark.parametrize("spelling", ["{home}/completion_loop/{name}/..", "{home}/completion_loop",
                                      "{home}/completion_loop/{name}/probe_custody", "{home}/other/{name}",
                                      "{home}/completion_loop/{upper}", "{home}/completion_loop/{name}.",
                                      "{home}/completion_loop/{name} ", "{home}/completion_loop/nul",
                                      "//server/share/completion_loop/{name}", "{home}/completion_loop/{name}:x"])
def test_other_folders_are_refused_as_unsafe(session, home, spelling):
    from g6.harness import probe_custody
    text = spelling.format(home=home, name=session.name, upper="E" * 32)
    saved = probe_custody.save(text, b"x", manifest())
    assert (saved.status, saved.reason) == ("error", "unsafe_path"), text
    with pytest.raises(ValueError, match="unsafe_path"):
        probe_custody.load(text, sha(b"x"))
    assert not (home / "other").exists()


@pytest.mark.skipif(os.name != "nt", reason="only Windows reads names ignoring case")
def test_a_case_variant_of_the_session_folder_shares_the_same_caps(session, home):
    from g6.harness import probe_custody
    for number in range(20):
        assert probe_custody.save(session, b"%d" % number, manifest()).status == "saved"
    variant = str(home).upper() + "\\COMPLETION_LOOP\\" + session.name
    assert probe_custody.save(variant, b"twenty-first", manifest()).status == "error"


@pytest.mark.parametrize("name", ["../x", "a/../b", "/x", "C:/x", "C:x", "a\\b", "a:b", "", ".", "a//b", "a/", "a\nb",
                                  "\\\\server\\share\\x", 5, None, b"x"])
def test_bindings_and_labels_that_are_not_relative_names_are_refused(session, name):
    from g6.harness import probe_custody
    for field in ("sources", "outputs"):
        saved = probe_custody.save(session, b"x", manifest(**{field: {name: b"y"}}))
        assert (saved.status, saved.reason) == ("error", "unsafe_path"), (field, name)
    assert not (session / "probe_custody").exists()


def test_no_binding_or_label_is_ever_a_file_name(session):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"x", manifest(sources={"CON": b"1", "a .": b"2", "A.py": b"3", "a.py": b"4"},
                                                       outputs={"base/stderr": b"5", "nul.txt": b"6"}))
    assert saved.status == "saved" and saved.artifacts == 5 + 2 + 1
    names = {p.name for p in (session / "probe_custody").rglob("*") if p.is_file()}
    assert all(n.split(".")[0] in {"a" * 64, *map(sha, (b"x", b"1", b"2", b"3", b"4", b"5", b"6")),
                                   saved.manifest_sha256} for n in names), names


def test_two_threads_cannot_pass_the_source_cap_or_the_output_cap(session):
    from g6.harness import probe_custody
    results = []

    def many(prefix):
        for number in range(15):
            results.append(probe_custody.save(session, b"%s-%d" % (prefix, number),
                                              manifest(outputs={"out": b"o" * (512 * 1024)})))
    threads = [threading.Thread(target=many, args=(p,)) for p in (b"left", b"right")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    saved = [r for r in results if r.status == "saved"]
    assert len(results) == 30 and len(saved) <= probe_custody.MAX_SOURCES
    assert sum(r.output_bytes for r in saved) <= probe_custody.MAX_OUTPUT_BYTES
    index = json.loads((session / "probe_custody" / ("a" * 64 + ".json")).read_bytes())
    assert len(index["sources"]) <= probe_custody.MAX_SOURCES
    assert index["output_bytes"] <= probe_custody.MAX_OUTPUT_BYTES
    assert all(r.reason == "io" for r in results if r.status == "error")


def test_an_interrupted_save_keeps_its_output_reservation(session, monkeypatch):
    from g6.harness import probe_custody
    real = probe_custody._publish

    def no_outputs(root, path, body):
        if path.parent.name == "outputs":
            raise OSError("interrupted")
        return real(root, path, body)
    with monkeypatch.context() as patch:
        patch.setattr(probe_custody, "_publish", no_outputs)
        failed = probe_custody.save(session, b"1", manifest(outputs={"out": b"o" * probe_custody.MAX_OUTPUT_BYTES}))
    assert (failed.status, failed.reason, failed.output_bytes) == ("error", "io", 0)
    after = probe_custody.save(session, b"2", manifest(outputs={"out": b"more"}))
    assert after.status == "saved" and after.incomplete and after.output_bytes == 0
    kept = json.loads((session / "probe_custody" / "manifests" / (after.manifest_sha256 + ".json")).read_bytes())
    assert kept["outputs"]["out"] == dict(sha256=sha(b"more"), bytes=4, retained_sha256=sha(b""), retained_bytes=0,
                                          incomplete=True)


def test_output_cut_inside_one_save_is_flagged_per_label_with_both_digests(session):
    from g6.harness import probe_custody
    cap = probe_custody.MAX_OUTPUT_BYTES
    first, second = b"a" * (cap - 10), b"b" * 100
    saved = probe_custody.save(session, b"x", manifest(outputs={"base/stdout": first, "base/stderr": second}))
    assert saved.status == "saved" and saved.incomplete and saved.output_bytes == cap
    kept = json.loads((session / "probe_custody" / "manifests" / (saved.manifest_sha256 + ".json")).read_bytes())
    assert kept["outputs"]["base/stdout"]["incomplete"] is False
    assert kept["outputs"]["base/stderr"] == dict(sha256=sha(second), bytes=100, retained_sha256=sha(second[:10]),
                                                  retained_bytes=10, incomplete=True)
    stored = (session / "probe_custody" / "outputs" / (sha(second[:10]) + ".bin")).read_bytes()
    assert stored == second[:10]
    assert sha((session / "probe_custody" / "manifests" / (saved.manifest_sha256 + ".json")).read_bytes()) \
        == saved.manifest_sha256


def test_load_returns_only_bytes_that_hash_to_the_name_asked_for(session):
    from g6.harness import probe_custody
    one = probe_custody.save(session, b"one", manifest())
    two = probe_custody.save(session, b"two", manifest())
    blobs = session / "probe_custody" / "blobs"
    (blobs / (one.check_sha256 + ".bin")).write_bytes(b"two")          # valid custody bytes under the wrong name
    with pytest.raises(ValueError, match="digest_mismatch"):
        probe_custody.load(session, one.check_sha256)
    assert probe_custody.load(session, two.check_sha256) == b"two"
    for spelling in (one.check_sha256.upper(), one.check_sha256[:-1], one.check_sha256 + "0", "../" + "a" * 61,
                     one.check_sha256 + "\n", None, 5, b"a" * 64):
        with pytest.raises(ValueError, match="unsafe_path"):
            probe_custody.load(session, spelling)


def test_load_refuses_a_matching_file_over_the_cap(session):
    from g6.harness import probe_custody
    probe_custody.save(session, b"x", manifest())
    big = b"x" * (probe_custody.MAX_SOURCE_BYTES + 1)
    (session / "probe_custody" / "blobs" / (sha(big) + ".bin")).write_bytes(big)
    with pytest.raises(ValueError, match="io"):
        probe_custody.load(session, sha(big))


@pytest.mark.parametrize("changes", [dict(review_sha256="A" * 64), dict(review_sha256="a" * 63), dict(artifact_sha256=""),
                                     dict(artifact_sha256=None), dict(extra=1), dict(sources=[("a", b"b")]),
                                     dict(outputs="x"), dict(sources={"a": "text"}), dict(outputs={"a": bytearray(b"x")}),
                                     dict(metadata={"x": float("nan")}), dict(metadata={"x": b"bytes"}),
                                     dict(sources={str(i): b"%d" % i for i in range(20)}),
                                     dict(outputs={str(i): b"" for i in range(51)}),
                                     dict(sources={"a": b"x" * (64 * 1024 + 1)})])
def test_inputs_outside_the_closed_manifest_are_closed_errors_that_write_nothing(session, changes):
    from g6.harness import probe_custody
    saved = probe_custody.save(session, b"x", {**manifest(), **changes})
    assert (saved.status, saved.reason, saved.manifest_sha256) == ("error", "io", sha(b""))
    assert not (session / "probe_custody").exists()


def test_off_writes_nothing_and_a_new_review_identity_starts_its_own_index(session, monkeypatch):
    from g6.harness import probe_custody
    with monkeypatch.context() as patch:
        patch.setenv("G6_PROBE_CUSTODY", "OFF")
        assert probe_custody.save(session, b"x", manifest()).reason == "io"
    assert not session.exists()
    assert probe_custody.save(session, b"x", manifest()).status == "saved"
    assert probe_custody.save(session, b"x", {**manifest(), "review_sha256": "c" * 64}).status == "saved"
    assert {p.name for p in (session / "probe_custody").glob("*.json")} == {"a" * 64 + ".json", "c" * 64 + ".json"}


def test_a_tampered_or_foreign_index_is_never_reused(session):
    from g6.harness import probe_custody
    assert probe_custody.save(session, b"x", manifest()).status == "saved"
    index = session / "probe_custody" / ("a" * 64 + ".json")
    index.write_bytes(index.read_bytes().replace(b'"output_bytes":0', b'"output_bytes":1'))
    assert probe_custody.save(session, b"y", manifest()).reason == "digest_mismatch"
    body = json.dumps(dict(version=1, review_sha256="c" * 64, sources=[], output_bytes=0)).encode()
    index.write_bytes(body)
    index.with_suffix(".sha256").write_bytes(sha(body).encode())
    assert probe_custody.save(session, b"y", manifest()).reason == "io"
