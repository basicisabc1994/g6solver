"""Bounded lexical grammar; the Windows oracle never opens a path.

Parents occur before the last root component. FU2-01 separately requires masking
an authored root even if a later parent escapes it (pinned in the followup lane).
The existing prose-boundary pin also masks ``project /module.py``; the grammar
uses trailing spaces on intermediate ancestors and on the final component, but
does not place a space after the last root component before a separator.
Filesystem aliases, nested percent encoding, device names other than drive/UNC,
and unbounded recursion are outside this grammar.
"""
import ctypes
from itertools import product
import os
import time
from urllib.parse import unquote
from urllib.request import url2pathname

import pytest

from g6.harness import investigator as inv


@pytest.mark.parametrize("root,text,expected", [
    ("C:/Review/Person Name/project", "file:/C:/Review/Person%20Name/project", "file:/[LOCAL PATH]"),
    ("C:/Review/Person Name/project", "file:%2fC%3a%2fReview%2fPerson%20Name%2fproject",
     "file:%2f[LOCAL PATH]"),
    ("C:/Review/Person Name/project", "file:C|/Review/Person%20Name/project", "file:[LOCAL PATH]"),
    ("C:/Review/Person Name/project", "file://host/C:/Review/Person%20Name/project", "file://host/[LOCAL PATH]"),
    ("C:/Review/Person Name/project", "file:prefixC|/Review/Person%20Name/project", "file:prefix[LOCAL PATH]"),
    ("C:/Review/Person Name/project", r"\\.\C:\Review\Person Name\project", "[LOCAL PATH]"),
    ("//server/share/project", r"\\.\UNC\server\share\project", "[LOCAL PATH]"),
    ("//server/share/project", "//server./share/project/file.py", "//server./share/project/file.py"),
    ("//server/share/project", "//server/share./project/file.py", "//server/share./project/file.py"),
    ("//server/share/project", "file://server/share%2e/project/file.py", "file://server/share%2e/project/file.py"),
    ("/app", "a%2f%2f%2fapp/views.py", "a%2f%2f%2fapp/views.py"),
    ("C:/Review", "t:probe", "t:probe"),
])
def test_fixed_anchor_examples(root, text, expected):
    assert inv._public_text(text, (root,), scrub=False) == expected


@pytest.mark.skipif(os.name != "nt", reason="Windows component rewriting")
@pytest.mark.parametrize("text,expected", [
    ("//server/share.", "[LOCAL PATH]."),
    ("//server/share ", "[LOCAL PATH] "),
    ("//server/share./", "//server/share./"),
    ("//server./share", "//server./share"),
])
def test_terminal_unc_anchor_trimming(text, expected):
    assert inv._public_text(text, ("//server/share",), scrub=False) == expected


def _encode(value, mode):
    if mode == "plain":
        return value
    selected = {"separators": "/\\", "dots": ".", "letters": "RrPpSs", "combined": "/\\.RrPpSs: "}[mode]
    return "".join(f"%{ord(char):02x}" if char in selected else char for char in value)


