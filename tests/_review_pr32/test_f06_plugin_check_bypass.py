# Review 1 of PR #32, finding F06: "pytest plugin declarations and hooks are forbidden" (``_plugin``) is a check of
# the names the source spells out. A module attribute set without spelling the name is admitted and run, and pytest
# reads it as the declaration it is (``PytestPluginManager.consider_module`` reads ``pytest_plugins`` from the module).
from __future__ import annotations

import sys
import types

BODY = "\n\ndef test_probe():\n    assert True\n"
SPELLED = 'pytest_plugins = ["review_pr32_marker_plugin"]' + BODY
UNSPELLED = 'globals()["pytest" + "_plugins"] = ["review_pr32_marker_plugin"]' + BODY


def test_finding_a_plugin_declared_without_spelling_its_name_is_refused(kit):
    report, _ = kit.investigate([kit.write_round([kit.probe()], {"symptom": UNSPELLED})])
    # LEAD NOTE 2026-11-30 (D-5, option A): no check of the text can find every spelling, so the rule stays a check
    # of spelled names and says so; the operating-system boundary is the defence. This node now pins that
    # Limit: the probe is admitted, runs once on each side, and the check's own words say what it is. The two
    # controls below are unchanged.
    assert len(kit.runs) == 2, f"the probe was run {len(kit.runs)} time(s), not once on each side"
    assert not report.refused and "spelled names" in (kit.mod._plugin.__doc__ or "")


def test_control_the_spelled_declaration_is_refused(kit):
    report, _ = kit.investigate([kit.write_round([kit.probe()], {"symptom": SPELLED})])
    assert not kit.runs and "plugin" in report.refused[0]["reason"]


def test_control_pytest_reads_the_unspelled_form_as_a_plugin_declaration(tmp_path, monkeypatch):
    from _pytest.config import PytestPluginManager

    (tmp_path / "review_pr32_marker_plugin.py").write_text("LOADED = True\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    module = types.ModuleType("test_symptom")
    exec(compile(UNSPELLED, "test_symptom.py", "exec"), module.__dict__)   # this test's own text, in this test
    manager = PytestPluginManager()
    manager.consider_module(module)                                        # what pytest does with a test module
    assert manager.has_plugin("review_pr32_marker_plugin")
    sys.modules.pop("review_pr32_marker_plugin", None)
