# Review 1 of PR #32, finding F16: the change adds a third place that starts a host program and a new place that notes a
# model call, and two existing tests pin both lists from the code:
#   tests/metaharness/test_send_record.py::test_every_place_a_request_can_leave_reaches_the_one_admission
#       ("the start of a host program, which only two places in G6 make, each behind a step the watched callers take over")
#   tests/metaharness/test_send_record.py::test_every_way_a_send_is_known_and_every_sender_the_loop_accepts_names_what_it_sent
#       ("A new place that notes, or a sender the loop accepts that is not known by what it sent, fails here.")
# This review may not run that file, so the two scans are repeated here as that file writes them (its lines 472-489 and
# 1556-1562), against the lists it pins (lines 488-489 and 1508-1524). The commit under review is marked [skip ci].
from __future__ import annotations

import ast
from pathlib import Path

import g6

PINNED_STARTS = {("core/host_models.py", "complete"), ("harness/completion_loop.py", "_launch"),
                 ("self_maintenance/usage.py", "_complete_host"), ("self_maintenance/usage.py", "_launch")}
PINNED_NOTES = {
    ("core/llm.py", "_start_model_call"), ("core/llm.py", "FakeLLM.complete"), ("core/llm.py", "OllamaCaller._chat"),
    ("core/llm.py", "OpenAICompatibleCaller._chat"), ("core/llm.py", "AnthropicCaller._create"),
    ("core/host_models.py", "_HostCaller.complete"), ("self_maintenance/usage.py", "_note_launch"),
    ("harness/completion_loop.py", "ToolSession._launch"), ("grounding/judges/nli.py", "LocalNLICaller.complete"),
    ("agents/agent_claude/adapter.py", "ClaudeCodeRuntime.run"), ("agents/agent_codex/adapter.py", "CodexRuntime.run"),
    ("core/consent_callers.py", "sdk_send"),
}
NEW = "harness/investigator.py"


def _nodes(tree):
    found = []

    def walk(node, where):
        for child in ast.iter_child_nodes(node):
            inner = f"{where}.{child.name}" if where and isinstance(child, ast.FunctionDef | ast.ClassDef) else (
                child.name if isinstance(child, ast.FunctionDef | ast.ClassDef) else where)
            found.append((inner, child))
            walk(child, inner)

    walk(tree, "")
    return found


def scan(skip: tuple[str, ...] = ()):
    source, starts, noting = Path(g6.__file__).resolve().parent, set(), set()
    for path in source.rglob("*.py"):
        where = path.relative_to(source).as_posix()
        if where in skip:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            for call in ast.walk(node):
                if isinstance(call, ast.Call):
                    text = ast.unparse(call.func)
                    if text == "host_models._run" or (text == "_run" and where == "core/host_models.py"):
                        starts.add((where, node.name))
        for qualified, node in _nodes(tree):
            if isinstance(node, ast.Call) and ast.unparse(node.func).rsplit(".", 1)[-1] in ("note_model_call",
                                                                                             "_start_model_call"):
                noting.add((where, qualified))
    return starts, noting


def test_finding_no_new_place_starts_a_host_program_outside_the_watched_steps():
    starts, _ = scan()
    assert starts == PINNED_STARTS, sorted(starts - PINNED_STARTS)


def test_finding_every_place_that_notes_a_model_call_is_one_the_send_record_lists():
    _, noting = scan()
    assert noting == PINNED_NOTES, sorted(noting - PINNED_NOTES)


def test_control_without_the_new_module_both_scans_give_exactly_the_pinned_lists():
    starts, noting = scan(skip=(NEW,))
    assert starts == PINNED_STARTS and noting == PINNED_NOTES


# --- the two inventories of who reads a run report (the same class as F04: the investigator reads it by its own rule) ---
#   tests/harness/test_runner_report_schema.py::test_every_report_consumer_uses_the_producer_validated_form_only
#       ("A new consumer fails this inventory until it goes through the producer's reader.")
#   tests/efu4/test_nothing_established_inventory.py::test_every_reader_of_a_report_s_decision_or_state_is_classified
# Their scans are repeated as written there (lines 461-479 and 288-315); their pinned tables are read from those files.

TESTS = Path(__file__).resolve().parents[1]
PHASE_FIELDS = {"test_outcomes", "failed_ids", "setup_errors", "collected_ids", "omitted_ids", "rootdir"}
VALIDATED_FIELDS = {"phases", "nodes", "failed", "omitted", "full", "wire", "collection_errors", "collection_errors_for",
                    "outcome", "body_result", "loading_known", "withheld", "of"}
DECISIONS = {"read_report", "established", "shadowed", "loaded_from", "body_result", "read_phases", "_verdicts",
             "_observed", "reading"}
STATE_FIELDS = {"degraded", "completed", "changed", "collection_stopped", "loaded_outside", "loaded_complete",
                "python_sources", "omitted_ids", "deselected"}


