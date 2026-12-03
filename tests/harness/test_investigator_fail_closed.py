"""B4R-D: one fail-closed policy on every public text surface, with bounded work."""
from contextlib import nullcontext
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from urllib.parse import quote

import pytest

from g6.harness import investigator as inv


ROOT = "C:/Review/Person Name/project"
NOTICE = "[withheld: this text named a local path G6 could not mask exactly]"

PUNCTUATION_NAMES = ["Person" + char + "Name" for char in "()[],'.;=&!+#@%{}~"] + [
    "Person(Name)", "Person[Name]", "Person,", "Person'", "Person;", "Person=", "Person & Name",
]


def surfaces(monkeypatch, text, workspace=None, repo=ROOT):
    workspace = Path("C:/scratch") if workspace is None else workspace
    probe = inv.Probe(id="symptom", kind="symptom", path="tests/test_symptom.py",
                      target="calc:add", rationale=text, quotes=["add returns the sum"])
    monkeypatch.setattr(inv, "_workspace", lambda *a: nullcontext(workspace))
    monkeypatch.setattr(inv, "_inventory", lambda *a: {})
    monkeypatch.setattr(inv, "_prepare", lambda *a: (text, text))
    monkeypatch.setattr(inv, "_context", lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, "_admit", lambda *a: ([(probe, "def test_probe(): pass\n")], False))
    monkeypatch.setattr(inv, "_run", lambda *a, **kw: ("passed", None))
    session = inv.ScriptedSession([])
    report = inv.investigate(SimpleNamespace(repo=Path(repo)), text,
        session_factory=inv.SessionFactory({"codex": lambda: session}),
        budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    assert report.stop_reason == "round limit", report.stop_reason
    assert session.requests[0].workspace is workspace
    drive = Path(os.path.abspath(workspace)).drive if os.name == "nt" else None
    drive = drive if drive and len(drive) == 2 and drive[1] == ":" else None
    refused = inv.InvestigationReport()
    inv._refuse(refused, 1, text, roots=(workspace, repo), workspace_drive=drive)
    feedback = inv._request(SimpleNamespace(repo=Path(repo)), workspace, text, text,
                           "plan", 2, 100, report, ({}, [], {}))
    return (session.requests[0].issue, report.results[0]["probe"]["rationale"],
            feedback.results[0]["probe"]["rationale"], refused.refused[0]["reason"])


@pytest.mark.parametrize("name", ["file", "Profile"])
@pytest.mark.parametrize("separator", ["/", "\\"])
@pytest.mark.parametrize("levels", [0, 1, 2])
def test_fu4_masked_file_suffix_finishes_protected_component(monkeypatch, name, separator, levels):
    text = separator + "Accounts" + separator + name + ":[LOCAL PATH]"
    for _ in range(levels):
        text = quote(text, safe="")
    assert surfaces(monkeypatch, text, workspace=Path("//other/safe/scratch"),
                    repo=f"C:/Accounts/{name}/private") == (NOTICE,) * 4


@pytest.mark.parametrize("levels", [0, 1])
def test_fu4_exact_mask_leaves_protected_component_before_colon(monkeypatch, levels):
    workspace = Path("//other/safe/scratch")
    text = "/Accounts/CaseFile:" + workspace.as_posix()
    for _ in range(levels):
        text = quote(text, safe="")
    assert surfaces(monkeypatch, text, workspace=workspace,
                    repo="C:/Accounts/CaseFile/private") == (NOTICE,) * 4


@pytest.mark.parametrize("name", PUNCTUATION_NAMES)
# LEAD NOTE 2026-12-03: Windows-only (CI runs this file on Linux); assertions unchanged.
@pytest.mark.parametrize("binding,encoding", [
    pytest.param(binding, encoding, marks=pytest.mark.skipif(
        sys.platform != "win32" and binding != "unbound" and encoding in (0, 1),
        reason="Single-separator paths bind to a workspace drive only on Windows"))
    for binding in ("unbound", "repo-drive", "workspace")
    for encoding in (0, 1, 2, "mixed", "namespace")
])
def test_fr67_punctuation_on_every_surface(monkeypatch, name, encoding, binding):
    root = f"C:/Review/{name}/project"
    workspace = Path(root if binding == "workspace" else "C:/scratch")
    if binding == "unbound":
        workspace = Path("//other/safe/scratch")
    text = root[2:]
    if encoding == "namespace":
        text = "//?/" + root
    elif encoding == "mixed":
        text = text.replace("/Review/", "/Review%252f")
        text = text.replace(name, quote(name, safe=""))
    else:
        for _ in range(encoding):
            text = quote(text, safe="")
    # An unbound body cannot match the C: root; the residual check must catch it.
    expected = NOTICE if encoding in (2, "mixed") or binding == "unbound" and encoding != "namespace" else "[LOCAL PATH]"
    assert surfaces(monkeypatch, text, workspace=workspace,
                    repo="C:/repo" if binding == "workspace" else root) == (expected,) * 4


@pytest.mark.parametrize("name", PUNCTUATION_NAMES)
def test_fr67_punctuation_compares_whole_components(name):
    components = {("review", name.casefold())}
    assert inv._withhold_rooted_paths(f"/Review/{name}/x", components) == NOTICE
    for different in (name + "X", name + " Other", "X" + name):
        text = f"/Review/{different}/x"
        assert inv._withhold_rooted_paths(text, components) == text
    text = f"/Review/{name} Other"
    assert inv._withhold_rooted_paths(text, components) == text
    # The same separator must continue the legal name and admit a fresh start.
    assert inv._withhold_rooted_paths(f"/unrelated/{name}; /Review/{name}/x", components) == NOTICE


def test_fr67_exact_budget_policy_is_documented():
    assert "128 * (n + 1)" in inv._public_text.__doc__
    limits = Path("docs/releases/KNOWN_LIMITS.md").read_text(encoding="utf-8")
    assert "128 * (n + 1)" in limits and "WITHHELD_FIELD" in limits


@pytest.mark.parametrize("path", [
    "C:/other", "a C:\\other", "\\\\?\\C:\\other", "file:///C:/other",
    "//server/share", "\\\\server\\share", "/\\server/share", "\\/server/share",
    "\\\\?\\", "//?/", "//./", "file://server/share", "FiLe:opaque",
])
@pytest.mark.parametrize("encodings", [0, 1, 2])
def test_unrelated_root_withholds_every_surface(monkeypatch, path, encodings):
    for _ in range(encodings):
        path = quote(path, safe="")
    assert surfaces(monkeypatch, "Observed " + path) == (NOTICE,) * 4


@pytest.mark.parametrize("text,expected", [
    *[(s, s) for s in ("plain prose", "https://example.test/x", "http://example.test/x",
                       "and/or", "tests/x.py", "./x", "../x", "t:probe", "1/2",
                       "[LOCAL PATH]", "file:///[LOCAL PATH]", "[LOCAL PATH]/sub",
                       "https:/", "ab://server/share")],
    (ROOT, "[LOCAL PATH]"), ("file:///" + ROOT, "file:///[LOCAL PATH]"),
    (ROOT + "/sub", "[LOCAL PATH]/sub"),
])
def test_over_withholding_controls(monkeypatch, text, expected):
    assert surfaces(monkeypatch, text) == (expected,) * 4


@pytest.mark.parametrize("text", [
    ", /Review/Person Name/project", "/review/PERSON NAME/x", "/Review/%50erson Name",
    r", \Review\Person Name\project", r"\review\PERSON NAME\x", r"\Review\%50erson Name",
])
@pytest.mark.parametrize("encoded", [False, True])
def test_d2_shared_component_withholds_every_surface(monkeypatch, text, encoded):
    if encoded:
        text = quote(text, safe="")
    # No workspace drive binds this single-slash spelling to the protected C: root.
    assert surfaces(monkeypatch, text, workspace=Path("//other/safe/scratch")) == (NOTICE,) * 4


@pytest.mark.parametrize("text", [
    "/api/users returns an error", "/tmp is an input", "[LOCAL PATH]/x",
    r"\api\users returns an error", r"\tmp is an input", r"[LOCAL PATH]\x",
    "/ReviewX/Person Names/projectile", "/Users/x",
    *[boundary + "/other" for boundary in ",;:([{<\"'=|"],
])
@pytest.mark.parametrize("encoded", [False, True])
def test_d2_unrelated_component_keeps_every_surface(monkeypatch, text, encoded):
    if encoded:
        text = quote(text, safe="")
    assert surfaces(monkeypatch, text) == (text,) * 4


@pytest.mark.parametrize("root,text,expected", [
    ("C:/tmp/project", "/tmp is an input", "/tmp is an input"),
    ("C:/Review/%50erson Name/project", "/PERSON NAME/x", "/PERSON NAME/x"),
    ("C:/Review/Person Name/project", "/c/x", "/c/x"),
    ("//server/share/project", "/server/share/x", "/server/share/x"),
    ("//?/UNC/server/share/project", "/server/share/x", "/server/share/x"),
    ("//?/C:/Review/project", "/c/x", "/c/x"),
    ("C:/./../Review/project", "/./../x", "/./../x"),
])
@pytest.mark.parametrize("encoded", [False, True])
def test_d2_root_components_exclude_anchors_and_dots(root, text, expected, encoded):
    if encoded:
        text = quote(text, safe="")
    assert inv._public_text(text, (root,), scrub=False) == (NOTICE if expected == NOTICE else text)


@pytest.mark.parametrize("root,text,withheld", [
    (ROOT, ", /Review/Person Name/project", True),
    (ROOT, "/review/PERSON NAME/x", True),
    (ROOT, "/Review/%50erson Name", True),
    (ROOT, "/Review//Person Name/x", True),
    ("C:/Users/Person/AppData/project", "/Users/Person/AppData/cache", True),
    ("C:/Users/Person/AppData/project", "/api/users returns 500 ...", False),
    (ROOT, "/Review/other", False),
    (ROOT, "/review/PERSON", False),
    ("C:/tmp/project", "/tmp is an input", False),
    (ROOT, "/other/Review/Person Name", False),
    ("C:/Review", "/review/x", True),
    ("//server/share/Review/Person Name/project", "/review/PERSON NAME/x", True),
    ("C:/Review/%50erson Name/project", "/review/PERSON NAME/x", True),
])
@pytest.mark.parametrize("encoded", [False, True])
def test_d3_root_prefix_on_every_surface(monkeypatch, root, text, withheld, encoded):
    if encoded:
        text = quote(text, safe="")
    # An unrelated UNC workspace leaves the single-separator shape unbound.
    expected = NOTICE if withheld else text
    assert surfaces(monkeypatch, text, workspace=Path("//other/safe/scratch"), repo=root) == (expected,) * 4


@pytest.mark.parametrize("text,withheld", [
    ("a///app/views.py", False), ("b////app/views.py", False),
    ("a%2f%2f%2fapp/views.py", False),
    ("//server/share", True), (r" \\server", True), ("(//?/C:/x", True),
    ("///server/share", True),
    *[(prefix + "//server/share", True) for prefix in [" ", "\t", *",;:([{<\"'=|"]],
    *[(prefix + "///app/views.py", False) for prefix in "aZ0._-"],
])
@pytest.mark.parametrize("encoded", [False, True])
def test_d3_separator_boundaries_on_every_surface(monkeypatch, text, withheld, encoded):
    if encoded:
        text = quote(text, safe="")
    assert surfaces(monkeypatch, text) == ((NOTICE if withheld else text),) * 4


@pytest.mark.parametrize("prefix,withheld", [
    ("file:", False), ("file:///", False), ("file:/", False), ("file:%2f", False),
    ("file://localhost/", False), ("FiLe:%5C%2fLOCALHOST%5c", False),
    ("file:prefix", True), ("file://server/", True), ("file:localhost", True),
])
@pytest.mark.parametrize("encoded", [False, True])
def test_d3_masked_file_prefix_on_every_surface(monkeypatch, prefix, withheld, encoded):
    if encoded:
        prefix = quote(prefix, safe="")
    text = prefix + "[LOCAL PATH]"
    assert surfaces(monkeypatch, text) == ((NOTICE if withheld else text),) * 4


@pytest.mark.parametrize("root,text,expected", [
    (ROOT, "file:" + ROOT, "file:[LOCAL PATH]"),
    (ROOT, "file:///" + ROOT, "file:///[LOCAL PATH]"),
    (ROOT, "file:/" + ROOT, "file:/[LOCAL PATH]"),
    (ROOT, "file:%2fC%3a%2fReview%2fPerson%20Name%2fproject", "file:%2f[LOCAL PATH]"),
    ("/home/person/project", "file://localhost/home/person/project/module.py",
     "file://localhost[LOCAL PATH]/module.py"),
    (ROOT, "file:prefixC|/Review/Person%20Name/project", NOTICE),
    (ROOT, "file://server/other", NOTICE),
])
def test_d3_file_exact_output_on_every_surface(monkeypatch, root, text, expected):
    assert surfaces(monkeypatch, text, repo=root) == (expected,) * 4


def test_shared_check_serves_every_surface(monkeypatch):
    check = inv._withhold_rooted_paths
    monkeypatch.setattr(inv, "_withhold_rooted_paths",
                        lambda value, components: "checked" if value in ("plain prose", "checked")
                        else check(value, components))
    assert surfaces(monkeypatch, "plain prose") == ("checked",) * 4


@pytest.mark.parametrize("first", ["", "file:///C:/scratch ", "//?/C:/scratch ",
                                    "//./C:/scratch ", "https://example.test/x "])
@pytest.mark.parametrize("encoding", [0, 1, 2, "mixed"])
@pytest.mark.parametrize("separator", [" ", "\t", "; "])
@pytest.mark.parametrize("route", ["/other", "/api/users"])
def test_fr67_independent_root_after_route_on_every_surface(monkeypatch, first, encoding, separator, route):
    later = "/Review/Person Name/project"
    if encoding == "mixed":
        later = "/Review%252fPerson%20Name/project"
    else:
        for _ in range(encoding):
            later = quote(later, safe="")
    # The URL/namespace exact pass may retain the later start inside its body.
    # D3 must still inspect it independently of the earlier route continuation.
    masked_first = {"": "", "file:///C:/scratch ": "file:///[LOCAL PATH] ",
                    "//?/C:/scratch ": "[LOCAL PATH] ", "//./C:/scratch ": "[LOCAL PATH] ",
                    "https://example.test/x ": "https://example.test/x "}[first]
    exact = masked_first + route + separator + "[LOCAL PATH]"
    assert all(value in (NOTICE, exact)
               for value in surfaces(monkeypatch, first + route + separator + later))


@pytest.mark.parametrize("encoding", [0, 1, 2, "mixed"])
def test_fr67_distinct_later_root_keeps_every_surface(monkeypatch, encoding):
    later = "/Review/other/project"
    if encoding == "mixed":
        later = "/Review%252fother/project"
    else:
        for _ in range(encoding):
            later = quote(later, safe="")
    text = "file:///C:/scratch /api/users " + later
    assert surfaces(monkeypatch, text) == ("file:///[LOCAL PATH] /api/users " + later,) * 4


def test_fr67_fresh_start_preserves_space_bearing_continuation():
    # At the second slash both the original trailing-space component and a
    # fresh rooted start are eligible. Retaining only the new start loses D3.
    assert inv._withhold_rooted_paths("/Review /Person Name/x", {("review ", "person name")}) == NOTICE


@pytest.mark.parametrize("author", [ROOT, "unknown"])
def test_fr67_rejected_author_family_is_empty(author):
    report = inv.investigate(SimpleNamespace(repo=Path(ROOT)),
        {"issue": "plain prose", "author_family": author},
        session_factory=inv.SessionFactory({}),
        budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    assert report.stop_reason == "unknown author family"
    assert report.families["author"] == ""
    if author == ROOT:
        assert author not in report.model_dump_json() + report.markdown()


@pytest.mark.parametrize("unit", ["/", "%2f", "file:", "a:", "/unrelated/x ", "/unrelated "])
def test_check_work_is_linear(monkeypatch, unit):
    original = inv._rooted_path_view
    counts = []
    for n in (10_000, 20_000):
        work = [0]

        def counted(value, components):
            work[0] += len(value)
            return original(value, components)

        with monkeypatch.context() as patch:
            patch.setattr(inv, "_rooted_path_view", counted)
            inv._withhold_rooted_paths(unit * n, {("review", "person name")})
        counts.append(work[0])
        assert work[0] <= 3 * len(unit * n)
    assert counts[1] <= 2.01 * counts[0], counts


def test_exact_work_budget_withholds(monkeypatch):
    monkeypatch.setattr(inv, "_EXACT_WORK_FACTOR", 0)
    assert inv._public_text(ROOT, (ROOT,), scrub=False) == NOTICE


UNICODE_WHITESPACE = [*range(0x09, 0x0E), *range(0x1C, 0x21), 0x85, 0xA0, 0x1680,
                      *range(0x2000, 0x200B), 0x2028, 0x2029, 0x202F, 0x205F, 0x3000]


@pytest.mark.parametrize("codepoint", UNICODE_WHITESPACE, ids=lambda code: f"U+{code:04X}")
@pytest.mark.parametrize("tail", ["", "word"])
def test_namespace_unicode_whitespace_scan_work(codepoint, tail):
    # Each Python Unicode whitespace character gets the same ASCII control.
    for space in (chr(codepoint), " "):
        counts = []
        for size in (2_000, 4_000):
            reads = []

            class Counted(str):
                def __iter__(self):
                    for char in super().__iter__():
                        reads.append(char)
                        yield char

            component = Counted("name" + space * size + tail)
            work = inv._MaskWork(len(component))
            initial = work.remaining
            expected = space in "\r\n" or bool(tail)
            assert inv._namespace_field_break(component, work) is expected
            assert initial - work.remaining == len(reads)
            assert 0 < len(reads) <= len(component)
            counts.append(len(reads))
        assert counts[1] <= 2 * counts[0], counts


@pytest.mark.parametrize("codepoint", UNICODE_WHITESPACE, ids=lambda code: f"U+{code:04X}")
def test_namespace_unicode_whitespace_exact_work(monkeypatch, codepoint):
    original = inv._namespace_field_break
    budgets = []

    class MeasuredWork(inv._MaskWork):
        def __init__(self, size):
            super().__init__(size)
            budgets.append(self)

    monkeypatch.setattr(inv, "_MaskWork", MeasuredWork)
    for space in (chr(codepoint), " "):
        counts, scan_counts = [], []
        for size in (2_000, 4_000):
            scanned = []

            def measured(component, work):
                before = work.remaining
                result = original(component, work)
                scanned.append(before - work.remaining)
                return result

            with monkeypatch.context() as patch:
                patch.setattr(inv, "_namespace_field_break", measured)
                text = "//?/C:/unrelated" + space * size + "/next"
                assert inv._public_text(text, (ROOT,), scrub=False) == NOTICE
            assert scanned and 0 < sum(scanned) <= len(text)
            assert budgets[-1].remaining > 0
            counts.append(inv._EXACT_WORK_FACTOR * (len(text) + 1) - budgets[-1].remaining)
            scan_counts.append(sum(scanned))
        assert counts[1] <= 2 * counts[0], counts
        assert scan_counts[1] <= 2 * scan_counts[0], scan_counts


def test_namespace_scan_budget_exhaustion_withholds_whole(monkeypatch):
    original = inv._namespace_field_break
    exhausted = []

    def limited(component, work):
        work.remaining = len(component) // 2
        try:
            return original(component, work)
        finally:
            exhausted.append(work.remaining)

    monkeypatch.setattr(inv, "_namespace_field_break", limited)
    text = "prefix //?/C:/unrelated" + "\u2003" * 4_000 + "/next suffix"
    assert inv._public_text(text, (ROOT,), scrub=False) == NOTICE
    assert exhausted == [-1]


@pytest.mark.parametrize("field", ["id", "path"])
def test_existing_unknown_identifier_mask_precedes_check(field):
    report = inv.InvestigationReport()
    inv._refuse(report, 1, "fixed rule", {field: "prefix|/private/person/file.py"})
    assert report.refused[0][field] == "[LOCAL PATH]"


@pytest.mark.parametrize("root,url", [(ROOT, "file:///" + ROOT),
                                      ("//server/share/project", "file://server/share/project")])
@pytest.mark.parametrize("tail", [": failed", ":\nfailed"])
def test_colon_straddling_url_endpoint_masks_exactly(monkeypatch, root, url, tail):
    prefix = "file:///" if root == ROOT else "file:"
    assert surfaces(monkeypatch, url + tail, repo=root) == (prefix + "[LOCAL PATH]" + tail,) * 4


@pytest.mark.parametrize("spelling", ["%2fscratch", "./%2fscratch", "%43%3a%2fscratch"])
def test_raw_relative_workspace_masks_lexical_absolute(monkeypatch, spelling):
    workspace = Path(spelling)
    concrete = os.path.abspath(workspace).replace("\\", "/")
    assert surfaces(monkeypatch, "Used " + concrete, workspace) == ("Used [LOCAL PATH]",) * 4
