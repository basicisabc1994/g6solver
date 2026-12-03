"""Review 1 (second half) of W1a: signal_admission.record against the real typed record store, for every load result.

B3 fails on 580695eb; the rest pass. (F6, the empty patch digest, is the first reviewer's and is not repeated.)"""
import hashlib
import json
import math

import pytest

A, B, C, D = "a" * 64, "b" * 64, "c" * 64, "d" * 64
PATCH = "e" * 64
ZERO = hashlib.sha256(b"").hexdigest()
Z = 1.959963984540054
HOST = dict(signal="variant", class_id=A, candidate_sha256=B, family="codex", policy_sha256=C, dataset_sha256=D)
WRITER_FIELDS = {"w_version", "session_id", "seq", "phase", "invocation_id", "elapsed_ms"}
PERSON = "PERSON-TEXT-9731"


def sha(body):
    return hashlib.sha256(body).hexdigest()


def wilson(k, n):
    p = k / n
    return min(1.0, (p + Z * Z / (2 * n) + Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n))) / (1 + Z * Z / n))


def expected(**changes):
    from g6.harness.signal_admission import Expected
    return Expected(**{**HOST, **changes})


def row(n=100, k=0, **changes):
    value = dict(HOST, n_correct=n, false_declines=k, observed_rate=k / n if n else 0.0,
                 wilson_upper=wilson(k, n) if n else 1.0)
    value.update(changes)
    return value


def envelope(*rows):
    return dict(version=1, classes=list(rows))


def raw_lines(boundary):
    """Every byte the record holds, as text."""
    root = boundary.record.root
    return "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in root.rglob("*") if p.is_file())


def stored(boundary, typed_events):
    events = [e for e in typed_events(boundary) if e.kind == "signal_calibration"]
    return sorted(events, key=lambda e: e.data["seq"])


@pytest.fixture
def results(tmp_path):
    """One real load for each reason the contract names, plus the positive side and a load with no host binding."""
    from g6.harness.signal_admission import load
    folder = tmp_path / "calibrations"
    folder.mkdir()

    def run(name, value, bound="host"):
        path = folder / (name + ".json")
        if value is not None:
            path.write_bytes(json.dumps(value).encode())
        return load(path, expected=expected() if bound == "host" else bound)
    positive = envelope(row(signal="symptom_positive", n_defective=200, false_supports=1))
    return {
        "pass": run("pass", envelope(row())),
        "missing": run("missing", None),
        "low_sample": run("low_sample", envelope(row(n=0))),
        "bound": run("bound", envelope(row(n=10))),
        "version": run("version", [row()]),
        "provenance": run("provenance", envelope(row(family="claude"))),
        "provenance (stored number)": run("stored", envelope(row(n=1000, k=10, observed_rate=0.02))),
        "pass (positive)": run("positive", positive, bound=expected(signal="symptom_positive")),
        "bound (positive)": run("positive-bound", envelope(row(signal="symptom_positive", n_defective=20,
                                                               false_supports=0)),
                                bound=expected(signal="symptom_positive")),
        "provenance (no binding)": run("unbound", envelope(row()), bound=None),
        "missing (no binding)": run("unbound-missing", None, bound=None),
    }


def test_control_the_fixture_holds_every_reason(results):
    assert {r.reason for r in results.values()} == {"pass", "missing", "low_sample", "bound", "version", "provenance"}
    assert [name for name, r in results.items() if r.admitted] == ["pass", "pass (positive)"]


def test_every_load_result_is_written_once_bound_to_the_patch_with_the_results_own_fields(results, boundary,
                                                                                         typed_events):
    from g6.harness import signal_admission
    written = [signal_admission.record(boundary, result, artifact_sha256=PATCH) for result in results.values()]
    assert [w.status for w in written] == ["written"] * len(results)
    events = stored(boundary, typed_events)
    assert len(events) == len(results)
    for (name, result), event, receipt in zip(results.items(), events, written):
        want = {key: value for key, value in vars(result).items() if value is not None}
        want.update(bound_rate=0.05, bound_upper=0.10)
        got = {key: value for key, value in event.data.items() if key not in WRITER_FIELDS}
        assert got == want, name
        assert event.artifact_sha256 == PATCH and event.event_id == receipt.event_id, name
        assert event.data["admitted"] is (result.reason == "pass"), name
        assert ("observed_rate" in got) == ("wilson_upper" in got) == (result.observed_rate is not None), name
        assert ("n_defective" in got) == ("false_supports" in got) == (result.n_defective is not None), name
    by_name = dict(zip(results, events))
    assert by_name["missing"].data["calibration_sha256"] == ZERO
    assert by_name["provenance (no binding)"].data["class_id"] == ZERO
    assert (by_name["provenance (no binding)"].data["signal"], by_name["provenance (no binding)"].data["family"]) == (
        "variant", "unknown")
    assert by_name["bound"].data["wilson_upper"] == pytest.approx(wilson(0, 10), abs=1e-15)
    assert (by_name["pass (positive)"].data["n_defective"], by_name["pass (positive)"].data["false_supports"]) == (200, 1)
    assert by_name["provenance (stored number)"].data["observed_rate"] == 0.01     # recomputed, not the stored 0.02


def test_recording_one_result_twice_writes_two_events(results, boundary, typed_events):
    from g6.harness import signal_admission
    first = signal_admission.record(boundary, results["pass"], artifact_sha256=PATCH)
    second = signal_admission.record(boundary, results["pass"], artifact_sha256=PATCH)
    assert (first.status, second.status) == ("written", "written") and first.event_id != second.event_id
    assert len(stored(boundary, typed_events)) == 2