def spellings():
    """Cross anchors, separators, component rewrites, escapes and case; dedupe."""
    drive = "C:/Review/Person Name/project"
    unc = "//server/share/Review/Person Name/project"
    posix = "/Review/Person Name/project"
    anchors = [
        (drive, "C:/"), (drive, "//?/C:/"), (drive, "//./C:/"),
        (drive, "file:C:/"), (drive, "file:/C:/"), (drive, "file://C:/"),
        (drive, "file:///C:/"), (drive, "file:////C:/"),
        (drive, "file://localhost/C:/"), (drive, "file:/C|/"),
        (drive, "file://host/C:/"), (drive, "file:prefixC|/"),
        (drive, "file:///prefix/C|/"),
        (unc, "//server/share/"), (unc, "//?/UNC/server/share/"),
        (unc, "//./UNC/server/share/"), (unc, "file://server/share/"),
        (posix, "/"), (posix, "file://localhost/"),
    ]
    components = [
        "Review/Person Name/project", "Review/./Person Name/project",
        "Review/unused/../Person Name/project", "Review/../Review/Person Name/project",
        "Review/a/./../b/../Person Name/project", "Review/Person Name/unused/../project",
        "Review./Person Name/project", "Review /Person Name/project",
        "Review../Person Name/project", "Review. /Person Name/project",
        "Review/Person Name/project.", "Review/Person Name/project ",
        "Review/Person Name/project.. ", "Review/Person Name/project/leaf.py",
        "Review/Person Name/project./leaf.py",
        "ReviewX/Person Name/project", "Review/Person Namex/project",
        "Review/Person Name/projectile", "Review/unused/.. /Person Name/project",
    ]
    seen = set()
    for (root, anchor), sep, body, encoding, upper in product(
            anchors, ("/", "\\", "//", "\\\\", "/\\"), components,
            ("plain", "separators", "dots", "letters", "combined"), (False, True)):
        # Keep anchor separator counts: a doubled POSIX anchor is a UNC anchor.
        text = anchor.replace("/", "\\" if sep.startswith("\\") else "/") + body.replace("/", sep)
        if upper:
            text = text.upper()
        # URI syntax is not percent encoded; its path and authority are.
        prefix = text[:5] if text[:5].lower() == "file:" else ""
        text = prefix + _encode(text[len(prefix):], encoding)
        pair = (root, text)
        if pair not in seen:
            seen.add(pair)
            yield pair
    # UNC authority components need independent distinct-name controls.
    for server, share, suffix in product(("server", "server.", "server "),
                                         ("share", "share.", "share "), ("", "/leaf.py")):
        for prefix in ("", "file:", "//?/UNC/", "//./UNC/"):
            path = f"{server}/{share}/Review/Person Name/project{suffix}"
            text = prefix + ("//" if prefix in ("", "file:") else "") + path
            pair = (unc, text)
            if pair not in seen:
                seen.add(pair)
                yield pair


def _windows_full_path(value):
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetFullPathNameW(value, len(buffer), buffer, None)
    assert 0 < size < len(buffer), (value, size)
    path = buffer.value.replace("\\", "/")
    # The rulings treat DOS/device drive and UNC namespaces as lexical aliases.
    if path[:4] in ("//?/", "//./"):
        path = "//" + path[8:] if path[4:8].lower() == "unc/" else path[4:]
    return path.rstrip("/").lower()


@pytest.mark.skipif(os.name != "nt", reason="Windows lexical API")
def test_generated_spellings_agree_with_windows(record_property):
    started = time.monotonic()
    roots = {}
    failures = []
    count = 0
    for root, text in spellings():
        if root not in roots:
            roots[root] = _windows_full_path(root)
        if text[:5].lower() == "file:":
            # Decode before anchor recognition, as ruled for encoded separators.
            path = url2pathname(unquote(text[5:]).replace("\\", "/"))
        else:
            path = unquote(text)
        resolved = _windows_full_path(path)
        expected = resolved == roots[root] or resolved.startswith(roots[root] + "/")
        masked = inv._public_text(text, (root,), scrub=False)
        if ("[LOCAL PATH]" in masked) != expected:
            failures.append((root, text, resolved, masked, expected))
        count += 1
    record_property("spellings", count)
    record_property("elapsed_s", time.monotonic() - started)
    assert 10_000 <= count <= 30_000, count
    assert not failures, f"{len(failures)}/{count} mismatches; first 20: {failures[:20]!r}"
    assert time.monotonic() - started < 30


def test_parent_sibling_matching_reads_linear_components(monkeypatch):
    original = inv._path_components
    reads = [0]

    class Parts:
        def __init__(self, parts):
            self.parts = parts

        def __len__(self):
            return len(self.parts)

        def __iter__(self):
            reads[0] += len(self.parts)
            return iter(self.parts)

        def __getitem__(self, key):
            value = self.parts[key]
            reads[0] += len(value) if isinstance(key, slice) else 1
            return value

    def components(*args, **kwargs):
        for parts, start, end in original(*args, **kwargs):
            yield Parts(parts), start, end

    monkeypatch.setattr(inv, "_path_components", components)
    counts = []
    for depth in (500, 1000):
        reads[0] = 0
        root = "C:/" + "a/" * depth + "x"
        text = root + "/../x" * depth
        assert inv._public_text(text, (root,), scrub=False).startswith("[LOCAL PATH]")
        counts.append(reads[0])
    assert counts[1] <= 2.1 * counts[0], counts
