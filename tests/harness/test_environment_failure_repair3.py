"""Repair 3: repository hooks cannot author G6's captured observations."""
import subprocess
from types import SimpleNamespace

import pytest

from tests.harness.test_environment_failure import NODE, runtime_producer


def observe(producer, operation, when="call"):
    with pytest.raises(Exception) as failure:
        operation()
    producer.pytest_exception_interact(
        None, SimpleNamespace(excinfo=failure), SimpleNamespace(nodeid=NODE, when=when))


def test_replacement_execute_child_is_not_a_launch(monkeypatch):
    producer = runtime_producer()

    def fabricated(*args, **kwargs):
        raise FileNotFoundError(2, "repository data", "git")

    monkeypatch.setattr(subprocess.Popen, "_execute_child", fabricated)
    observe(producer, lambda: subprocess.Popen(["git", "--version"]))
    assert producer.git_errors == {}
    assert producer.environment_observations[NODE]["call"]["git_result"] == ""


def test_repository_snapshot_cannot_replace_assertion_or_launch(tmp_path):
    import json

    kind = type(runtime_producer())
    counted = tmp_path / "counted.json"
    kind.write.__globals__.update(counted=str(counted), json=json)
    producer = kind()
    producer.collected = 1
    producer.git_errors[NODE] = {"executable": "git", "result": "missing"}
    producer.environment_observations[NODE] = {"call": {"assertion": False, "git_result": "missing"}}

    def defect():
        class Renamed(AssertionError):
            pass
        raise Renamed("repository defect")

    observe(producer, defect)
    producer.environment_observations.clear()
    producer.git_errors[NODE] = {"executable": "git", "result": "missing"}
    # Even calling the class serializer cannot commit an edited public view.
    type(producer).write(producer)
    raw = json.loads(counted.read_text(encoding="utf-8"))
    assert not raw.get("git_errors")
    assert raw["environment_observations"] == {NODE: {"call": {"assertion": True, "git_result": ""}}}


def test_replaced_run_cannot_author_an_exit_observation(monkeypatch):
    producer = runtime_producer()

    def replacement(args, **kwargs):
        process = SimpleNamespace(args=args)
        assert process.args == args
        raise subprocess.CalledProcessError(128, args)

    monkeypatch.setattr(subprocess, "run", replacement)
    observe(producer, lambda: subprocess.run(["git", "init"]))
    assert not producer.git_errors


def test_public_constructor_anchor_cannot_author_a_launch(monkeypatch):
    producer = runtime_producer()

    def replacement(self, args, executable=None, shell=False):
        self._child_created = False
        raise FileNotFoundError(2, "repository data", "git")

    monkeypatch.setattr(type(producer), "_popen_init_code", replacement.__code__)
    monkeypatch.setattr(subprocess.Popen, "__init__", replacement)
    observe(producer, lambda: subprocess.Popen(["git", "--version"]))
    assert not producer.git_errors


def test_mutable_decoder_cannot_rename_a_failed_program(tmp_path, monkeypatch):
    import os

    producer = runtime_producer()
    program = str(tmp_path / "absent-other-program.exe")
    decode = os.fsdecode
    # LEAD NOTE 2026-12-03: with the decoder renaming the program to git, Windows resolves and launches a real git
    # through PATH on a host that has one; a blank PATH keeps the launch failing as intended.
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(os, "fsdecode", lambda value: "git" if value == program else decode(value))
    observe(producer, lambda: subprocess.Popen([program]))
    assert not producer.git_errors


def test_public_view_cannot_erase_a_real_launch(tmp_path, monkeypatch):
    import json

    kind = type(runtime_producer())
    counted = tmp_path / "counted.json"
    kind.write.__globals__["counted"] = str(counted)
    producer = kind()
    producer.collected = 1
    monkeypatch.setenv("PATH", "")
    observe(producer, lambda: subprocess.Popen(["git", "--version"], env={"PATH": ""}))
    producer.environment_observations.clear()
    producer.git_errors.clear()
    producer.write()
    raw = json.loads(counted.read_text(encoding="utf-8"))
    assert raw["git_errors"][NODE]["result"] == "missing"
    assert raw["environment_observations"][NODE]["call"] == {"assertion": False, "git_result": "missing"}
