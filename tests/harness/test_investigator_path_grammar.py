"""Bounded lexical grammar; the Windows oracle never opens a path.

Parents occur before the last root component. FU2-01 separately requires masking
an authored root even if a later parent escapes it (pinned in the followup lane).
The existing prose-boundary pin also masks ``project /module.py``; the grammar
uses trailing spaces on intermediate ancestors and on the final component, but
does not place a space after the last root component before a separator.
Filesystem aliases, nested percent encoding, device names other than drive/UNC,
and unbounded recursion are outside this grammar.
Namespace separator runs, raw/encoded URL CR/LF prefixes, workspace-drive
rooted paths, and distinct three-or-more-separator anchors are productions.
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
    ("C:/Review/Person Name/project", "C\uff1a/Review/Person Name/project",
     "C\uff1a/Review/Person Name/project"),
    ("C:/Review/Person Name/project", "//?///C:/Review/Person Name/project/leaf%20name.py",
     "[LOCAL PATH]/leaf%20name.py"),
    ("//server/share/project", "//.//UNC///server/share/project/leaf%20name.py",
     "[LOCAL PATH]/leaf%20name.py"),
    ("C:/Review/Person Name/project", "file:prefix\nfooC|/Review/Person Name/project",
     "file:prefix\nfoo[LOCAL PATH]"),
    ("C:/Review/Person Name/project", "file:prefix%0dfooC%7c/Review/Person Name/project",
     "file:prefix%0dfoo[LOCAL PATH]"),
    ("//server/share/project", "///server/share/project/leaf.py", "///server/share/project/leaf.py"),
    ("//server/share/project", "file://////server/share/project/leaf.py",
     "file://////server/share/project/leaf.py"),
    ("///server/share/project", "////server/share/project/leaf.py", "[LOCAL PATH]/leaf.py"),
    ("///server/share/project", "file://////server/share/project/leaf.py", "file:///[LOCAL PATH]/leaf.py"),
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


@pytest.mark.skipif(os.name != "nt", reason="Windows workspace drive binding")
@pytest.mark.parametrize("drive", ["C:", "D:"])
@pytest.mark.parametrize("text", ["/Review/Person Name/project/leaf%20name.py",
                                  r"\Review\Person Name\project/leaf%20name.py"])
def test_rooted_path_binds_only_to_workspace_drive(drive, text):
    workspace = drive + "/scratch"
    root = drive + "/Review/Person Name/project"
    other = ("D:" if drive == "C:" else "C:") + "/Review/Person Name/project"
    assert inv._public_text(text, (workspace, root, other), scrub=False) == "[LOCAL PATH]/leaf%20name.py"
    assert inv._public_text(text, (workspace, other), scrub=False) == text
    relative = "name" + text
    assert inv._public_text(relative, (workspace, root), scrub=False) == relative


def _encode(value, mode):
    if mode == "plain":
        return value
    selected = {"separators": "/\\", "dots": ".", "letters": "RrPpSs", "combined": "/\\.RrPpSs: \r\n|"}[mode]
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
    # B1R-1: independent runs after the namespace marker and UNC marker.
    for marker, run in product(("?", "."), ("//", "///")):
        for prefix in ("", "file:"):
            anchors.extend([(drive, prefix + "//" + marker + run + "C:/"),
                            (unc, prefix + "//" + marker + run + "UNC/server/share/")])
            anchors.append((unc, prefix + "//" + marker + "/UNC" + run + "server/share/"))
    # B1R-2: url2pathname discards CR/LF before a colon or pipe drive. The
    # combined encoding also produces %0d/%0a and %7c, before recognition.
    for newline, drive_mark in product(("\r", "\n", "\r\n"), (":", "|")):
        anchors.append((drive, "file:prefix" + newline + "fooC" + drive_mark + "/"))
    # B1R-3: the synthetic workspace's drive supplies the rooted path's drive.
    anchors.extend([(drive, "/"), ("D:/Review/Person Name/project", "/")])
    # B1R-4: Windows keeps an empty UNC server in runs of 3+ separators.
    # URL conversion changes the run first, including its 4/5/6-slash edges.
    anchors.extend((unc, "/" * count + "server/share/") for count in (3, 4, 6))
    anchors.extend((unc, "file:" + "/" * count + "server/share/") for count in (3, 4, 5, 6, 8))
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
        # Bind a driveless rooted spelling to this workspace's drive, rather
        # than the process's ambient drive, then let Windows resolve it.
        path = path.replace("\\", "/")
        if root[1:3] == ":/" and path.startswith("/") and not path.startswith("//"):
            path = root[:2] + path
        resolved = _windows_full_path(path)
        expected = resolved == roots[root] or resolved.startswith(roots[root] + "/")
        masked = inv._public_text(text, (root,), scrub=False)
        if ("[LOCAL PATH]" in masked) != expected:
            failures.append((root, text, resolved, masked, expected))
        count += 1
    record_property("spellings", count)
    record_property("elapsed_s", time.monotonic() - started)
    assert 30_000 <= count <= 60_000, count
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
