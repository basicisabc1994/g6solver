# SPDX-License-Identifier: Apache-2.0
"""Lead rulings FU1-01 through FU1-04, using offline inputs only."""
from contextlib import nullcontext
import os
import time
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pytest

from g6.harness import investigator as inv
from tests.harness.test_investigator_path_grammar import policy_expected


@pytest.mark.parametrize("root,spelling", [
    ("C:/Review/Person Name/project", r"\\?\C:\Review\Person Name\project"),
    pytest.param("C:/Review/Person Name/project", r"c:\review/Person Name\PROJECT",
                 marks=pytest.mark.skipif(os.name != "nt", reason="Windows root case equivalence")),
    ("C:/Review/Person Name/project", "file:///C:/Review/Person%20Name/project"),
    ("C:/Review/Person Name/project", "file:///C%3a%2fReview%2fPerson%20Name%2fproject"),
    ("//server/share/project", r"\\?\UNC\server\share\project"),
    ("//server/share/project", r"\\server/share\project"),
    ("/home/Person Name/project", "file:///home/Person%20Name/project"),
    ("/home/Andr\u00e9/project", "file:///home/Andr%C3%A9/project"),
])
def test_fu1_01_masks_original_span_only(root, spelling):
    text = "Open (" + spelling + "/module%20name.py), keep %41 as authored."
    prefix = "file:///" if spelling.startswith("file:///") and ":" in root else "file://"
    prefix = prefix if spelling.startswith("file:") else ""
    assert inv._public_text(text, (root,), scrub=False) == (
        "Open (" + prefix + "[LOCAL PATH]/module%20name.py), keep %41 as authored.")


@pytest.mark.parametrize("text", ["a/app/views.py", "b/app/views.py", "/apple", "/app.py", "/app\u00bd",
                                      "a%2fapp/views.py", "/app%2epy", "/app%5fname"])
def test_fu1_01_keeps_authored_name_boundaries(text):
    assert inv._public_text(text, ("/app",), scrub=False) == text


@pytest.mark.parametrize("root,text,expected", [
    ("/home/Person%20Name/project", "/home/Person%20Name/project/file", "[LOCAL PATH]/file"),
    ("/home/Person%20Name/project", "file:///home/Person%2520Name/project/file", "file://[LOCAL PATH]/file"),
    ("/home/person/project", "file://localhost/home/person/project/file", "file://localhost[LOCAL PATH]/file"),
    ("C:/Review/project", "file://localhost/C:/Review/project/file", "file://localhost/[LOCAL PATH]/file"),
])
def test_fu1_01_file_uri_authority_and_literal_percent_roots(root, text, expected):
    # B4R-D clause (c) also withholds a remaining file: authority.
    assert inv._public_text(text, (root,), scrub=False) == policy_expected(expected)


def test_fu1_01_feedback_and_refusal_reason_mask_scratch_uri():
    workspace = Path("C:/Scratch Folder/g6_repo_copy_123")
    uri = PureWindowsPath(str(workspace)).as_uri()
    report = inv.InvestigationReport(results=[{"probe": {"rationale": "Used " + uri}}])
    inv._refuse(report, 1, "Scratch " + uri, roots=(workspace,))
    request = inv._request(SimpleNamespace(repo=Path("C:/repo")), workspace, "plain", "", "plan", 2, 100,
                           report, ({}, [], {}))
    assert "Scratch%20Folder" not in request.prompt()
    assert report.refused[0]["reason"] == "Scratch file:///[LOCAL PATH]"
    assert request.results[0]["probe"]["rationale"] == "Used file:///[LOCAL PATH]"


