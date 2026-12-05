"""W3 follow-up: exact display joins and anchored budget hand-offs, entirely offline.

Mutation targets: remove note masking/omission at any surface; bypass the shared
display transform or its ID/path limits; drop the absolute end at Stop entry,
round entry, wrapper traversal, or either confined execution side.
"""
from contextlib import contextmanager, nullcontext
import copy
import json
from types import SimpleNamespace

import pytest

from g6.core import keys
from g6.harness import authority, completion_defaults as defaults, completion_loop as loop
from g6.harness import investigator as inv, patch_report, verification_search as vs
from tests.harness.test_investigator import world as _world, probe, write_round

world = _world


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(keys, "read", lambda: {})


def result(ident="rule", path="tests/test_rule.py", *, verified=True):
    return inv.ProbeResult(probe=inv.Probe.model_validate(probe(ident) | {"path": path}),
        quotes_verified=verified, base="failed", patch="passed",
        receipts=inv.Receipts(base="b", patch="p"), written_by="investigator", round=1).model_dump(mode="json")


def prefixes(report):
    token = loop._STOP_INVESTIGATION.set({"report": report})
    try:
        return [loop._reproduction_prefix(masked=mode) for mode in (False, True)]
    finally:
        loop._STOP_INVESTIGATION.reset(token)


@pytest.mark.parametrize("binding", ["unbound", "different_digests"])
@pytest.mark.parametrize("field,value", [
    ("id", "ghp_" + "a" * 24),
    ("path", "tests/two  spaces/test_rule.py"),
    ("path", "tests/" + "long/" * 24 + "test_rule.py"),
])
def test_omitted_result_notes_cannot_reenter_any_display(binding, field, value):
    unsafe = result(**{("ident" if field == "id" else "path"): value}, verified=binding != "unbound")
    safe = result("safe", "tests/test_safe.py")
    report = inv.InvestigationReport(results=[safe, unsafe], run_digests={
        "safe": {"base": "b" * 64, "patch": "c" * 64},
        unsafe["probe"]["id"]: {"base": "d" * 64, "patch": "e" * 64}})
    loop._investigation_evidence(report, "task")
    original = copy.deepcopy(report.model_dump(mode="json"))
    reason = "no binding to the stated task rule" if binding == "unbound" else "different execution digests"
    assert any(unsafe["probe"]["id"] + ": " + reason in note for note in report.not_reached)
    surfaces = prefixes(report) + ["\n".join(patch_report._investigated(original)), report.markdown()]
    for text in surfaces:
        assert value not in text
        assert unsafe["probe"]["id"] + ": " + reason not in text
        assert reason in text and "omitted" in text
    assert report.model_dump(mode="json") == original


@pytest.mark.parametrize("field", ["not_reached", "stop_reason", "family", "source", "target", "rationale", "quotes"])
def test_mask_whole_model_text_before_display_framing(field):
    secret = "-----BEGIN " "PRIVATE KEY-----\nsynthetic test payload"
    report = inv.InvestigationReport(results=[result()], sources={"tests/test_rule.py": "assert True\n"})
    if field == "not_reached":
        report.not_reached = [secret]
    elif field == "stop_reason":
        report.stop_reason = secret
    elif field == "family":
        report.families = {"investigators": [secret]}
    elif field == "source":
        report.sources["tests/test_rule.py"] = secret
    else:
        report.results[0]["probe"][field] = [secret] if field == "quotes" else secret
    original = copy.deepcopy(report.model_dump(mode="json"))
    for text in prefixes(report) + ["\n".join(patch_report._investigated(original)), report.markdown()]:
        assert "synthetic test payload" not in text
    assert report.model_dump(mode="json") == original


@pytest.mark.parametrize("field,value", [
    ("id", "two  words"), ("id", "rule\x00"), ("id", "r" * 65),
    ("path", "tests/two  spaces/test_rule.py"),
    ("path", "tests/tab\tfolder/test_rule.py"),
    ("path", "tests/" + "a" * 103 + "/test_rule.py"),
    ("path", "tests/control\x7ffolder/test_rule.py"),
])
def test_lossy_identifier_is_omitted_whole_from_all_surfaces(field, value):
    record = result()
    record["probe"][field] = value
    record["quotes_verified"] = False
    report = inv.InvestigationReport(results=[record], sources={record["probe"]["path"]: "assert True"})
    loop._investigation_evidence(report, "task")
    original = copy.deepcopy(report.model_dump(mode="json"))
    for prefix in prefixes(report):
        data = json.loads(prefix.split("\n", 2)[2])
        assert data["results"] == [] and data["sources"] == {}
        assert data["results_dropped"] == 1 and data["results_dropped_reasons"]
    text = "\n".join(patch_report._investigated(original))
    assert "Reproduce:" not in text and "1 results omitted:" in text
    assert value not in text + report.markdown()
    assert report.model_dump(mode="json") == original


