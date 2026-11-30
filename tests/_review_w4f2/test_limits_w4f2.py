# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review w4f2: each sentence of the contract that begins 'Limit:', checked as worded, no wider and no narrower."""
import hashlib
import os
import shutil
from pathlib import Path

import pytest

from tests.harness.w4_kit import Clock, boundary, installation, skip_limited, typed_events  # noqa: F401


def _compose(root, **kwargs):
    from g6.harness.protected_inventory import compose_protected_set
    return compose_protected_set(root, attachments=("runtime/bounds.json",), **kwargs)


# -- L1: 'a protected file with more than one name is refused' -------------------------------------------------------------

def test_control_a_protected_file_with_a_second_name_is_refused_as_the_limit_says(installation):
    try:
        os.link(installation / "g6/pinned.py", installation.parent / "store_copy_of_pinned.py")
    except OSError as error:
        skip_limited(error)
    got = _compose(installation)
    assert got.status == "unsafe" and got.unsafe


def test_a_second_name_for_a_file_that_is_not_protected_leaves_the_inventory_complete(installation):
    """The limit names 'a protected file'. The walk refuses every regular file under the root that has a second
    name, protected or not: here ``task.py``, which the classifier allows a write to."""
    from g6.harness.protected_inventory import resolve_destination
    from g6.harness.protected_observation import classify_tool
    plain = _compose(installation)
    assert plain.status == "complete" and not plain.protects("task.py") and "task.py" not in plain.paths
    assert classify_tool(plain, "write", (resolve_destination(installation, "task.py"),),
                         tool_event_id="a" * 64).decision == "allow"                    # control: not protected
    try:
        os.link(installation / "task.py", installation.parent / "second_name_for_task.py")
    except OSError as error:
        skip_limited(error)
    got = _compose(installation)
    assert got.status == "complete", (got.status, len(got.unsafe))


# -- L2: 'Generated __pycache__ entries are excluded' / 'bytecode planted beside a protected source' ----------------------

def test_control_generated_bytecode_is_left_out_and_the_same_name_outside_the_cache_is_hashed(installation):
    from g6.harness.protected_inventory import scan_manifest
    cache = installation / "g6" / "sample" / "__pycache__"
    cache.mkdir()
    (cache / "rule_gate.cpython-312.pyc").write_bytes(b"generated")
    (installation / "g6" / "sample" / "notes_gate.txt").write_bytes(b"not generated\n")
    inv = _compose(installation)
    paths = {e.path for e in scan_manifest(inv).entries}
    assert "g6/sample/notes_gate.txt" in paths and not any("__pycache__" in p for p in paths)


@pytest.mark.parametrize("relative", ["g6/sample/__pycache__/notes_gate.txt", "g6/sample/__pycache__/extra_gate.py",
                                      "g6/sample/__pycache__/deeper/extra_gate.py"])
def test_a_file_that_is_not_generated_bytecode_is_not_left_out_because_of_its_folders_name(installation, relative):
    """The exclusion is by folder name alone, at any depth: a text file or a source file in a folder called
    ``__pycache__`` is in no manifest either, though its name is one the union protects and it is no bytecode."""
    from g6.harness.protected_inventory import scan_manifest
    target = installation / relative
    target.parent.mkdir(parents=True)
    target.write_bytes(b"x = 1\n")
    inv = _compose(installation)
    assert inv.status == "complete"
    got = scan_manifest(inv)
    assert got.status == "complete"
    assert relative in {e.path for e in got.entries}, sorted(e.path for e in got.entries)


# -- L3: 'a same-inode rewrite before the first handle observation can escape if size and mtime are restored' ----------------

