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
Known-root forms and both root orders are generated; exact masked spans and
authored suffixes are compared, independently of production parser helpers.
Prose and line-break boundaries after URLs/namespaces, later independent roots,
and known roots with trailing-space ancestors/server/share are productions.
"""
import ctypes
from functools import lru_cache
from itertools import chain, product
import os
from pathlib import Path, PureWindowsPath
import re
import time
from urllib.parse import quote, unquote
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
    # B4R-D3: exact masking first, then the boundary/prefix residual policy.
    assert inv._public_text(text, (root,), scrub=False) == policy_expected(expected, (root,))


@pytest.mark.skipif(os.name != "nt", reason="Windows component rewriting")
@pytest.mark.parametrize("text,expected", [
    ("//server/share.", "[LOCAL PATH]."),
    ("//server/share ", "[LOCAL PATH] "),
    ("//server/share./", "//server/share./"),
    ("//server./share", "//server./share"),
])
def test_terminal_unc_anchor_trimming(text, expected):
    # B4R-D clause (b): distinct UNC anchors are still rooted.
    assert inv._public_text(text, ("//server/share",), scrub=False) == policy_expected(expected)


@pytest.mark.skipif(os.name != "nt", reason="Windows workspace drive binding")
@pytest.mark.parametrize("drive", ["C:", "D:"])
@pytest.mark.parametrize("text", ["/Review/Person Name/project/leaf%20name.py",
                                  r"\Review\Person Name\project/leaf%20name.py"])
def test_rooted_path_binds_only_to_workspace_drive(drive, text):
    workspace = drive + "/scratch"
    root = drive + "/Review/Person Name/project"
    other = ("D:" if drive == "C:" else "C:") + "/Review/Person Name/project"
    assert inv._public_text(text, (workspace, root, other), scrub=False, workspace_drive=drive) == "[LOCAL PATH]/leaf%20name.py"
    # B4R-D3 clause (d): an unbound spelling still shares the protected prefix.
    assert inv._public_text(text, (workspace, other), scrub=False, workspace_drive=drive) == policy_expected(text, (workspace, other))
    relative = "name" + text
    assert inv._public_text(relative, (workspace, root), scrub=False, workspace_drive=drive) == relative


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


def anchor_spellings():
    """Rewrite every server/share/body position, including empty anchor slots."""
    roots = ("//server/share/project", "//server/share./project",
             "///server/share/project", "///server./share/project")
    for server, share, body, lead in product(
            ("server", "", ".", "..", "server.", "server "),
            ("share", "", ".", "..", "share.", "share "),
            ("share/project", "share./project", "../share/project", "project"),
            ("//", "///", "////")):
        path = lead + server + "/" + share + "/" + body
        for prefix, sep, encoding, suffix in product(
                ("", "file:"), ("/", "\\", "/\\"), ("plain", "combined"), ("", "/leaf%20name.py")):
            text = prefix + _encode(path.replace("/", sep), encoding) + suffix
            for root in roots:
                yield root, text
    # Here every namespace-body position is ordinary, including the marker
    # itself: a parent can remove UNC (or C:) before alias projection.
    for marker, run, token, position, component, insert in product(
            ("?", "."), ("/", "//", "///"), ("UNC", "C:"), range(4),
            ("", ".", "..", "discard/..", "name.", "name "), (False, True)):
        body = [token, "server", "share", "project"]
        component = component.replace("name", body[position])
        if insert:
            body.insert(position, component)
        else:
            body[position] = component
        if "project " in body[:-1]:
            continue  # Standing project-space/separator privacy pin.
        path = "//" + marker + run + run.join(body)
        for prefix, encoding, suffix in product(("", "file:"), ("plain", "combined"),
                                                ("", "/leaf%20name.py")):
            # The standing prose-space pin is checked separately; it is not
            # an oracle-equivalence case when that space follows the root.
            if body[-1].endswith(" ") and suffix:
                continue
            for root in (*roots, "C:/server/share/project", "/server/share/project"):
                yield root, prefix + _encode(path, encoding) + suffix


def grammar_cases():
    """(Known-root list, explicit workspace drive, authored candidate)."""
    seen = set()
    for root, text in chain(spellings(), anchor_spellings()):
        if text[:5].lower() == "file:":
            try:
                url2pathname(unquote(text[5:]).replace("\\", "/"))
            except OSError:
                # Multiple colon/pipe tokens are outside accepted file URLs.
                continue
        drive = root[:2] if root[1:3] == ":/" else None
        case = ((root,), drive, text)
        if case not in seen:
            seen.add(case)
            yield case
    # Known roots are productions too, rather than a fixed canonical operand.
    root_forms = ("C:/Review/Person Name/project", "/Review/Person Name/project",
                  "//?/C:/Review/Person Name/project", "file:///C:/Review/Person%20Name/project",
                  "//server/share/project", "//server//share./project",
                  "///server/share/project", "////server./share/project",
                  "//?/UNC/server/./share/project", "//.//UNC///server/share/project",
                  "//?/C:./server/share/project", "file://?/C:./server/share/project")
    texts = ("C:/Review/Person Name/project", "/Review/Person Name/project",
             "/../Review/Person Name/project", "D:/Review/Person Name/project",
             "//server/share/project", "//server//share./project",
             "///server/share/project", "////server./share/project",
             "//?/UNC/server/./share/project", "//?/UNC/discard/../server/share/project",
             "//?/UNC/../server/share/project", "C:/server/share/project")
    for root, text, drive, reverse, suffix, url in product(
            root_forms, texts, (None, "C:", "D:"), (False, True),
            ("", "/leaf%20name.py", "\\leaf.py"), (False, True)):
        roots = ((drive or "") + "/scratch", root, "D:/repository")
        if reverse:
            roots = roots[::-1]
        yield roots, drive, ("file:" if url else "") + text + suffix
    # A namespace must never gain the separate unbound POSIX alternate (M11),
    # and neither a UNC nor an unrelated drive root may supply a binding (M18).
    for roots, text in product(
            (("/server/share/project", "//elsewhere/share"),
             ("/server/share/project", "D:/repository")),
            ("//?/UNC/server/share/project", "//?/server/share/project")):
        for ordered in (roots, roots[::-1]):
            yield ordered, None, text

    # B3R-3: spaces before interior separators belong to these exact known
    # names. Neither operand may be silently merged with its space-free peer.
    for root in ("C:/Review /Person Name/project", "//server /share/project",
                 "//server/share /project"):
        for candidate, prefix, sep, encoding, suffix in product(
                (root, root.replace(" /", "/")), ("", "file:"),
                ("/", "\\"), ("plain", "combined"), ("", "/leaf%20name.py")):
            text = prefix + _encode(candidate.replace("/", sep), encoding) + suffix
            yield (root,), "C:", text
            yield (root.replace(" /", "/"),), "C:", text


def prose_cases():
    """Independent authored path fields separated by explicit prose tokens.

    Apply the Windows oracle to each field separately: prose is not submitted
    to url2pathname as if it belonged to the preceding URL's path.
    """
    root = "C:/Review/Person Name/project"
    for anchor, separator, tail, encoding in product(
            ("file:///C:/", "//?/C:/", "//./C:/"),
            (" and ", "\nthen "), ("t:probe", "C:relative", "plain prose"),
            ("plain", "combined")):
        path = anchor + "Review/Person Name/project"
        prefix = "file:" if path.startswith("file:") else ""
        path = prefix + _encode(path[len(prefix):], encoding)
        yield (root,), "C:", ((True, path), (False, separator + tail))
    for first, separator, later, encoding in product(
            ("file:///C:/unrelated", "//?/C:/unrelated", "//./C:/unrelated",
             "//?/GLOBALROOT/Device/unrelated"),
            (" and ", "\n"), ("/Review/Person Name/project", root),
            ("plain", "combined")):
        later = _encode(later, encoding)
        yield (root,), "C:", ((True, first), (False, separator), (True, later))

    # B4-01/02: unrelated independent fields force whole-field withholding.
    for later, separator in product(("C:/other", "file:///C:/other"), (" and ", "\n")):
        yield ("//server/share/project",), "C:", (
            (True, "file://server/share/project"), (False, separator), (True, later))
    for first, separator in product(("//?/C:/unrelated", "//./C:/unrelated", "file:///C:/unrelated"),
                                    (", ", "; ", ": ")):
        yield (root,), "C:", ((True, first), (False, separator), (True, "/Review/Person Name/project"))
    # B4-03: the colon is prose outside the URL root, never a drive token in it.
    for known, url, tail in product((root, "//server/share/project"), (False, True),
                                    (": failed", ":\nfailed")):
        path = ("file:" if url else "") + known
        yield (known,), "C:", ((True, path), (False, tail))
    # B4-04: repeated parents return to a space-bearing canonical prefix.
    for n in (1, 10, 100, 200):
        yield ("C:/a /project",), "C:", ((True, "C:/" + "a /z/../../" * n + "a /project"),)


def restart_cases():
    # FR67-1: a route continuing the URL/namespace body cannot hide a later
    # independent D3 start. Include two decoding levels and mixed separators.
    root = "C:/Review/Person Name/project"
    for first, route, separator, encoding, distinct in product(
            ("", "file:///C:/scratch ", "//?/C:/scratch ", "//./C:/scratch ",
             "https://example.test/x "), ("/other", "/api/users"),
            (" ", "\t", "; "), (0, 1, 2, "mixed"), (False, True)):
        later = "/Review/" + ("other" if distinct else "Person Name") + "/project"
        if encoding == "mixed":
            later = later.replace("/Review/", "/Review%252f").replace(" ", "%20")
        else:
            for _ in range(encoding):
                later = quote(later, safe="")
        yield ("C:/scratch", root), "C:", (
            (first.startswith(("file:", "//")), first.rstrip()), (False, " " if first else ""),
            (True, route), (False, separator), (True, later))


def punctuation_cases():
    # FR67-3: legal punctuation belongs to the entire Windows component.
    names = ["Person" + char + "Name" for char in "()[],'.;=&!+#@%{}~"] + [
        "Person(Name)", "Person[Name]", "Person,", "Person'", "Person;", "Person=", "Person & Name",
    ]
    for name, position, drive, anchor, encoding, distinct in product(
            names, (0, 1), (None, "C:"), ("/", "C:/", "//?/C:/", "//./C:/"),
            (0, 1, 2, "mixed"), (False, True)):
        body = ["Review", "Person", "project"]
        body[position] = name
        root = "C:/" + "/".join(body)
        if distinct:
            body[position] += "X"
        text = anchor + "/".join(body)
        if encoding == "mixed":
            text = text.replace("/", "%252f", 1).replace(name, quote(name, safe=""))
        else:
            for _ in range(encoding):
                text = quote(text, safe="")
        yield (root,), drive, text


@pytest.mark.skipif(os.name != "nt", reason="Windows lexical API")
def test_generated_punctuation_agrees_with_windows(record_property):
    failures = []
    count = 0
    started = time.monotonic()
    for roots, drive, text in punctuation_cases():
        expected = policy_expected(oracle_mask(roots, drive, text), roots)
        actual = inv._public_text(text, roots, scrub=False, workspace_drive=drive)
        if actual != expected:
            failures.append((roots, drive, text, actual, expected))
        count += 1
    elapsed = time.monotonic() - started
    record_property("spellings", count)
    record_property("mismatches", len(failures))
    record_property("elapsed_s", elapsed)
    print(f"punctuation grammar: {count} pairs, {len(failures)} mismatches, {elapsed:.3f}s")
    assert count == 3_200
    assert not failures, f"{len(failures)}/{count} mismatches; first 20: {failures[:20]!r}"


@pytest.mark.parametrize("text,withheld", [
    ("/Accounts/CaseFile:[LOCAL PATH]", True),
    (r"\Accounts\CaseFile:[LOCAL PATH]", True),
    ("/Accounts/CaseFile://localhost/[LOCAL PATH]", True),
    ("file:[LOCAL PATH]", False),
    ("/Other/CaseFile:[LOCAL PATH]", False),
])
@pytest.mark.parametrize("levels", [0, 1, 2])
def test_fu4_oracle_keeps_component_before_exempt_file_suffix(text, withheld, levels):
    # Derive the answer from the two whole names before the reserved colon,
    # independently of both the oracle's substitution and the production scan.
    for _ in range(levels):
        text = quote(text, safe="")
    expected = "[withheld: this text named a local path G6 could not mask exactly]" if withheld else text
    assert policy_expected(text, ("C:/Accounts/CaseFile/private",)) == expected


def policy_expected(masked, roots=()):
    """Independent regex oracle for the B4R-D3 residual grammar.

    A separator-only file URL prefix attached to an exact placeholder is the
    explicit protected-URL control. Inspect three views without altering output.
    """
    prefixes = set()
    for root in map(str, roots):
        views = (root,) if os.path.isabs(root) else (root, os.path.abspath(root))
        for root_view in views:
            for _ in range(3):
                path = root_view.replace("\\", "/")
                if path[:5].lower() == "file:":
                    path = path[5:]
                    drive = re.search(r"([A-Za-z])[:|]/", path)
                    if drive:
                        path = drive[1] + ":/" + path[drive.end():]
                    elif path[:12].lower() == "//localhost/":
                        path = path[11:]
                path = re.sub(r"^//[?.]/+", "", path)
                path = re.sub(r"^(?i:UNC)/+", "//", path)
                path = PureWindowsPath(path)
                body = path.parts[1:] if path.anchor else path.parts
                names = tuple(part.casefold() for part in body if part not in (".", ".."))
                if names:
                    prefixes.add(names[:2])
                root_view = unquote(root_view)
    original = masked
    for _ in range(3):
        # Retain file: so clause (d) can finish an earlier name at its colon.
        view = re.sub(r"(?i:file:(?:(?:[/\\]|%2f|%5c)*(?:localhost(?:[/\\]|%2f|%5c)+)?|"
                      r"(?:[/\\]|%2f|%5c){2}localhost))\[LOCAL PATH\]", "file:[LOCAL PATH]", masked)
        if (re.search(r"(?<![A-Za-z0-9])[A-Za-z]:[/\\]", view)
                or re.search(r"(?i:file:)(?!\[LOCAL PATH\])", view)):
            return "[withheld: this text named a local path G6 could not mask exactly]"
        for pair in re.finditer(r"[/\\]{2,}[^/\\ ]", view):
            scheme = re.search(r"([A-Za-z]{2,}):$", view[:pair.start()])
            boundary = (pair.start() == 0 or view[pair.start() - 1].isspace()
                        or view[pair.start() - 1] in ",;:([{<\"'=|")
            if boundary and (scheme is None or scheme[1].lower() == "file"):
                return "[withheld: this text named a local path G6 could not mask exactly]"
        # Look ahead so a component run cannot consume a later eligible start.
        # Legal punctuation/spaces remain whole; only reserved characters stop it.
        for rooted in re.finditer(
                r"(?=(?:^|[\s,;:([{<\"'=|])[/\\]([^/\\ <>:\"|?*\x00-\x1f][^<>:\"|?*\x00-\x1f]*))", view):
            parts = tuple(re.split(r"[/\\]+", rooted[1].casefold()))
            if any(parts[:k] in prefixes for k in (1, 2)):
                return "[withheld: this text named a local path G6 could not mask exactly]"
        masked = unquote(masked)
    return original


@lru_cache(maxsize=32768)
def _windows_full_path(value):
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetFullPathNameW(value, len(buffer), buffer, None)
    assert 0 < size < len(buffer), (value, size)
    path = buffer.value.replace("\\", "/")
    # Projection follows normalization, including parents that remove UNC/C:.
    if path[:4] in ("//?/", "//./"):
        path = "//" + path[8:] if path[4:8].lower() == "unc/" else path[4:]
    return path.rstrip("/").lower()


def _oracle_path(text):
    """Independent URL conversion and original offsets (ASCII grammar only)."""
    chars, offsets = [], []
    for match in re.finditer(r"%[0-9a-fA-F]{2}|.", text, re.S):
        chars.append(unquote(match.group()).replace("\\", "/"))
        offsets.append(match.start())
    offsets.append(len(text))
    decoded = "".join(chars)
    if decoded[:5].lower() == "file:":
        path = url2pathname(decoded[5:]).replace("\\", "/")
        start = len(decoded) - len(path)
        return path, offsets[start:]
    return decoded, offsets


def _oracle_resolve(path, drive):
    if path.startswith("/") and not path.startswith("//"):
        # An unbound root has its own comparison domain; the ambient drive
        # must not qualify it. Z: is only an oracle scaffold and is removed.
        resolved = _windows_full_path((drive or "Z:") + path)
        return resolved if drive else "unbound:" + resolved[2:]
    return _windows_full_path(path)


def oracle_mask(roots, drive, text):
    """Find the exact root span via Windows, retaining authored suffix bytes.

    Prefixes with remaining components get a sentinel child so Windows sees
    their true intermediate context (especially UNC shares ending in dots).
    No production matcher/parser/offset helper is used for expectations.
    """
    known = {_oracle_resolve(_oracle_path(root)[0], drive) for root in roots}
    path, offsets = _oracle_path(text)
    end = None
    for component in re.finditer(r"[^/]+", path):
        stop = component.end()
        prefix = path[:stop]
        tail = "/oracle-sentinel" if stop < len(path) else ""
        resolved = _oracle_resolve(prefix + tail, drive)
        if tail:
            resolved = resolved.removesuffix(tail)
        if resolved not in known:
            continue
        # Mask the name itself; authored terminal trimming stays in the suffix.
        short = stop
        while short > component.start() and path[short - 1] in " .":
            candidate = _oracle_resolve(path[:short - 1] + tail, drive)
            if tail:
                candidate = candidate.removesuffix(tail)
            if candidate != resolved:
                break
            short -= 1
        end = max(end or 0, short)
    return text if end is None else text[:offsets[0]] + "[LOCAL PATH]" + text[offsets[end]:]


@pytest.mark.skipif(os.name != "nt", reason="Windows lexical API")
def test_generated_spellings_agree_with_windows(record_property):
    started = time.monotonic()
    failures = []
    count = 0
    for roots, drive, text in grammar_cases():
        expected = policy_expected(oracle_mask(roots, drive, text), roots)
        masked = inv._public_text(text, roots, scrub=False, workspace_drive=drive)
        if masked != expected:
            failures.append((roots, drive, text, masked, expected))
        count += 1
    # B4-05: give production only the raw relative workspace. The independent
    # oracle uses its lexical absolute spelling, never an extra production root.
    for spelling in ("%2fscratch", "./%2fscratch", "%43%3a%2fscratch"):
        workspace = Path(spelling)
        absolute = os.path.abspath(workspace).replace("\\", "/")
        drive = Path(absolute).drive
        text = "Used " + absolute
        expected = policy_expected("Used " + oracle_mask((absolute,), drive, absolute), (workspace,))
        masked = inv._public_text(text, (workspace,), scrub=False, workspace_drive=drive)
        if masked != expected:
            failures.append(((spelling,), drive, text, masked, expected))
        count += 1
    for roots, drive, fields in prose_cases():
        text = "".join(value for _, value in fields)
        expected = policy_expected("".join(oracle_mask(roots, drive, value) if is_path else value
                                          for is_path, value in fields), roots)
        masked = inv._public_text(text, roots, scrub=False, workspace_drive=drive)
        if masked != expected:
            failures.append((roots, drive, text, masked, expected))
        count += 1
    for roots, drive, fields in restart_cases():
        text = "".join(value for _, value in fields)
        exact = policy_expected("".join(oracle_mask(roots, drive, value) if is_path else value
                                        for is_path, value in fields), roots)
        # FR67-1 permits the residual check to withhold if the earlier exact
        # URL/namespace candidate retains the later independent start. Derive
        # that alternative from authored bytes, never from production output.
        retained = policy_expected(oracle_mask(roots, drive, fields[0][1])
                                   + "".join(value for _, value in fields[1:]), roots)
        expected = (exact, retained)
        masked = inv._public_text(text, roots, scrub=False, workspace_drive=drive)
        if masked not in expected:
            failures.append((roots, drive, text, masked, expected))
        count += 1
    elapsed = time.monotonic() - started
    record_property("spellings", count)
    record_property("mismatches", len(failures))
    record_property("elapsed_s", elapsed)
    print(f"grammar: {count} pairs, {len(failures)} mismatches, {elapsed:.3f}s")
    assert 80_000 <= count <= 160_000, count
    assert not failures, f"{len(failures)}/{count} mismatches; first 20: {failures[:20]!r}"
    assert elapsed < 30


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
