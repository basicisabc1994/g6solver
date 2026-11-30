# SPDX-License-Identifier: Apache-2.0
import io
import json
import math
import os
from pathlib import Path

import pytest


def expected():
    from g6.harness.signal_admission import Expected
    return Expected("variant", "a"*64, "b"*64, "codex", "c"*64, "d"*64)


def row(**changes):
    n, k = changes.get("n_correct", 100), changes.get("false_declines", 0)
    z = 1.959963984540054
    p = k/n if n else 0
    upper = (p+z*z/(2*n)+z*math.sqrt(max(0, p*(1-p)/n+z*z/(4*n*n))))/(1+z*z/n) if n else 1
    value = dict(signal="variant", class_id="a"*64, candidate_sha256="b"*64, family="codex",
                 policy_sha256="c"*64, dataset_sha256="d"*64, n_correct=n, false_declines=k,
                 observed_rate=p, wilson_upper=upper)
    value.update(changes)
    return value


def read_synthetic(monkeypatch, value, *, binding=True):
    from g6.harness import signal_admission as module
    encoded = json.dumps(value).encode()
    monkeypatch.setattr(module, "contained", lambda root, path, **kw: path)
    monkeypatch.setattr(Path, "exists", lambda p: True)
    monkeypatch.setattr(module, "plain_file", lambda p: None)
    monkeypatch.setattr(Path, "open", lambda *a, **kw: io.BytesIO(encoded))
    return module.load(Path("synthetic.json"), expected=expected() if binding else None)


@pytest.mark.parametrize("changes,reason", [
    ({"observed_rate": .04}, "provenance"),
    ({"n_correct": 10}, "bound"),
    ({"family": "claude"}, "provenance"),
    ({"dataset_sha256": "e"*64}, "provenance"),
    ({"candidate_sha256": "e"*64}, "provenance"),
    ({"policy_sha256": "e"*64}, "provenance"),
    ({"false_declines": True}, "provenance"),
    ({"n_correct": 0}, "low_sample"),
    ({"false_declines": 101}, "provenance"),
    ({"wilson_upper": .01}, "provenance"),
    ({"false_declines": 6}, "bound"),
])
def test_invalid_calibrations_rejected(monkeypatch, changes, reason):
    result = read_synthetic(monkeypatch, dict(version=1, classes=[row(**changes)]))
    assert not result.admitted and result.reason == reason


def test_valid_counts_admitted_and_recomputed(monkeypatch):
    result = read_synthetic(monkeypatch, dict(version=1, classes=[row()]))
    assert result.admitted and result.reason == "pass"
    assert result.observed_rate == 0.0
    assert result.wilson_upper == pytest.approx(.03699349820698568)


def test_no_independent_host_binding_never_admits(monkeypatch):
    result = read_synthetic(monkeypatch, dict(version=1, classes=[row()]), binding=False)
    assert not result.admitted and result.reason == "provenance"


def test_legacy_list_is_readable_but_not_a_trusted_versioned_admission(monkeypatch):
    result = read_synthetic(monkeypatch, [row()])
    assert not result.admitted and result.reason == "version"


@pytest.mark.parametrize("value", [dict(version=2, classes=[row()]), {}, [], {"version": True, "classes": [row()]}])
def test_version_and_empty_artifacts_rejected(monkeypatch, value):
    assert not read_synthetic(monkeypatch, value).admitted


def test_positive_requires_false_support_denominator(monkeypatch):
    from g6.harness import signal_admission as module
    bind = expected()
    from dataclasses import replace
    bind = replace(bind, signal="symptom_positive")
    value = row(signal="symptom_positive")
    monkeypatch.setattr(module, "contained", lambda root, path, **kw: path)
    monkeypatch.setattr(Path, "exists", lambda p: True)
    monkeypatch.setattr(module, "plain_file", lambda p: None)
    def run():
        monkeypatch.setattr(Path, "open", lambda *a, **kw: io.BytesIO(json.dumps(dict(version=1, classes=[value])).encode()))
        return module.load("synthetic.json", expected=bind)
    assert run().reason == "low_sample"
    value.update(n_defective=100, false_supports=0)
    assert run().admitted
    value.update(false_supports=10)
    assert not run().admitted and run().reason == "bound"


