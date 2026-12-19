# SPDX-License-Identifier: Apache-2.0
"""Preserve simple slash labels while retaining the research privacy boundary."""
from __future__ import annotations

import errno
from pathlib import Path
from urllib.parse import quote

import pytest

from g6.research import component


@pytest.mark.parametrize("label", ["pass/fail", "input/output", "sensitivity/specificity", "a/b"])
@pytest.mark.parametrize("encoded", [False, True])
def test_absent_slash_label_keeps_original_evidence(tmp_path, monkeypatch, label, encoded):
    monkeypatch.chdir(tmp_path)
    text = quote(label, safe="") if encoded else label
    answer = component._outbound({text: [text]})
    assert answer == {text: [text]}


def test_different_path_keys_keep_both_entries():
    detail = {"/private/first": "first", "/private/second": "second"}
    expected = {"[withheld: possible private path]#0": "first", "[withheld: possible private path]#1": "second"}
    assert component._outbound(detail) == expected
    assert component._outbound(detail) == expected


@pytest.mark.parametrize("literal_first", [False, True])
def test_literal_withheld_key_beside_path_keeps_both_entries(literal_first):
    entries = [("/private/first", "path"), ("[withheld: possible private path]", "literal")]
    if literal_first:
        entries.reverse()
    answer = component._outbound(dict(entries))
    assert answer == {f"[withheld: possible private path]#{index}": value for index, (_, value) in enumerate(entries)}


@pytest.mark.parametrize("literal_first", [False, True])
def test_masked_key_suffix_avoids_literal_suffix_keys(literal_first):
    entries = [("/private/first", "path"), ("[withheld: possible private path]", "literal"),
               ("[withheld: possible private path]#0", "suffix-zero"), ("[withheld: possible private path]#1", "suffix-one"),
               ("[withheld: possible private path]#0:1", "suffix-colon")]
    if literal_first:
        entries.reverse()
    answer = component._outbound(dict(entries))
    assert len(answer) == len(entries)
    assert set(answer.values()) == {value for _, value in entries}
    for key, value in entries:
        if key.startswith("[withheld: possible private path]#"):
            assert answer[key] == value
    assert "/private/first" not in answer


@pytest.mark.parametrize("kind", ["file", "directory"])
def test_existing_slash_label_is_private(tmp_path, monkeypatch, kind):
    monkeypatch.chdir(tmp_path)
    path = Path("pass/fail")
    path.parent.mkdir()
    if kind == "file":
        path.write_text("synthetic evidence", encoding="utf-8")
    else:
        path.mkdir()
    assert component._outbound_text("pass/fail") == component._WITHHELD
    assert component._outbound_text("pass%2Ffail") == component._WITHHELD


def test_absent_child_under_plain_directory_is_a_label(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("pass").mkdir()
    assert component._outbound_text("pass/fail") == "pass/fail"


@pytest.mark.parametrize("text", [
    "C:/secret", "C:secret", "/secret", "../secret", "./secret", "~/secret", "~person/secret",
    "home/secret", "HOME/secret", "users/secret", "user/secret", "root/secret",
    "a/b/c", r"a\b", r"\\server\share", r"\\.\pipe\secret", r"\\?\C:\secret",
    "a/b.txt", "prefix pass/fail", "pass/fail suffix", "con/secret", "a/nul",
])
def test_path_forms_stay_private(tmp_path, monkeypatch, text):
    monkeypatch.chdir(tmp_path)
    assert component._outbound_text(text) == component._WITHHELD
    assert component._outbound_text(quote(text, safe="")) == component._WITHHELD


@pytest.mark.parametrize("error", [PermissionError(errno.EACCES, "synthetic denial"),
                                   OSError(errno.EIO, "synthetic metadata failure")])
def test_label_metadata_failure_stays_private(monkeypatch, error):
    def unavailable(path, *args, **kwargs):
        raise error

    monkeypatch.setattr(component.os, "lstat", unavailable)
    assert component._outbound_text("pass/fail") == component._WITHHELD
