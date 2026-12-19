"""Independent base and executable-digest controls for review 2."""
import hashlib
import importlib.util
import subprocess
import sys
from pathlib import Path

from g6.core.ledger import canonical
from g6.harness import behaviour_runner as runner, executable_scenario, verification_templates as templates
from tests._review_limits import test_controls as committed
from tests._review_limhon1 import test_hon1_candidates as review1


ROOT = Path(__file__).resolve().parents[2]


def load_base(tmp_path, monkeypatch, leaf):
    # LEAD NOTE 2026-12-06 (port to 0.5.0): the change now applies to the 0.4.0 tip a9f8d8cb; it is the base.
    source = subprocess.run(["git", "show", "a9f8d8cb:src/g6/harness/" + leaf + ".py"], cwd=ROOT,
                            check=True, capture_output=True, timeout=20).stdout
    path = tmp_path / (leaf + ".py")
    path.write_bytes(source)
    name = "g6.harness._limhon2_base_" + leaf
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


def test_control_all_ordinary_template_text_identities_and_compiled_bytes_equal_base(tmp_path, monkeypatch):
    current = {}
    for name, data in templates.EXAMPLES.items():
        one = templates.TemplateInstance(**data)
        current[name] = (templates.REGISTRY[name].text, templates.REGISTRY[name].text_sha256,
                         templates.instance_digest(one), templates.compile_text(templates.REGISTRY[name], data["bindings"]))
    old_runner = load_base(tmp_path, monkeypatch, "behaviour_runner")
    with monkeypatch.context() as local:
        local.setitem(sys.modules, "g6.harness.behaviour_runner", old_runner)
        old = load_base(tmp_path, local, "verification_templates")
        assert old.example_text is old_runner.example_text
        for name, data in templates.EXAMPLES.items():
            one = old.TemplateInstance(**data)
            assert current[name] == (old.REGISTRY[name].text, old.REGISTRY[name].text_sha256,
                                    old.instance_digest(one), old.compile_text(old.REGISTRY[name], data["bindings"])), name
    assert runner._PORTABLE_BOOTSTRAP == old_runner.BOOTSTRAP
    assert runner.BOOTSTRAP != old_runner.BOOTSTRAP


def test_control_completed_hon1_does_not_borrow_current_runner(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("HON-1 borrowed the changed runner's example_text")

    # The current registry is already built. A base import must get its own
    # runner from disk, even when the current runner's function is unusable.
    monkeypatch.setattr(runner, "example_text", unexpected)
    committed.test_ordinary_registry_identities_and_compiled_bytes_equal_base(tmp_path, monkeypatch)


def test_committed_review1_hon1_does_not_require_untracked_base_files(tmp_path, monkeypatch):
    # Model a clean checkout's absent untracked scratch dependency. The committed
    # acceptance node should obtain its own base rather than need review-1 files.
    monkeypatch.setattr(review1, "BASE", tmp_path / "absent-review1-scratch-base")
    review1.test_hon1_compiled_bytes_really_equal_integration_base(monkeypatch)


def test_control_runtime_program_digests_describe_runtime_bootstrap():
    scenario = executable_scenario.Scenario(canonical({
        "version": "example-scenario.v1", "setup": executable_scenario.SETUP,
        "entrypoint": ["module", "entry", "call", "entry.py"], "input": {"args": [], "kwargs": {}},
        "outcomes": {"A": {"expect": "returns", "value": 7}, "B": {"expect": "returns", "value": 8}},
    }).encode("ascii"))
    assert runner.probe_sha256() == hashlib.sha256(runner.BOOTSTRAP.encode("utf-8")).hexdigest()
    assert scenario.sha256 == hashlib.sha256(scenario.program.encode("utf-8")).hexdigest()
    assert "def _no_sourceless(self, fullname, _exit=os._exit):\n    _exit(86)" in scenario.program
    bound = runner.bindings(scenario.source("A"))
    assert bound is not None
    assert bound[1]["_program"] == scenario.program