@pytest.mark.parametrize("digest", ["E" * 64, "e" * 63, "e" * 65, "e" * 64 + "\n", " " + "e" * 63, "g" * 64, None, 5,
                                    b"e" * 64, ["e" * 64], "sha256:" + "e" * 57])
@pytest.mark.parametrize("which", ["pass", "bound", "missing", "provenance"])
def test_a_malformed_or_absent_patch_digest_writes_nothing(results, boundary, typed_events, digest, which):
    from g6.harness import signal_admission
    result = signal_admission.record(boundary, results[which], artifact_sha256=digest)
    assert result.status == "missing"
    assert typed_events(boundary) == []


def test_the_patch_digest_cannot_be_left_out_of_the_call(results, boundary, typed_events):
    from g6.harness import signal_admission
    with pytest.raises(TypeError):
        signal_admission.record(boundary, results["pass"])
    assert typed_events(boundary) == []


def test_no_content_path_or_persons_text_reaches_a_stored_event(tmp_path, boundary, typed_events):
    from g6.harness import signal_admission
    folder = tmp_path / f"{PERSON} folder"
    folder.mkdir()
    admitted_path = folder / f"shipped-{PERSON}.json"
    admitted_path.write_bytes(json.dumps(dict(version=1, note=f"{PERSON} wrote this", classes=[
        row(note=PERSON, reviewer=f"{PERSON}@example.invalid"), row(class_id="f" * 64, family=PERSON)])).encode())
    refused_path = folder / f"refused-{PERSON}.json"
    refused_path.write_bytes(json.dumps(envelope(row(family=PERSON, signal=PERSON, candidate_sha256=PERSON,
                                                     policy_sha256=str(folder), dataset_sha256=PERSON))).encode())
    broken_path = folder / f"broken-{PERSON}.json"
    broken_path.write_bytes(f'{{"version":1,"classes":[{{"class_id":"{PERSON}"'.encode())
    loads = [signal_admission.load(path, expected=expected()) for path in (admitted_path, refused_path, broken_path)]
    loads.append(signal_admission.load(folder / f"absent-{PERSON}.json", expected=expected()))
    loads.append(signal_admission.load(refused_path))
    assert [(r.admitted, r.reason) for r in loads] == [(True, "pass"), (False, "provenance"), (False, "provenance"),
                                                       (False, "missing"), (False, "provenance")]
    for result in loads:
        assert PERSON not in repr(result) and str(tmp_path) not in repr(result)
    statuses = [signal_admission.record(boundary, result, artifact_sha256=PATCH).status for result in loads]
    assert statuses == ["written"] * 5
    text = raw_lines(boundary)
    assert len(stored(boundary, typed_events)) == 5
    for needle in (PERSON, PERSON.lower(), str(folder), folder.name, "shipped-", "refused-", "broken-", "absent-",
                   "example.invalid", str(tmp_path), str(tmp_path).replace("\\", "\\\\"), tmp_path.name):
        assert needle not in text, needle
    allowed = set(vars(loads[0])) | {"bound_rate", "bound_upper"} | WRITER_FIELDS
    assert all(set(event.data) <= allowed for event in stored(boundary, typed_events))


# ------------------------------------------------------------------------------------------------------------------
# B3. record() takes whatever Admission it is handed. One that no load can return (admitted with a refusal reason, or
# refused with reason pass) is stored as a well-formed signal_calibration: an event that says admitted=true for a
# calibration nobody read (calibration_sha256 = SHA256 of nothing). A reader of events alone counts it as admitted.
# And a value that is no Admission lets a TypeError out of a writer whose contract is "missing, never an exception".
# ------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("admitted,reason", [(True, "provenance"), (True, "missing"), (True, "bound"),
                                             (True, "low_sample"), (True, "version"), (False, "pass")])
def test_b3a_an_admission_no_load_can_return_is_not_stored_as_a_valid_event(boundary, typed_events, admitted, reason):
    from g6.harness import signal_admission
    result = signal_admission.record(boundary, signal_admission.Admission(admitted, reason), artifact_sha256=PATCH)
    kept = [(e.data["admitted"], e.data["reason"], e.data["calibration_sha256"] == ZERO)
            for e in stored(boundary, typed_events)]
    assert (result.status, kept) == ("missing", []), (result.status, kept)


def test_b3b_a_value_that_is_no_admission_gives_the_writers_missing_result(boundary, typed_events):
    from g6.harness import signal_admission
    result = signal_admission.record(boundary, None, artifact_sha256=PATCH)        # observed: TypeError from vars()
    assert result.status == "missing" and typed_events(boundary) == []


def test_b3_control_values_outside_the_registry_are_already_refused(boundary, typed_events):
    from dataclasses import replace
    from g6.harness import signal_admission
    good = signal_admission.Admission(False, "provenance")
    for odd in (replace(good, reason="cap"), replace(good, signal="structural"), replace(good, family="openai"),
                replace(good, class_id="A" * 64), replace(good, n_correct=-1), replace(good, n_correct=True),
                replace(good, observed_rate=float("nan")), replace(good, observed_rate=1.5),
                replace(good, wilson_upper=1), replace(good, false_declines=2**53), replace(good, admitted=1)):
        result = signal_admission.record(boundary, odd, artifact_sha256=PATCH)
        assert (result.status, result.missing) == ("missing", ("field_type",)), odd
    assert typed_events(boundary) == []
    assert signal_admission.record(boundary, good, artifact_sha256=PATCH).status == "written"