def test_limit_confirmed_a_same_size_rewrite_before_the_open_is_not_refused_and_its_bytes_are_what_is_hashed(
        installation, monkeypatch):
    """Passing on Windows: the limit is true as worded, and what 'escapes' is the refusal, not the bytes. The
    manifest holds the rewritten bytes, so a comparison with an earlier manifest still shows them."""
    from g6.harness.protected_inventory import compare_manifests, scan_manifest
    if os.name != "nt":
        pytest.skip("on POSIX a write changes the path's ctime, which the path comparison includes (inference)")
    inv = _compose(installation)
    before = scan_manifest(inv)
    target = installation / "g6" / "pinned.py"
    assert target.read_bytes() == b"x = 1\n"
    real_open, done = os.open, []

    def rewriting(path, flags, *args, **kwargs):
        if Path(path) == target and not done:
            found = os.stat(target)
            with open(target, "r+b") as stream:              # the same file, rewritten in place
                stream.write(b"x = 2\n")
            os.utime(target, ns=(found.st_atime_ns, found.st_mtime_ns))
            done.append(True)
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", rewriting)
    after = scan_manifest(inv)
    assert done and after.status == "complete"                           # not refused: the stated limit
    entry = next(e for e in after.entries if e.path == "g6/pinned.py")
    assert entry.sha256 == hashlib.sha256(b"x = 2\n").hexdigest()
    assert compare_manifests(before, after).kinds == ("bytes",)


# -- L4: 'a backend whose last_usage is a new mapping on every read can have an earlier receipt counted' ---------------------

def test_limit_confirmed_a_fresh_mapping_on_every_read_counts_an_earlier_receipt_for_a_failed_send(boundary):
    from g6.core.model_calls import note_model_call
    from g6.harness.shared_budget import FAST_REVIEW, SharedBudget

    class Copying:
        @property
        def last_usage(self):
            return {"input_tokens": 7, "output_tokens": 5}       # the receipt of an earlier call, copied per read

        def complete(self, system, user, *, max_tokens):
            note_model_call()
            raise RuntimeError("the provider did not answer")

    shared = SharedBudget(FAST_REVIEW, boundary, clock=Clock())
    with pytest.raises(RuntimeError):
        with shared.backend_request(Copying(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    settled = [e.data for e in typed_events(boundary) if e.kind == "request_observed" and e.data["stage"] == "settled"]
    assert len(settled) == 1 and settled[0]["accounting"] == "provider" and settled[0]["input_tokens"] == 7


# -- L5: 'never has a complete inventory, under either spelling of the root' (the W4F-12 lead note) --------------------------

def test_note_the_link_free_spelling_is_incomplete_for_a_reason_that_needs_no_link(installation, monkeypatch, tmp_path):
    """Passing. In the earlier review's test the second half of the changed assertion (resolved.status ==
    'incomplete') holds because g6.__file__ was pointed at the other spelling, so the package is not under the
    root as spelled. The same answer comes with no link anywhere: any root that does not contain g6.__file__'s
    spelling is incomplete. That half therefore checks the root rule, not the link rule."""
    import g6
    elsewhere = tmp_path / "another_copy"
    shutil.copytree(installation, elsewhere)
    assert _compose(installation).status == "complete"
    monkeypatch.setattr(g6, "__file__", str(elsewhere / "g6" / "__init__.py"))
    assert _compose(installation).status == "incomplete"


# -- the closed name policy: the contract's list and the code's are the same list -----------------------------------------

def test_control_the_contracts_refused_names_and_the_codes_are_the_same_closed_list():
    """Passing. Ruling W4F-5: 'a closed list stated word for word in the contract'."""
    import inspect
    import re
    from g6.harness import protected_inventory as module
    document = Path(__file__).resolve().parents[2] / "docs/product_global_specs/w4_foundation_contract.md"
    text = " ".join(document.read_text(encoding="utf-8").split())
    stated = text[text.index("The closed policy"):text.index("There is no `id_` prefix rule")]
    exact, rest = stated.split("components starting with")
    names = set(re.findall(r"`([^`]+)`", exact))
    prefixes_and_suffixes = set(re.findall(r"`([^`]+)`", rest))
    source = inspect.getsource(module._secret)
    coded = set(re.findall(r'"([^"]+)"', source)) - {"\\\\", "/"}
    assert prefixes_and_suffixes == {".env", ".pem", ".key", ".p12", ".pfx"}
    assert names | prefixes_and_suffixes == coded, (names | prefixes_and_suffixes) ^ coded
    assert len(names) == 29 and all(module._secret("folder/" + name.upper()) for name in names)
    assert not module._secret("folder/id_parser.py") and not module._secret("folder/environment.py")
