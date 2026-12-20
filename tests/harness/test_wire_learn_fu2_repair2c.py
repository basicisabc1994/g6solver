# SPDX-License-Identifier: Apache-2.0
"""Completion step 1: exact closed-grammar reasons and mission replay authority."""
import hashlib

import pytest

from g6.workforce import api, bench, calls, coding, coding_learning as cl, repo_tests, truth

INPUT = "G6_E_INPUT_VALIDATION: A test selection must "
NODE = "tests/test_policy.py::test_accepts"
BASE = b"VALUE = 1\n"
PATCH = "VALUE = 2\n"
DENIED = "G6_E_WORKFORCE_PROBE_EXECUTION_NOT_ALLOWED"
CHANGED = "G6_E_WORKFORCE_PROBE_CONTENT_CHANGED"

# Every rejected alphabet/shape rule has its own exact reason. Reverting the
# shared gate to its generic message breaks these checks through every caller.
RULES = [
    pytest.param(None, "be text.", id="text"),
    pytest.param("", "not be empty.", id="empty"),
    pytest.param("-x", "be without a leading '-'.", id="option"),
    pytest.param("../test_policy.py::test_accepts", "stay inside the repository.", id="traversal"),
    pytest.param("tests/../test_policy.py::test_accepts", "stay inside the repository.", id="inner-traversal"),
    pytest.param("/test_policy.py::test_accepts", "stay inside the repository.", id="absolute"),
    pytest.param("C:/test_policy.py::test_accepts", "stay inside the repository.", id="drive"),
    pytest.param("C:test_policy.py::test_accepts", "stay inside the repository.", id="drive-relative"),
    pytest.param("\\\\host\\share\\test_policy.py::test_accepts", "stay inside the repository.", id="unc"),
    *[pytest.param(node, "use no alias spelling (trailing dot/space, backslash).", id=label)
      for node, label in [("tests\\test_policy.py::test_accepts", "backslash"),
                          ("tests/test_policy.py.::test_accepts", "trailing-dot"),
                          ("tests/test_policy.py ::test_accepts", "trailing-space"),
                          ("tests./test_policy.py::test_accepts", "directory-dot"),
                          ("tests /test_policy.py::test_accepts", "directory-space")]],
    pytest.param("@args", "contain no '@'.", id="argument-file"),
    pytest.param("tests/test_policy.py::@accepts", "contain no '@'.", id="node-at"),
    pytest.param("tests/*.py", "contain no glob.", id="path-glob"),
    pytest.param(NODE + "[*]", "contain no glob.", id="parameter-glob"),
    pytest.param("tests/[ab].py", "contain no glob.", id="path-bracket"),
    pytest.param(NODE + "\x00", "contain no control characters.", id="control"),
    pytest.param(NODE + " extra", "contain no whitespace.", id="whitespace"),
    pytest.param("\u2013x", "use only ASCII characters (no Unicode dashes).", id="unicode-dash"),
    pytest.param("tests/t\u00e9st.py", "use only ASCII characters (no Unicode dashes).", id="unicode-path"),
    pytest.param("policy.py:stream", "contain no stream or single-colon spelling.", id="stream"),
    pytest.param("policy.py::$DATA", "contain no stream or single-colon spelling.", id="stream-data"),
    pytest.param("tests/test_policy.py:::test_accepts", "contain no stream or single-colon spelling.", id="colon"),
    # restated (lead ruling, 0.5.1): P3/R3 allow leading dots in a path component (".hidden/" now selects), so the
    # start rule is held by components that still begin with a refused character, with or without leading dots.
    *[pytest.param(node, "use nonempty path components with optional leading dots then a letter, digit or '_', "
                  "followed only by letters, digits, '_', '.' or '-'.", id=label)
      for node, label in [("tests//test_policy.py", "empty-component"),
                          ("tests/-hidden/test_policy.py", "component-start"),
                          (".-hidden/test_policy.py", "dot-component-start"),
                          ("tests/test+policy.py", "component-character")]],
    pytest.param("tests/test_policy.py::3accepts", "use ASCII identifiers for named nodes.", id="node-name"),
    pytest.param("tests/test_policy.py::", "use ASCII identifiers for named nodes.", id="empty-node"),
    pytest.param(NODE + "[]", "use nonempty literal parameter ids containing only letters, digits, '_', '.' or '-'.",
                 id="empty-parameter"),
    pytest.param(NODE + "[a/b]", "use nonempty literal parameter ids containing only letters, digits, '_', '.' or '-'.",
                 id="parameter-character"),
    pytest.param(NODE + "[a", "use nonempty literal parameter ids containing only letters, digits, '_', '.' or '-'.",
                 id="parameter-bracket"),
]