def test_fu1_01_stored_probe_masks_roots_without_rewriting_run_input(monkeypatch):
    workspace = Path("C:/Scratch Folder/g6_repo_copy_123")
    uri = PureWindowsPath(str(workspace)).as_uri()
    rationale = "Used " + uri + " api_key=PLANTED-STORED-TEXT"
    record = inv.Probe(id="symptom", kind="symptom", path="tests/test_symptom.py", target="calc:add",
                       rationale=rationale, quotes=["add returns the sum"])
    monkeypatch.setattr(inv, "_workspace", lambda *a: nullcontext(workspace))
    monkeypatch.setattr(inv, "_inventory", lambda *a: {})
    monkeypatch.setattr(inv, "_prepare", lambda *a: ("add returns the sum", ""))
    monkeypatch.setattr(inv, "_context", lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, "_admit", lambda *a: ([(record, "def test_probe(): pass\n")], False))
    ran = []

    def run(change, probe, source, **kwargs):
        ran.append(probe)
        assert probe.rationale == rationale
        return "passed", None

    monkeypatch.setattr(inv, "_run", run)
    report = inv.investigate(SimpleNamespace(repo=Path("C:/repo")), "add returns the sum",
                             session_factory=inv.SessionFactory({"codex": lambda: inv.ScriptedSession([])}),
                             budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    assert ran == [record, record]
    assert "Scratch%20Folder" not in report.model_dump_json()
    assert report.results[0]["probe"]["rationale"] == "Used file:///[LOCAL PATH] api_key=PLANTED-STORED-TEXT"


@pytest.mark.parametrize("delimiter", ["[", "|", '"', "'", "(", ",", ": ", " ", "{"])
@pytest.mark.parametrize("field", ["id", "path"])
def test_fu1_02_unknown_paths_masked_before_storage_and_resend(delimiter, field):
    value = "prefix" + delimiter + "/private/person/repository/test_x.py"
    report = inv.InvestigationReport()
    inv._refuse(report, 1, "invalid field", {field: value})
    assert report.refused[0][field] == "[LOCAL PATH]"
    request = inv._request(SimpleNamespace(repo=Path("C:/repo")), Path("C:/scratch"), "plain", "", "plan", 2,
                           100, report, ({}, [], {}))
    assert "/private/person" not in report.model_dump_json() + request.prompt()


@pytest.mark.parametrize("field,limit", [("id", 64), ("path", 300)])
def test_fu1_02_detects_paths_beyond_retained_limit(field, limit):
    report = inv.InvestigationReport()
    inv._refuse(report, 1, "invalid field", {field: "x" * limit + "|/private/person/file.py"})
    assert report.refused[0][field] == "[LOCAL PATH]"


def test_fu1_02_long_known_root_masked_before_reason_truncation():
    root = "//server/share/" + "/".join(["segment"] * 50)
    report = inv.InvestigationReport()
    inv._refuse(report, 1, "Scratch " + root + "/tests", roots=(root,))
    assert report.refused[0]["reason"] == "Scratch [LOCAL PATH]/tests"


@pytest.mark.parametrize("text", ["t:probe", "a:b", "Z:", "T:relative", "tests/test_probe.py"])
def test_fu1_02_drive_relative_identifiers_stay_whole(text):
    report = inv.InvestigationReport()
    inv._refuse(report, 1, "invalid id", {"id": text})
    assert report.refused[0]["id"] == text


def test_fu1_03_checks_deadline_between_rejected_hits(monkeypatch):
    now = [0.0]

    class Issue(str):
        def find(self, *args):
            now[0] += 1
            return super().find(*args)

    monkeypatch.setattr(inv.time, "monotonic", lambda: now[0])
    assert inv._quoted("a a a", Issue("xa a a " * 10), deadline=2) is False
    assert now[0] == 2


def test_fu1_03_expiry_preserves_existing_wall_clock_result(monkeypatch):
    now = [0.0]
    record = inv.Probe(id="symptom", kind="symptom", path="tests/test_symptom.py", target="calc:add",
                       rationale="Check the rule.", quotes=["a a a"])
    monkeypatch.setattr(inv.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(inv, "_workspace", lambda *a: nullcontext(Path("unused-workspace")))
    monkeypatch.setattr(inv, "_inventory", lambda *a: {})
    monkeypatch.setattr(inv, "_prepare", lambda *a: ("xa a a " * 10, ""))
    monkeypatch.setattr(inv, "_context", lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, "_admit", lambda *a: ([(record, "def test_probe(): pass\n")], False))

    def quoted(quote, issue, *, deadline):
        assert deadline == 12
        now[0] = deadline
        return False

    monkeypatch.setattr(inv, "_quoted", quoted)
    report = inv.investigate(SimpleNamespace(repo=Path("unused-repo")), "plain",
                             session_factory=inv.SessionFactory({"codex": lambda: inv.ScriptedSession([])}),
                             budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    assert report.stop_reason == "wall-clock limit"
    assert report.runs_used == 0
    assert report.results[0]["quotes_verified"] is False


def test_fu1_04_limit_describes_unicode_alphanumeric_in_both_clauses():
    assert "followed by anything but a Unicode alphanumeric character, `_`, `.` or `-`" in inv.__doc__
    assert "by a `.` not followed by a Unicode alphanumeric character or `_`" in inv.__doc__
    assert inv._public_text("/api\u00bd /api.\u00bd", ("/api",), scrub=False) == "/api\u00bd /api.\u00bd"


@pytest.mark.parametrize("root,alias,prefix", [
    ("C:/Review/Person Name", "C:/Review//Person Name", ""),
    ("C:/Review/Person Name", "C:/Review/./Person Name", ""),
    ("C:/Review/Person Name", "C:/Review/unused/../Person Name", ""),
    ("C:/Review/Person Name", r"C:\\Review\\Person Name", ""),
    ("//server/share/project", "//server/share/./project", ""),
    ("//server/share/project", "//server/share//project", ""),
    ("//server/share/project", r"\\?\UNC\server\share\unused\..\project", ""),
    ("C:/Review/Person Name", "file:///C:/Review/%2e/Person%20Name", "file:///"),
    ("C:/Review/Person Name", "file://localhost/C:/Review/unused/%2e%2e/Person%20Name", "file://localhost/"),
    ("//server/share/project", "file://server/share/unused/../project", "file:"),
    ("C:/Review/./unused/../Person Name", "C:/Review/Person Name", ""),
    (r"\\?\C:\Review\\Person Name", "C:/Review/unused/../Person Name", ""),
    ("/home/Person Name", "file:///home/unused/%2e%2e/Person%20Name", "file://"),
])
def test_fu2_01_canonical_components_keep_original_suffix(root, alias, prefix):
    suffix = r"/authored%20name\..\module.py), keep %41."
    # B4R-D clause (c) withholds a remaining file: authority.
    assert inv._public_text("Open (" + alias + suffix, (root,), scrub=False) == policy_expected(
        "Open (" + prefix + "[LOCAL PATH]" + suffix)


def test_fu2_01_masks_when_an_intermediate_prefix_reaches_root():
    text = "Open C:/Review/Person Name/../other.py"
    assert inv._public_text(text, ("C:/Review/Person Name",), scrub=False) == "Open [LOCAL PATH]/../other.py"


@pytest.mark.parametrize("root,alias,expected", [
    ("C:/", "C:\\", "[LOCAL PATH]"),
    ("/", "/", "[LOCAL PATH]"),
    ("//server/share", "//server/share/../../project", "[LOCAL PATH]/../../project"),
    ("file://server/share/project", "file://server/share/./project", "file:[LOCAL PATH]"),
])
def test_fu2_01_canonical_anchor_and_file_uri_roots(root, alias, expected):
    assert inv._public_text(alias, (root,), scrub=False) == expected


@pytest.mark.parametrize("suffix", ["/authored%20file.py", "./authored%20file.py"])
def test_fu2_01_case_normalization_keeps_original_component_offsets(suffix):
    root = "C:/Review/\u0130"
    assert inv._public_text(root + suffix, (root,), scrub=False) == "[LOCAL PATH]" + suffix


@pytest.mark.parametrize("text", ["C:/Review/Person Namex", "C:/Review/./Person Namex/file.py",
                                      "C:/Review/Person%20Name%78/file.py"])
def test_fu2_01_distinct_component_sharing_a_prefix_is_kept(text):
    # B4R-D clause (a): the distinct drive root forces whole-field withholding.
    assert inv._public_text(text, ("C:/Review/Person Name",), scrub=False) == inv.WITHHELD_FIELD


def test_fu2_01_canonical_scratch_root_masks_stored_rationale_and_feedback(monkeypatch):
    workspace = Path("C:/Review/Person Name/project")
    rationale = "Used C:/Review/unused/../Person Name//project/authored%20file.py"
    record = inv.Probe(id="symptom", kind="symptom", path="tests/test_symptom.py", target="calc:add",
                       rationale=rationale, quotes=["add returns the sum"])
    monkeypatch.setattr(inv, "_workspace", lambda *a: nullcontext(workspace))
    monkeypatch.setattr(inv, "_inventory", lambda *a: {})
    monkeypatch.setattr(inv, "_prepare", lambda *a: ("add returns the sum", ""))
    monkeypatch.setattr(inv, "_context", lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, "_admit", lambda *a: ([(record, "def test_probe(): pass\n")], False))

    def run(change, probe, source, **kwargs):
        assert probe.rationale == rationale
        return "passed", None

    monkeypatch.setattr(inv, "_run", run)
    report = inv.investigate(SimpleNamespace(repo=Path("C:/repo")), "add returns the sum",
                             session_factory=inv.SessionFactory({"codex": lambda: inv.ScriptedSession([])}),
                             budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    expected = "Used [LOCAL PATH]/authored%20file.py"
    assert report.results[0]["probe"]["rationale"] == expected
    assert "Person Name" not in report.model_dump_json()
    request = inv._request(SimpleNamespace(repo=Path("C:/repo")), workspace, rationale, "", "plan", 2, 100,
                           report, ({}, [], {}))
    assert request.issue == expected
    assert request.results[0]["probe"]["rationale"] == expected
    assert "Person Name" not in request.prompt()


def test_fu2_02_limit_explains_decoded_boundary_and_literal_percent_fallback():
    assert "percent-decoded, lexically canonical view" in inv.__doc__
    assert "an authored `%` escape decoding to an alphanumeric character continues the name" in inv.__doc__
    assert "Roots containing literal `%` also use an undecoded fallback" in inv.__doc__
    assert inv._public_text("/api%78", ("/api",), scrub=False) == "/api%78"
    assert inv._public_text("/api%3f", ("/api",), scrub=False) == "[LOCAL PATH]%3f"
    assert inv._public_text("/api%78/file", ("/api%78",), scrub=False) == "[LOCAL PATH]/file"


def test_fu2_01_limit_names_unresolved_filesystem_aliases():
    for limit in ("Device/volume aliases", "8.3 names", "mount aliases", "filesystem Unicode equivalence"):
        assert limit in inv.__doc__


# GetFullPathNameW observations on Windows, using synthetic names only.
_WIN_COMPONENTS = [
    ("Review.", "Review", "Review"),
    ("Review..", "Review..", "Review"),
    ("Review...", "Review...", "Review"),
    ("Review ", "Review ", "Review"),
    ("Review  ", "Review  ", "Review"),
    ("Review. ", "Review. ", "Review"),
    ("Review .", "Review ", "Review"),
    ("Review.. ", "Review.. ", "Review"),
    ("Review . ", "Review . ", "Review"),
    (". ", ". ", ""),
    (".. ", ".. ", ""),
    ("... ", "... ", ""),
    (" .", " ", ""),
    (" ..", " ..", ""),
    (".", ".", "."),
    ("..", "..", ".."),
    ("ReviewX", "ReviewX", "ReviewX"),
]


@pytest.mark.parametrize("part,intermediate,final", _WIN_COMPONENTS)
def test_fu3_01_windows_component_fixed_examples(part, intermediate, final):
    assert inv._windows_component(part, final=False) == intermediate
    assert inv._windows_component(part, final=True) == final


@pytest.mark.skipif(os.name != "nt", reason="Windows lexical API")
@pytest.mark.parametrize("part,intermediate,final", _WIN_COMPONENTS)
@pytest.mark.parametrize("is_final", [False, True])
def test_fu3_01_component_agrees_with_windows_api(part, intermediate, final, is_final):
    import ctypes
    from ctypes import wintypes
    import ntpath

    api = ctypes.WinDLL("kernel32", use_last_error=True).GetFullPathNameW
    api.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.LPWSTR, ctypes.c_void_p)
    api.restype = wintypes.DWORD
    suffix = "" if is_final else "/leaf"
    buffer = ctypes.create_unicode_buffer(32768)
    size = api("C:/synthetic/" + part + suffix, len(buffer), buffer, None)
    assert 0 < size < len(buffer)
    normalized = inv._windows_component(part, final=is_final)
    assert ntpath.normpath("C:/synthetic/" + normalized + suffix) == ntpath.normpath(buffer.value)


@pytest.mark.skipif(os.name != "nt", reason="Windows component equivalence")
@pytest.mark.parametrize("alias", [
    "C:/Review./Person Name/project",
    "file:///C:/Review%2e/Person%20Name/project",
])
def test_fu3_01_alias_masks_authored_span_in_prompt_and_stored_record(monkeypatch, alias):
    workspace = Path("C:/Review/Person Name/project")
    rationale = "Used " + alias + "/authored%20name.py"
    record = inv.Probe(id="symptom", kind="symptom", path="tests/test_symptom.py", target="calc:add",
                       rationale=rationale, quotes=["add returns the sum"])
    monkeypatch.setattr(inv, "_workspace", lambda *a: nullcontext(workspace))
    monkeypatch.setattr(inv, "_inventory", lambda *a: {})
    monkeypatch.setattr(inv, "_prepare", lambda *a: (rationale, ""))
    monkeypatch.setattr(inv, "_context", lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, "_admit", lambda *a: ([(record, "def test_probe(): pass\n")], False))
    monkeypatch.setattr(inv, "_run", lambda *a, **kw: ("passed", None))
    session = inv.ScriptedSession([])
    report = inv.investigate(SimpleNamespace(repo=Path("C:/repo")), rationale,
                             session_factory=inv.SessionFactory({"codex": lambda: session}),
                             budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    prefix = "file:///" if alias.startswith("file:") else ""
    expected = "Used " + prefix + "[LOCAL PATH]/authored%20name.py"
    assert session.requests[0].issue == expected
    assert report.results[0]["probe"]["rationale"] == expected
    assert "Person Name" not in report.model_dump_json() + session.requests[0].prompt()


@pytest.mark.parametrize("text", [
    "C:/Review../Person Name/project/file.py",
    "C:/Review /Person Name/project/file.py",
    "C:/Review. /Person Name/project/file.py",
    "C:/Review/unused/.. /Person Name/project/file.py",
    "C:/Review/Person Name/projectile/file.py",
])
def test_fu3_01_windows_distinct_names_are_kept(text):
    # B4R-D clause (a): these distinct drive roots remain after exact masking.
    assert inv._public_text(text, ("C:/Review/Person Name/project",), scrub=False) == inv.WITHHELD_FIELD


@pytest.mark.parametrize("text", ["a///app/views.py", "b////app/views.py", "a%2f%2f%2fapp/views.py"])
def test_fu3_03_relative_separator_run_is_kept(text):
    assert inv._public_text(text, ("/app",), scrub=False) == text


def _fu3_issue(monkeypatch, issue):
    monkeypatch.setattr(inv, "_workspace", lambda *a: nullcontext(Path("C:/scratch")))
    monkeypatch.setattr(inv, "_inventory", lambda *a: {})
    monkeypatch.setattr(inv, "_prepare", lambda *a: (issue, ""))
    monkeypatch.setattr(inv, "_context", lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, "_admit", lambda *a: ([], False))
    session = inv.ScriptedSession([])
    report = inv.investigate(SimpleNamespace(repo=Path("C:/repo")), issue,
                             session_factory=inv.SessionFactory({"codex": lambda: session}),
                             budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    return report, session


@pytest.mark.parametrize("issue", ["/" * 300_000, "x" * 300_000, "(/other/path) " * 20_000],
                         ids=["separator-run", "plain-control", "many-path-starts"])
def test_fu3_02_long_issue_finishes_inside_deadline(monkeypatch, issue):
    started = time.monotonic()
    report, session = _fu3_issue(monkeypatch, issue)
    assert time.monotonic() - started < 12
    assert report.stop_reason == "no new probes"
    assert len(session.requests) == 1


def test_fu3_02_deadline_checked_inside_matcher(monkeypatch):
    calls = []

    def tick(deadline):
        calls.append(deadline)
        if len(calls) == 4:
            raise ValueError("copy deadline exceeded")

    monkeypatch.setattr(inv, "_tick", tick)
    with pytest.raises(ValueError, match="copy deadline exceeded"):
        inv._public_text("/other/" * 100, ("/app",), scrub=False, deadline=12)
    assert calls == [12] * 4


def test_fu3_02_matcher_expiry_keeps_existing_deadline_result(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(inv.time, "monotonic", lambda: now[0])
    real_public_text = inv._public_text

    def public_text(value, roots=(), **kwargs):
        assert kwargs["deadline"] == 12
        now[0] = 12
        return real_public_text(value, roots, **kwargs)

    monkeypatch.setattr(inv, "_public_text", public_text)
    report, session = _fu3_issue(monkeypatch, "/other/" * 100)
    assert report.stop_reason == "wall-clock limit"
    assert report.rounds == report.runs_used == 0
    assert session.requests == []


def test_fu3_02_refusal_masking_receives_deadline(monkeypatch):
    deadlines = []

    def public_text(value, roots=(), **kwargs):
        deadlines.append(kwargs["deadline"])
        return value

    monkeypatch.setattr(inv, "_public_text", public_text)
    inv._refuse(inv.InvestigationReport(), 1, "invalid row", roots=("/app",), deadline=12)
    assert deadlines == [12, 12, 12]


def test_fu3_02_admission_passes_deadline_to_refusal(monkeypatch):
    deadlines = []

    def refuse(*args, **kwargs):
        deadlines.append(kwargs["deadline"])

    monkeypatch.setattr(inv, "_refuse", refuse)
    accepted, edited = inv._admit(SimpleNamespace(), {"old.py": "old"}, {},
                                  inv.InvestigationReport(), 1, set(), set(), ("/app",), 12)
    assert accepted == [] and edited
    assert deadlines == [12]