def pinned(test_file: str, name: str):
    tree = ast.parse((TESTS / test_file).read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == name)
    return ast.literal_eval(node.value)


def report_consumers(skip: tuple[str, ...] = ()):
    src, found = Path(g6.__file__).parent, {}
    for path in src.rglob("*.py"):
        if path.relative_to(src).as_posix() in skip:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            reads = [n for n in ast.walk(function)
                     if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get"
                         and n.args and isinstance(n.args[0], ast.Constant) and n.args[0].value in PHASE_FIELDS)
                     or (isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant)
                         and n.slice.value in PHASE_FIELDS)
                     or (isinstance(n, ast.Attribute) and n.attr in VALIDATED_FIELDS
                         and (ast.unparse(n.value) in ("report", "base_report", "patch_report", "said")
                              or (isinstance(n.value, ast.Call) and ast.unparse(n.value.func) in (
                                  "read_report", "repo_tests.read_report", "rt.read_report"))))]
            if reads:
                found.setdefault(path.relative_to(src).as_posix(), set()).add(function.name)
    return found


def decision_readers(skip: tuple[str, ...] = ()):
    root, found = Path(g6.__file__).parent, {}
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root).as_posix()
        if relative in skip:
            continue

        def visit(node, scope=""):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                scope = node.name
            if isinstance(node, ast.Call):
                called = node.func
                name = called.attr if isinstance(called, ast.Attribute) else getattr(called, "id", "")
                if name in DECISIONS:
                    found.setdefault((relative, scope), set()).add(name)
                if (name == "get" and node.args and isinstance(node.args[0], ast.Constant)
                        and node.args[0].value in STATE_FIELDS):
                    found.setdefault((relative, scope), set()).add("field:" + node.args[0].value)
            if (isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load)
                    and isinstance(node.slice, ast.Constant) and node.slice.value in STATE_FIELDS):
                found.setdefault((relative, scope), set()).add("field:" + node.slice.value)
            for child in ast.iter_child_nodes(node):
                visit(child, scope)

        source = path.read_text(encoding="utf-8")
        if "repo_tests" in source or relative == "workforce/repo_tests.py":
            visit(ast.parse(source))
    return found


def test_finding_every_function_that_reads_a_run_report_s_per_test_fields_is_a_listed_consumer():
    consumers = pinned("harness/test_runner_report_schema.py", "CONSUMERS")
    found = report_consumers()
    assert found == consumers, {rel: names - consumers.get(rel, set()) for rel, names in found.items()
                                if names - consumers.get(rel, set())}


def test_finding_every_caller_of_a_report_decision_is_classified():
    classified = set(pinned("efu4/test_nothing_established_inventory.py", "CLASSIFIED"))
    found = set(decision_readers())
    assert found == classified, sorted(found ^ classified)


# --- the consent inventories of provider classes and entries ------------------------------------------------------------
#   tests/core/test_consent_inventory.py::test_every_g6_caller_and_wrapper_has_an_explicit_classification
#   tests/core/test_consent_inventory.py::test_every_unbound_provider_entry_has_consent_check
# Their two scan functions are long, so they are loaded from that file by path and called here (no test of it is run):
# its module level holds constants and definitions only.

def consent_inventory():
    import importlib.util

    spec = importlib.util.spec_from_file_location("review_pr32_consent_inventory", TESTS / "core/test_consent_inventory.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_finding_every_caller_class_has_an_explicit_classification():
    from g6.core.consent_callers import CALLER_KINDS

    found = consent_inventory().caller_classes()
    assert not found - CALLER_KINDS.keys(), sorted(found - CALLER_KINDS.keys())


def test_finding_no_provider_entry_is_outside_the_consent_inventory_s_rule():
    gaps = [row[:3] for row in consent_inventory().inventory() if not row[3]]
    assert not gaps, gaps


def test_control_the_new_module_is_the_only_thing_either_consent_inventory_finds():
    from g6.core.consent_callers import CALLER_KINDS

    inventory = consent_inventory()
    assert inventory.caller_classes() - CALLER_KINDS.keys() <= {"g6.harness.investigator.CodexSession"}
    rows = inventory.inventory()
    assert rows and all(row[3] or row[0].endswith("harness/investigator.py") for row in rows)
    assert not any(row[4] for row in rows)


def test_control_without_the_new_module_both_report_inventories_match_their_tables():
    assert report_consumers(skip=(NEW,)) == pinned("harness/test_runner_report_schema.py", "CONSUMERS")
    # LEAD NOTE 2026-11-30 (R-F16): the repaired module reads a run through the codebase's reading and has its
    # own row in that table, so a scan without the module equals the table less the module's rows. The line
    # above and the finding tests are unchanged.
    classified = pinned("efu4/test_nothing_established_inventory.py", "CLASSIFIED")
    assert set(decision_readers(skip=(NEW,))) == {key for key in classified if key[0] != NEW}