@pytest.mark.parametrize("door", ["bench", "bench-in-place", "truth", "in-place", "collection"])
@pytest.mark.parametrize(("node", "rule"), RULES)
def test_each_grammar_rule_refuses_with_its_exact_reason_before_effects(tmp_path, monkeypatch, door, node, rule):
    repo = tmp_path / "project"
    repo.mkdir()
    original = repo / "policy.py"
    original.write_bytes(BASE)
    before = {p.relative_to(repo): p.read_bytes() for p in repo.rglob("*") if p.is_file()}

    def never(*args, **kwargs):
        pytest.fail("invalid selection reached a write, scratch folder or runner")

    monkeypatch.setattr(bench.confine, "run_folder", never)
    monkeypatch.setattr(bench.shutil, "copytree", never)
    monkeypatch.setattr(bench, "_write", never)
    monkeypatch.setattr(truth, "_run_owned", never)
    monkeypatch.setattr(repo_tests, "_bounded", never)
    expected = INPUT + rule
    if door.startswith("bench"):
        monkeypatch.setattr(bench, "_repo", never)
        monkeypatch.setattr(truth, "run_isolated", never)
        monkeypatch.setattr(repo_tests, "run", never)
        op = "run_tests_in_place" if door == "bench-in-place" else "run_tests"
        params = {"repo": "project", "tests": [node]}
        if op == "run_tests":
            params["files"] = {"policy.py": PATCH}
        got = calls._registry_invoke("workforce", op, params, venture="fixture")
        assert got["ok"] is False, got
        assert got["error"] == expected, got
    elif door == "truth":
        assert truth.run_isolated(node, repo) is False
        assert truth.LAST_RUN["started"] is False
        assert truth.LAST_RUN["refused"] == expected
    else:
        with pytest.raises(repo_tests.RepoRefused) as caught:
            repo_tests._run(repo, [node], roots=(), timeout_s=1, network=False,
                            collect_only=door == "collection", require_isolation=door == "collection")
        assert caught.value.code == "G6_E_INPUT_VALIDATION"
        assert str(caught.value) == expected
    assert {p.relative_to(repo): p.read_bytes() for p in repo.rglob("*") if p.is_file()} == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["project"]


@pytest.mark.parametrize("node", [NODE, NODE + "[literal-1]", "tests/test_policy.py::TestPolicy::test_accepts[a.b]",
                                 "tests/test_policy.py", "pkg-1/test_policy.py::test_accepts[_-1]"])
def test_literal_node_controls_keep_the_closed_grammar(node):
    assert truth._test_selection_error(node) == ""


# restated (lead ruling, 0.5.1): P3/R3 accept a leading-dot component; "." and ".." components stay refused.
@pytest.mark.parametrize("node", [".hidden/test_policy.py::test_accepts", "tests/.moved/test_policy.py",
                                 ".g6_harness/test_replay_0123abcd.py"])
def test_leading_dot_components_keep_the_closed_grammar(node):
    assert truth._test_selection_error(node) == ""


def _digest(data):
    return hashlib.sha256(b"policy.py\0" + data + b"\0").hexdigest()


@pytest.fixture
def replay_world(tmp_path, monkeypatch):
    wf = api.bind(db_dir=tmp_path / "workforce")
    root = api.repository_dir(wf) / "frozen"
    root.mkdir(parents=True)
    (root / "policy.py").write_bytes(BASE)
    standard = {"repository": "project", "snapshot": "frozen", "baseline_revision": "a" * 40,
                "baseline_digest": _digest(BASE), "mission_id": "mission-one"}

    def grant(data, mission_id=None):
        # Real grant recorder; the capture is synthetic fixture code, never run.
        terms = {"repository": "project", "revision": standard["baseline_revision"],
                 "digest": _digest(data), "_tree": (("policy.py", data),), "lines": ["fixture grant"]}
        if mission_id is not None:
            terms["mission_id"] = mission_id
        coding.allow_execution(wf, terms, reason="fixture approval", decided_by="Fixture person",
                               principal={"kind": "human"})

    def never(*args, **kwargs):
        pytest.fail("refused replay reached materialization, scratch or execution")

    def guard():
        # Grant setup itself probes materialization; fence effects only once
        # those legitimate approval writes have completed.
        monkeypatch.setattr(cl.tempfile, "TemporaryDirectory", never)
        monkeypatch.setattr(bench, "_materialize", never)
        monkeypatch.setattr(cl.patch_checks, "_observe", never)

    return wf, standard, root, grant, guard


@pytest.mark.parametrize("grant_kind", ["none", "baseline", "unscoped-patch", "other-mission"])
def test_no_mission_patch_grant_has_its_own_reason(replay_world, grant_kind):
    wf, standard, root, grant, guard = replay_world
    if grant_kind == "baseline":
        grant(BASE)
    elif grant_kind == "unscoped-patch":
        grant(PATCH.encode())
    elif grant_kind == "other-mission":
        grant(PATCH.encode(), "mission-two")
    guard()
    before = wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)
    result = cl._replay(wf, standard, {}, {"policy.py": PATCH})
    assert result == {"executed": False, "value": None, "execution_id": "",
                      "reason": DENIED + ": No approval for this mission's patch (mission mission-one); nothing ran."}
    assert wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED) == before
    assert (root / "policy.py").read_bytes() == BASE


@pytest.mark.parametrize("baseline_allowed", [False, True])
def test_mission_grant_with_different_bytes_still_reports_content_changed(replay_world, baseline_allowed):
    wf, standard, root, grant, guard = replay_world
    if baseline_allowed:
        grant(BASE)
    grant(PATCH.encode(), "mission-one")
    guard()
    before = wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)
    result = cl._replay(wf, standard, {}, {"policy.py": "VALUE = 3\n"})
    assert result == {"executed": False, "value": None, "execution_id": "",
                      "reason": CHANGED + ": The captured replay content differs from the approved digest; nothing ran."}
    assert wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED) == before
    assert (root / "policy.py").read_bytes() == BASE
