# SPDX-License-Identifier: Apache-2.0
"""A diagnostic selection needs data, without loading the review component."""
import builtins
import copy

from g6.core import selector


def test_diagnostic_selection_needs_no_harness_import(monkeypatch):
    from g6.harness import discriminate

    expected = copy.deepcopy(discriminate.TEMPLATE)
    original_import = builtins.__import__

    def kernel_import(name, *args, **kwargs):
        if name == "g6.harness" or name.startswith("g6.harness."):
            raise AssertionError("diagnostic selection imported a component: " + name)
        return original_import(name, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(builtins, "__import__", kernel_import)
        reply = selector.select("my patch broke a test", "verify", last_outcome="defect_detected")
        call = reply["next"]["call"]
        assert call["tool"] == "g6_review_patch"
        assert call["arguments"] == {"repo": "<repo>", "task": "<task>", **expected}
        assert reply["next"]["fill"] == discriminate.FILL
        assert discriminate.SAY in reply["next"]["say"]
        call["arguments"]["proposed_checks"][0]["source"] = "filled by caller"
        again = selector.select("my patch broke a test", "verify", last_outcome="defect_detected")
        assert again["next"]["call"]["arguments"]["proposed_checks"] == expected["proposed_checks"]


def test_harness_keeps_the_kernel_templates_importable():
    from g6.core import discriminating_template
    from g6.harness import discriminate

    for name in ("REQUIREMENT", "CHECK", "TEMPLATE", "FILL", "SAY"):
        assert getattr(discriminate, name) is getattr(discriminating_template, name), name