def test_guarded_decoder_does_not_accept_duplicate_keys_or_nan(monkeypatch):
    from g6.harness import signal_admission as module
    monkeypatch.setattr(module, "contained", lambda root, path, **kw: path)
    monkeypatch.setattr(Path, "exists", lambda p: True)
    monkeypatch.setattr(module, "plain_file", lambda p: None)
    for encoded in (b'{"version":1,"version":1,"classes":[]}', b'{"version":NaN}', b'['*2000):
        monkeypatch.setattr(Path, "open", lambda *a, **kw: io.BytesIO(encoded))
        result = module.load("synthetic.json", expected=expected())
        assert not result.admitted and result.reason == "provenance"


def test_rejected_and_missing_record_one_closed_event(monkeypatch):
    from g6.harness import signal_admission as module
    from g6.harness.workflow import typed_schema, typed_writer
    from g6.harness.workflow_boundary import EventBoundary
    rejected = read_synthetic(monkeypatch, dict(version=1, classes=[row(family="claude")]))
    def missing(*a, **kw):
        raise FileNotFoundError
    monkeypatch.setattr(Path, "open", missing)
    missing_result = module.load("missing.json", expected=expected())
    assert missing_result.reason == "missing"
    calls = []
    monkeypatch.setattr(typed_writer, "append_typed", lambda *a, **kw: calls.append((a, kw)))
    for result in (rejected, missing_result):
        module.record(EventBoundary(None, "a"*64, "b"*32, "c"*64, "repair"), result,
                      artifact_sha256="e"*64)
    assert len(calls) == 2
    for args, kw in calls:
        data = kw["data"]
        assert args[-1] == "signal_calibration" and not data["admitted"]
        assert (data["bound_rate"], data["bound_upper"]) == (.05, .10)
        assert not typed_schema.validate("signal_calibration", dict(data, w_version=1, session_id="c"*64,
                                                                  seq=0, phase="repair"))


def test_workflow_off_keeps_admission_result(monkeypatch):
    from g6.harness import signal_admission as module
    from g6.harness.workflow_boundary import EventBoundary
    admission = read_synthetic(monkeypatch, dict(version=1, classes=[row()]))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    assert admission.admitted
    assert module.record(EventBoundary(None, "a"*64, "b"*32, "c"*64, "unknown"), admission,
                         artifact_sha256="e"*64).status == "off"


@pytest.mark.parametrize("k,n,upper", [(0, 0, 1.), (100, 100, 1.), (1, 1, 1.),
                                      (50, 100, .5961684696340044), (0, 35, .098900992324404)])
def test_two_sided_wilson_upper_boundary_values(k, n, upper):
    from g6.harness.signal_admission import _wilson_upper
    assert _wilson_upper(k, n) == pytest.approx(upper)


def test_invalid_expected_binding_is_a_rejected_result(monkeypatch):
    from dataclasses import replace
    from g6.harness import signal_admission as module
    result = module.load("unused.json", expected=replace(expected(), signal=[]))
    assert not result.admitted and result.reason == "provenance"


def test_network_path_refused_before_file_access(monkeypatch):
    from g6.harness import signal_admission as module
    def unexpected(*a, **kw):
        pytest.fail("network or device path reached the file reader")
    monkeypatch.setattr(module, "plain_file", unexpected)
    paths = ["//server/share/calibration.json"]
    if os.name == "nt":
        paths.append("\\\\.\\pipe\\calibration")
    for path in paths:
        assert module.load(path, expected=expected()).reason == "provenance"


def test_refused_path_never_followed_for_missing_classification(monkeypatch):
    from g6.core.storage import PathRefused
    from g6.harness import signal_admission as module
    def refuse(*a, **kw):
        raise PathRefused("unsafe target")
    def unexpected(*a, **kw):
        pytest.fail("refused path was followed to classify missing")
    with monkeypatch.context() as patch:
        patch.setattr(module, "contained", refuse, raising=False)
        patch.setattr(module, "plain_file", refuse)
        patch.setattr(Path, "exists", unexpected)
        result = module.load("synthetic.json", expected=expected())
    assert not result.admitted


def test_real_calibration_file_roundtrip_and_missing(tmp_path):
    from g6.core.cloud_consent import sha256
    from g6.harness.signal_admission import load
    target = tmp_path / "calibration.json"
    encoded = json.dumps(dict(version=1, classes=[row()])).encode()
    target.write_bytes(encoded)
    admission = load(target, expected=expected())
    assert admission.admitted and admission.calibration_sha256 == sha256(encoded)
    target.unlink()
    assert load(target, expected=expected()).reason == "missing"