def test_exact_display_limits_keep_operational_path_and_command():
    path = "tests/" + "a" * 101 + "/test_rule.py"
    assert len(path) == 120
    record = result("r" * 64, path)
    report = inv.InvestigationReport(results=[record], sources={path: "assert True"})
    for prefix in prefixes(report):
        data = json.loads(prefix.split("\n", 2)[2])
        assert data["results"] == [record] and data["sources"] == {path: "assert True"}
    assert "python -m pytest " + path in "\n".join(patch_report._investigated(report.model_dump(mode="json")))


@pytest.mark.parametrize("field,value", [("id", "ghp_" + "a" * 24),
    ("path", "tests/two  spaces/test_rule.py")])
def test_repair_reply_uses_same_whole_result_gate(field, value):
    record = result()
    record["probe"][field] = value
    assessment = {"outcome": "defect_detected", "completion": {"defects_reproduced": {
        "stated_and_repository_checks": [{"code": authority.INCOMPLETE, "provenance": "investigator",
            "reproduction": record}]}}}
    original = copy.deepcopy(assessment)
    text = defaults.repair_evidence(assessment)
    assert value not in text and "Reproduce:" not in text
    assert "1 results omitted:" in text
    assert assessment == original


@pytest.mark.parametrize("delay,expected", [(0, [10.0]), (5, [])])
def test_stop_cap_entry_gap_spends_anchored_allowance(world, monkeypatch, delay, expected):
    now, reads, requests = [4490.0], [], []
    monkeypatch.setattr(loop, "_clock", lambda: now[0])
    monkeypatch.setattr(inv.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(loop.repo_tests, "snapshot", lambda *a: {"calc.py": "same"})

    def client():
        reads.append(now[0])
        if len(reads) == 2:
            now[0] += delay
        return "anthropic:claude_code"

    def session(request):
        requests.append(request.seconds)
        now[0] += request.seconds

    monkeypatch.setattr(defaults, "_client", client)
    factory = inv.SessionFactory({"codex": lambda: inv.ScriptedSession([session])})
    monkeypatch.setattr(defaults, "investigator_factory", lambda *a: factory)
    token = loop._STOP_INVESTIGATION.set({"loop_ends": 4500.0})
    try:
        with defaults.client_scope("anthropic:claude_code", str(world.change.repo), "add returns the sum"):
            loop._ensure_investigation(world.change, "add returns the sum", caller=object())
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    assert now[0] <= 4500 and requests == expected


@pytest.mark.parametrize("delay", [20.0, 30.0])
def test_round_prompt_gap_does_not_restart_relative_timeout(tmp_path, monkeypatch, delay):
    now, calls = [100.0], []
    monkeypatch.setattr(inv.time, "monotonic", lambda: now[0])

    def prompt():
        now[0] += delay
        return "offline prompt"

    class Caller:
        timeout = 600

        def complete(self, *a):
            calls.append(self.timeout)
            now[0] += self.timeout
            return '{"probes": []}'

    caller = Caller()
    request = SimpleNamespace(prompt=prompt, repo=tmp_path, issue="rule", instruction="plan", seconds=30,
                              deadline=130.0, workspace=tmp_path)
    if delay == 30:
        with pytest.raises(inv._RoundRefused, match="time"):
            inv.CompletionSession(caller, "codex").run(request)
        assert not calls
    else:
        inv.CompletionSession(caller, "codex").run(request)
        assert calls == [10.0]
    assert now[0] <= 130 and caller.timeout == 600


def test_round_wrapper_lookup_gap_is_charged(tmp_path, monkeypatch):
    now, calls = [100.0], []
    monkeypatch.setattr(inv.time, "monotonic", lambda: now[0])

    class Caller:
        timeout = 600

        def complete(self, *a):
            calls.append(self.timeout)
            now[0] += self.timeout
            return '{"probes": []}'

    inner = Caller()

    class Wrapper:
        timeout = 600

        @property
        def inner(self):
            now[0] += 5
            return inner

        def complete(self, *a):
            return inner.complete(*a)

    outer = Wrapper()
    request = SimpleNamespace(prompt=lambda: "prompt", repo=tmp_path, issue="rule", instruction="plan", seconds=30,
                              deadline=130.0, workspace=tmp_path)
    inv.CompletionSession(outer, "codex").run(request)
    assert calls == [25.0] and now[0] == 130.0
    assert inner.timeout == outer.timeout == 600


def test_round_leaf_lookup_gap_is_charged(tmp_path, monkeypatch):
    now, calls = [100.0], []
    monkeypatch.setattr(inv.time, "monotonic", lambda: now[0])

    class Caller:
        timeout = 600

        @property
        def inner(self):
            now[0] += 5
            return None

        def complete(self, *a):
            calls.append(self.timeout)
            now[0] += self.timeout
            return '{"probes": []}'

    caller = Caller()
    request = SimpleNamespace(prompt=lambda: "prompt", repo=tmp_path, issue="rule", instruction="plan", seconds=30,
                              deadline=130.0, workspace=tmp_path)
    inv.CompletionSession(caller, "codex").run(request)
    assert calls == [25.0] and now[0] == 130.0 and caller.timeout == 600


@pytest.mark.parametrize("at_base", [False, True])
def test_expired_confined_check_never_starts_a_copy(tmp_path, monkeypatch, at_base):
    monkeypatch.setattr(vs.time, "monotonic", lambda: 121.0)
    monkeypatch.setattr(vs.repo_tests, "repository_copy", lambda *a, **kw: pytest.fail("expired copy started"))
    monkeypatch.setattr(vs.repo_tests, "run_at_base", lambda *a, **kw: pytest.fail("expired base run started"))
    report = vs._run_check(SimpleNamespace(repo=tmp_path), "tests/test_rule.py", "assert True", "tests/test_rule.py",
                           at_base=at_base, timeout_s=30, deadline=120.0)
    assert report["verdict"] == "not_run" and "time" in report["said"]


@pytest.mark.parametrize("at_base", [False, True])
@pytest.mark.parametrize("seconds,end", [(30, 120.0), (5, 115.0)])
def test_confined_copy_and_run_keep_callers_absolute_end(tmp_path, monkeypatch, at_base, seconds, end):
    now, deadlines = [110.0], []
    monkeypatch.setattr(vs.time, "monotonic", lambda: now[0])

    @contextmanager
    def workspace(*a, deadline, **kw):
        deadlines.append(deadline)
        now[0] += 3
        yield tmp_path

    def execute(*a, deadline, **kw):
        deadlines.append(deadline)
        now[0] = deadline
        return {"verdict": "not_run"}

    monkeypatch.setattr(vs.repo_tests, "repository_copy", workspace)
    monkeypatch.setattr(vs.repo_tests, "_base_revision", lambda *a, **kw: nullcontext())
    monkeypatch.setattr(vs.repo_tests, "interpreter", lambda *a: "offline")
    monkeypatch.setattr(vs.repo_tests, "_run", execute)
    monkeypatch.setattr(vs.repo_tests, "run_at_base", lambda *a, **kw: pytest.fail("relative base budget restarted"))
    change = SimpleNamespace(repo=tmp_path, base_commit="base")
    vs._run_check(change, "tests/test_rule.py", "assert True", "tests/test_rule.py", at_base=at_base,
                  timeout_s=seconds, deadline=120.0)
    assert deadlines == [end, end] and now[0] == end


@pytest.mark.parametrize("wall_s,end", [(180, 125.0), (10, 110.0)])
def test_investigation_carries_end_to_round_and_each_run(world, monkeypatch, wall_s, end):
    now, deadlines = [100.0], []
    monkeypatch.setattr(inv.time, "monotonic", lambda: now[0])
    original_run = vs._run_check

    def run(*a, **kw):
        deadlines.append(kw.get("deadline"))
        return original_run(*a, **kw)

    monkeypatch.setattr(vs, "_run_check", run)
    session = inv.ScriptedSession([write_round([probe()])])
    inv.investigate(world.change, "add returns the sum of integers.",
        session_factory=inv.SessionFactory({"codex": lambda: session}),
        budget=inv.InvestigationBudget(max_rounds=1, wall_s=wall_s, deadline=125.0))
    assert session.requests[0].deadline == end
    assert deadlines == [end, end]


@pytest.mark.parametrize("field", ["id", "path"])
@pytest.mark.parametrize("around", ["{}", "prefix{}suffix"])
def test_independent_notes_are_masked_without_probe_substring_search(field, around):
    record = result("ghp_" + "a" * 24, "tests/two  spaces/test_rule.py")
    identifier = record["probe"][field]
    report = inv.InvestigationReport(results=[record], not_reached=["Could not read " + around.format(identifier) + ": stopped."])
    original = copy.deepcopy(report.model_dump(mode="json"))
    for text in prefixes(report) + ["\n".join(patch_report._investigated(original)), report.markdown()]:
        assert "a" * 24 not in text and "omitted" in text
        assert patch_report._code_text(loop._seen(report.not_reached[0]).masked(), None) in patch_report._code_text(text, None)
    assert report.model_dump(mode="json") == original


def test_stop_run_set_carries_its_end(world, tmp_path, monkeypatch):
    folder = tmp_path / "probes"
    folder.mkdir()
    (folder / "test_rule.py").write_text("def test_rule():\n    assert True\n", encoding="utf-8")
    now, deadlines = [100.0], []
    monkeypatch.setattr(loop, "_clock", lambda: now[0])
    monkeypatch.setattr(loop.time, "monotonic", lambda: 10_000 + now[0])
    original = vs._run_check

    def run(*a, **kw):
        deadlines.append(kw.get("deadline"))
        return original(*a, **kw)

    monkeypatch.setattr(vs, "_run_check", run)
    loop.run_set(world.change, folder, at_base=True, deadline=125.0)
    assert deadlines == [10_125.0]  # The same physical end in the consumer's clock origin.
