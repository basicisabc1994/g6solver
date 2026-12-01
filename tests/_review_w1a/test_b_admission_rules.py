"""Review 1 (second half) of W1a: signal_admission's rules, each through a real file.

B2 fails on 580695eb; the rest pass. Expected verdicts come from my own computation (exact integer arithmetic for
the rate, 60-digit decimals for the Wilson endpoint), never from the module under review. No count here is large
enough to cost memory: core/binomial.py is only ever asked about n <= 60."""
import hashlib
import json
import math
from decimal import Decimal, localcontext

import pytest

A, B, C, D, F = "a" * 64, "b" * 64, "c" * 64, "d" * 64, "f" * 64
ZERO = hashlib.sha256(b"").hexdigest()
Z = 1.959963984540054
FIELDS = ("signal", "class_id", "candidate_sha256", "family", "policy_sha256", "dataset_sha256")
HOST = dict(signal="variant", class_id=A, candidate_sha256=B, family="codex", policy_sha256=C, dataset_sha256=D)
OTHER = dict(signal="sibling", class_id=F, candidate_sha256=F, family="claude", policy_sha256=F, dataset_sha256=F)
DROP = object()


def sha(body):
    return hashlib.sha256(body).hexdigest()


def wilson(k, n):
    """My own float form of the two-sided Wilson 95% upper endpoint."""
    p = k / n
    centre = p + Z * Z / (2 * n)
    spread = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n))
    return min(1.0, (centre + spread) / (1 + Z * Z / n))


def exact_wilson(k, n):
    """The same endpoint in 60-digit decimal arithmetic, from the formula:
    (p + z^2/2n + z*sqrt(p(1-p)/n + z^2/4n^2)) / (1 + z^2/n)."""
    with localcontext() as context:
        context.prec = 60
        z, k, n = Decimal("1.959963984540054"), Decimal(k), Decimal(n)
        p = k / n
        value = (p + z * z / (2 * n) + z * (p * (1 - p) / n + z * z / (4 * n * n)).sqrt()) / (1 + z * z / n)
        return min(Decimal(1), value)


def want(k, n):
    """The contract's verdict for one side, by my arithmetic: rate <= 0.05 and upper <= 0.10."""
    if n == 0:
        return "low_sample"
    return "pass" if 20 * k <= n and exact_wilson(k, n) <= Decimal("0.1") else "bound"


def expected(**changes):
    from g6.harness.signal_admission import Expected
    return Expected(**{**HOST, **changes})


def row(n=100, k=0, **changes):
    value = dict(HOST, n_correct=n, false_declines=k, observed_rate=k / n if n else 0.0,
                 wilson_upper=wilson(k, n) if n else 1.0)
    value.update(changes)
    return {key: item for key, item in value.items() if item is not DROP}


@pytest.fixture
def judge(tmp_path):
    """Write the value as the calibration file and load it with the host's binding."""
    def run(value, bound="host", raw=None):
        from g6.harness.signal_admission import load
        path = tmp_path / "calibration.json"
        path.write_bytes(raw if raw is not None else json.dumps(value).encode("utf-8"))
        return load(path, expected=expected() if bound == "host" else bound)
    return run


def envelope(*rows):
    return dict(version=1, classes=list(rows))


def verdict(result):
    return result.admitted, result.reason


def test_control_one_good_class_admits(judge):
    assert verdict(judge(envelope(row()))) == (True, "pass")


def test_the_signal_list_is_the_registrys():
    from g6.harness import signal_admission
    from g6.harness.workflow.typed_schema import REGISTRY
    spec = REGISTRY["signal_calibration"]
    assert set(spec["signal"][2:-1].split(",")) == set(signal_admission._SIGNALS)
    assert spec["reason"] == "E[pass,missing,low_sample,bound,version,provenance]"
    assert (signal_admission.MAX_ARTIFACT_BYTES, signal_admission._ZERO) == (1024 * 1024, ZERO)


# ------------------------------------------------------------------------------------------------------------------
# Zero, one, two or more matching classes; the 1..50 limit.
# ------------------------------------------------------------------------------------------------------------------
def other_row(index):
    return row(class_id=f"{index:064x}")


@pytest.mark.parametrize("name,rows,reason", [
    ("none at all", [], "provenance"),
    ("none matching", [other_row(1), other_row(2)], "provenance"),
    ("one matching, alone", [row()], "pass"),
    ("one matching, last of 50", [other_row(i) for i in range(1, 50)] + [row()], "pass"),
    ("one matching, first of 50", [row()] + [other_row(i) for i in range(1, 50)], "pass"),
    ("one matching among 51", [row()] + [other_row(i) for i in range(1, 51)], "provenance"),
    ("two matching, identical", [row(), row()], "provenance"),
    ("two matching, the second failing", [row(), row(n=10)], "provenance"),
    ("two matching, the first failing", [row(n=10), row()], "provenance"),
    ("two matching, the second of another family", [row(), row(family="claude")], "provenance"),
    ("three matching", [row(), row(), row()], "provenance"),
    ("a class that is no object", [row(), "note"], "provenance"),
    ("a class that is null", [None, row()], "provenance"),
    ("a class that is a list", [[row()]], "provenance"),
])
def test_exactly_one_matching_class_among_one_to_fifty(judge, name, rows, reason):
    result = judge(envelope(*rows))
    assert verdict(result) == (reason == "pass", reason), name


@pytest.mark.parametrize("classes", [None, {}, {"0": 1}, "rows", 5, True, DROP])
def test_classes_that_is_no_list_is_provenance(judge, classes):
    value = dict(version=1, classes=classes)
    if classes is DROP:
        del value["classes"]
    assert verdict(judge(value)) == (False, "provenance")


def test_observed_members_the_contract_does_not_name_are_ignored_not_refused(judge):
    """Not a finding against a stated rule: the envelope and the class object are open mappings. A member such as
    "revoked": true or "admitted": false changes nothing. For the lead to state or close."""
    value = dict(version=1, classes=[row(revoked=True, admitted=False, note="superseded")], withdrawn=True)
    assert verdict(judge(value)) == (True, "pass")


# ------------------------------------------------------------------------------------------------------------------
# The six identities: missing, wrong, of the wrong type, or held by one side only.
# ------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("field", FIELDS)
def test_an_identity_missing_from_the_file_never_admits(judge, field):
    result = judge(envelope(row(**{field: DROP})))
    assert verdict(result) == (False, "provenance")
    assert getattr(result, field) == HOST[field]                 # the host's value, since the file has none


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("bad", ["other", "null", "list", "upper", "padded", "number", "empty"])
def test_an_identity_that_differs_from_the_hosts_never_admits(judge, field, bad):
    value = {"other": OTHER[field], "null": None, "list": [HOST[field]], "upper": HOST[field].upper(),
             "padded": HOST[field] + " ", "number": 0, "empty": ""}[bad]
    result = judge(envelope(row(**{field: value})))
    assert verdict(result) == (False, "provenance"), (field, bad)
    # a rejected result repeats the host's identities, never the file's string
    assert [getattr(result, name) for name in FIELDS] == [HOST[name] for name in FIELDS]
    assert (result.observed_rate, result.wilson_upper) == (None, None)


@pytest.mark.parametrize("field", FIELDS)
def test_control_file_and_host_agreeing_on_another_valid_identity_admit(judge, field):
    """The identity is compared, not hard-wired: the same change on both sides admits."""
    result = judge(envelope(row(**{field: OTHER[field]})), bound=expected(**{field: OTHER[field]}))
    assert verdict(result) == (True, "pass") and getattr(result, field) == OTHER[field]


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("bad", ["none", "upper", "short", "bytes", "number"])
def test_a_host_binding_with_one_invalid_identity_never_admits_and_the_file_is_not_read(judge, field, bad):
    value = {"none": None, "upper": HOST[field].upper(), "short": HOST[field][:-1],
             "bytes": HOST[field].encode(), "number": 1}[bad]
    result = judge(envelope(row(**{field: value if bad != "bytes" else DROP})), bound=expected(**{field: value}))
    assert verdict(result) == (False, "provenance")
    assert result.calibration_sha256 == ZERO and result.class_id == ZERO and result.family == "unknown"


@pytest.mark.parametrize("bound", [None, HOST, tuple(HOST.values()), "host", True, 0])
def test_a_binding_that_is_not_an_expected_never_admits(judge, bound):
    if bound == "host":
        bound = "variant"
    assert verdict(judge(envelope(row()), bound=bound)) == (False, "provenance")


def test_a_subclass_or_lookalike_of_expected_is_not_a_binding(judge):
    from dataclasses import dataclass
    from g6.harness.signal_admission import Admission, Expected

    class Mine(Expected):
        pass

    @dataclass(frozen=True)
    class Lookalike:
        signal: str = "variant"
        class_id: str = A
        candidate_sha256: str = B
        family: str = "codex"
        policy_sha256: str = C
        dataset_sha256: str = D

    for bound in (Mine(**HOST), Lookalike(), Admission(True, "pass", **HOST)):
        assert verdict(judge(envelope(row()), bound=bound)) == (False, "provenance")


@pytest.mark.parametrize("family", ["unknown", "Codex", "openai", ""])
def test_a_family_other_than_codex_or_claude_never_admits_even_when_both_sides_say_it(judge, family):
    assert verdict(judge(envelope(row(family=family)), bound=expected(family=family))) == (False, "provenance")


@pytest.mark.parametrize("signal", ["structural", "none", "Variant", ""])
def test_a_signal_outside_the_closed_list_never_admits_even_when_both_sides_say_it(judge, signal):
    assert verdict(judge(envelope(row(signal=signal)), bound=expected(signal=signal))) == (False, "provenance")


# ------------------------------------------------------------------------------------------------------------------
# Counts.
# ------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("n,k,reason", [
    (-1, 0, "provenance"), (100, -1, "provenance"), (-100, -1, "provenance"), (100, 101, "provenance"),
    (0, 1, "provenance"), (0, 0, "low_sample"), (100, 100, "bound"), (1, 1, "bound"), (1, 0, "bound"),
    (100.0, 0, "provenance"), (100, 0.0, "provenance"), (100.5, 0, "provenance"), (100, 0.5, "provenance"),
    ("100", 0, "provenance"), (100, "0", "provenance"), (True, 0, "provenance"), (100, False, "provenance"),
    (100, True, "provenance"), (None, 0, "provenance"), (100, None, "provenance"), ([100], 0, "provenance"),
    (2**53 - 1, 0, "pass"), (2**53, 0, "provenance"), (2**53 - 1, 2**53, "provenance"), (10**30, 0, "provenance"),
    (DROP, 0, "provenance"), (100, DROP, "provenance"),
])
def test_counts_must_be_plain_integers_in_range_with_errors_at_most_n(judge, n, k, reason):
    numeric = type(n) is int and type(k) is int and 0 < n < 2**60 and 0 <= k <= n
    stored = dict(observed_rate=k / n, wilson_upper=wilson(k, n)) if numeric else dict(observed_rate=0.0,
                                                                                       wilson_upper=0.03699349820698568)
    members = dict(HOST, n_correct=n, false_declines=k, **stored)
    result = judge(envelope({key: item for key, item in members.items() if item is not DROP}))
    assert verdict(result) == (reason == "pass", reason), (n, k)
    if reason == "provenance":
        assert (result.n_correct, result.false_declines, result.observed_rate, result.wilson_upper) == (0, 0, None, None)


def test_low_sample_reports_the_zero_counts_and_no_measurement(judge):
    result = judge(envelope(row(n=0, k=0)))
    assert verdict(result) == (False, "low_sample")
    assert (result.n_correct, result.false_declines, result.observed_rate, result.wilson_upper) == (0, 0, None, None)


# ------------------------------------------------------------------------------------------------------------------
# Stored rate and bound against the recomputed ones: within absolute 1e-12, or provenance.
# ------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("key", ["observed_rate", "wilson_upper"])
@pytest.mark.parametrize("delta,admitted", [(0.0, True), (0.99e-12, True), (-0.99e-12, True), (1.01e-12, False),
                                            (-1.01e-12, False), (1e-9, False), (-1e-9, False), (1e-3, False)])
def test_stored_numbers_just_inside_and_just_outside_the_tolerance(judge, key, delta, admitted):
    from g6.harness.signal_admission import _wilson_upper
    n, k = 1000, 10
    recomputed = dict(observed_rate=k / n, wilson_upper=_wilson_upper(k, n))
    stored = recomputed[key] + delta
    assert (abs(stored - recomputed[key]) <= 1e-12) is admitted            # the fixture is on the side it claims
    result = judge(envelope(row(n=n, k=k, **{key: stored})))
    assert verdict(result) == ((True, "pass") if admitted else (False, "provenance")), (key, delta)
    # the decision and the report use the recomputed numbers, never the stored ones
    assert (result.observed_rate, result.wilson_upper) == (recomputed["observed_rate"], recomputed["wilson_upper"])


@pytest.mark.parametrize("key", ["observed_rate", "wilson_upper"])
def test_a_stored_number_that_is_missing_never_admits(judge, key):
    assert verdict(judge(envelope(row(**{key: DROP})))) == (False, "provenance")


def test_stored_numbers_that_claim_a_passing_class_do_not_decide(judge):
    """A failing class (50 errors in 100) whose stored numbers are those of a passing one is provenance; a failing
    class with honest stored numbers is bound."""
    lying = judge(envelope(row(n=100, k=50, observed_rate=0.0, wilson_upper=wilson(0, 100))))
    honest = judge(envelope(row(n=100, k=50)))
    assert (verdict(lying), verdict(honest)) == ((False, "provenance"), (False, "bound"))
    assert lying.observed_rate == honest.observed_rate == 0.5


# ------------------------------------------------------------------------------------------------------------------
# B2. A stored rate written as the JSON integer 0 (what JSON.stringify(0.0), jq, Go and Rust's serde_json print for a
# whole float) reproduces the recomputed 0.0 exactly, yet is refused as provenance. The contract's rule is "stored
# rate and upper must reproduce within absolute 1e-12"; it nowhere says the number must be spelled with a fraction.
# The clean class, zero false declines, is exactly the one that meets this. It fails closed.
# ------------------------------------------------------------------------------------------------------------------
def test_b2_a_stored_rate_spelled_as_the_integer_zero_reproduces_and_is_admitted(judge):
    raw = json.dumps(envelope(row(observed_rate=0))).encode()
    assert b'"observed_rate": 0,' in raw
    result = judge(None, raw=raw)
    assert verdict(result) == (True, "pass"), verdict(result)       # observed: (False, 'provenance')


def test_b2_a_failing_class_with_an_integer_one_is_bound_not_provenance(judge):
    """k = n: rate 1 and upper 1, stored as the integers 1. Every stored number reproduces; the class fails the
    numeric bound, so the reason the contract names is bound."""
    result = judge(envelope(row(n=7, k=7, observed_rate=1, wilson_upper=1)))
    assert verdict(result) == (False, "bound"), verdict(result)     # observed: (False, 'provenance')


def test_b2_control_the_same_files_with_a_fraction_point(judge):
    assert verdict(judge(envelope(row(observed_rate=0.0)))) == (True, "pass")
    assert verdict(judge(envelope(row(n=7, k=7, observed_rate=1.0, wilson_upper=1.0)))) == (False, "bound")
    assert verdict(judge(envelope(row(observed_rate=1)))) == (False, "provenance")      # an integer that is wrong


# ------------------------------------------------------------------------------------------------------------------
# Threshold edges.
# ------------------------------------------------------------------------------------------------------------------
BELOW, ABOVE = math.nextafter(0.05, 0.0), math.nextafter(0.05, 1.0)


@pytest.mark.parametrize("k,n,rate,reason", [
    (50, 1000, 0.05, "pass"),                                    # exactly at the bound: rate <= 0.05 admits
    (49, 1000, 0.049, "pass"), (51, 1000, 0.051, "bound"),
    (500, 10000, 0.05, "pass"), (501, 10000, 0.0501, "bound"),
    (400000000000000, 8000000000000001, BELOW, "pass"),          # the float just below 0.05
    (250000000000000, 4999999999999999, ABOVE, "bound"),         # the float just above 0.05
    (5, 100, 0.05, "bound"),                                     # rate at the bound, upper 0.112 over it
])
def test_the_rate_bound_is_inclusive_and_exact_to_the_last_float(judge, k, n, rate, reason):
    assert k / n == rate
    result = judge(envelope(row(n=n, k=k)))
    assert verdict(result) == (reason == "pass", reason), (k, n)
    assert result.observed_rate == rate and (result.n_correct, result.false_declines) == (n, k)


@pytest.mark.parametrize("upper,reason", [(0.10, "pass"), (math.nextafter(0.10, 0.0), "pass"),
                                          (math.nextafter(0.10, 1.0), "bound"), (0.1 + 1e-15, "bound")])
def test_the_upper_bound_is_inclusive_at_exactly_one_tenth(judge, monkeypatch, upper, reason):
    """No (errors, n) below 20,000 lands on 0.10 itself (the nearest is 3.4e-9 away), so the endpoint is supplied here
    and only the comparison is under test; the next test uses real pairs."""
    from g6.harness import signal_admission
    monkeypatch.setattr(signal_admission, "_wilson_upper", lambda errors, n: upper)
    result = judge(envelope(row(n=1000, k=0, wilson_upper=upper)))
    assert verdict(result) == (reason == "pass", reason) and result.wilson_upper == upper


@pytest.mark.parametrize("k", range(0, 8))
def test_the_smallest_admitted_sample_for_each_error_count_is_the_one_my_arithmetic_gives(judge, k):
    n = next(n for n in range(max(k, 1), 5000) if want(k, n) == "pass")
    assert verdict(judge(envelope(row(n=n, k=k)))) == (True, "pass"), (k, n)
    assert n - 1 >= max(k, 1)
    assert verdict(judge(envelope(row(n=n - 1, k=k)))) == (False, "bound"), (k, n - 1)
    if k == 0:
        assert n == 35                                # the contract: no sample floor but the bound's own


def test_every_small_sample_gets_the_verdict_my_arithmetic_gives(judge):
    """600-odd (errors, n) pairs through real files, n = 0..80 and 0..8 errors."""
    wrong = []
    for n in range(0, 81):
        for k in range(0, min(n, 8) + 1):
            result = judge(envelope(row(n=n, k=k)))
            if result.reason != want(k, n) or result.admitted != (want(k, n) == "pass"):
                wrong.append((k, n, result.reason, want(k, n)))
    assert wrong == []


# ------------------------------------------------------------------------------------------------------------------
# The Wilson endpoint against an independent computation, and against core/binomial.py.
# ------------------------------------------------------------------------------------------------------------------
PAIRS = [(k, n) for n in range(1, 41) for k in range(n + 1)] + [
    (0, 100), (5, 100), (50, 100), (100, 100), (0, 1000), (50, 1000), (999, 1000), (1, 12345), (617, 12345),
    (0, 10**6), (50000, 10**6), (10**6, 10**6), (0, 2**53 - 1), (1, 2**53 - 1), (2**52, 2**53 - 1),
    (2**53 - 2, 2**53 - 1), (2**53 - 1, 2**53 - 1), (250000000000000, 4999999999999999)]


def test_wilson_upper_agrees_with_an_independent_sixty_digit_computation():
    from g6.harness.signal_admission import _wilson_upper
    assert len(PAIRS) >= 200 and {(0, 1), (1, 1), (0, 40), (40, 40)} <= set(PAIRS)
    worst = max(abs(Decimal(_wilson_upper(k, n)) - exact_wilson(k, n)) for k, n in PAIRS)
    assert worst < Decimal("1e-14"), worst                       # observed: 2.5e-16
    assert max(abs(_wilson_upper(k, n) - wilson(k, n)) for k, n in PAIRS) < 1e-15
    for k, n in PAIRS:
        value = _wilson_upper(k, n)
        assert type(value) is float and k / n - 1e-15 <= value <= 1.0, (k, n, value)
    assert _wilson_upper(0, 0) == 1.0


def test_wilson_upper_edges_and_order():
    from statistics import NormalDist
    from g6.harness.signal_admission import _wilson_upper
    assert abs(NormalDist().inv_cdf(0.975) - Z) < 1e-13          # two-sided 95%: z = Phi^-1(0.975), not 0.95
    for n in (1, 2, 3, 10, 35, 100, 10**6):
        assert _wilson_upper(0, n) == pytest.approx(Z * Z / (n + Z * Z), abs=1e-15)      # errors = 0, closed form
        assert _wilson_upper(n, n) == pytest.approx(1.0, abs=2e-16)                      # errors = n
        row_values = [_wilson_upper(k, n) for k in range(min(n, 200) + 1)]
        assert all(a < b or b == pytest.approx(1.0, abs=2e-16) for a, b in zip(row_values, row_values[1:]))
    assert _wilson_upper(0, 34) > 0.10 > _wilson_upper(0, 35) > _wilson_upper(0, 36)
    assert _wilson_upper(1, 1) == 1.0 and 0.79 < _wilson_upper(0, 1) < 0.80


def test_observed_wilson_admits_two_small_samples_the_exact_bound_of_core_binomial_would_not():
    """Not a finding (the contract names Wilson): a limit for the lead to state. With n <= 60, Wilson's upper endpoint
    is <= 0.10 at (0, 35) and (1, 53) where the exact (Clopper-Pearson) 97.5% upper bound of core/binomial.py is
    0.100032 and 0.100702. Only tails of at most 60 terms are asked of core/binomial.py here."""
    from g6.core.binomial import upper_bound
    from g6.harness.signal_admission import _wilson_upper
    disagree = [(k, n) for n in range(1, 61) for k in range(n + 1)
                if 20 * k <= n and _wilson_upper(k, n) <= 0.10 < upper_bound(k, n, 0.025)]
    assert disagree == [(0, 35), (1, 53)]
    assert upper_bound(0, 35, 0.025) == pytest.approx(0.100032, abs=1e-6)
    reverse = [(k, n) for n in range(1, 61) for k in range(n + 1)
               if 20 * k <= n and upper_bound(k, n, 0.025) <= 0.10 < _wilson_upper(k, n)]
    assert reverse == []


# ------------------------------------------------------------------------------------------------------------------
# The positive-support side.
# ------------------------------------------------------------------------------------------------------------------
def positive(**changes):
    return envelope(row(signal="symptom_positive", **changes))


@pytest.fixture
def judge_positive(judge):
    def run(**changes):
        return judge(positive(**changes), bound=expected(signal="symptom_positive"))
    return run


@pytest.mark.parametrize("changes,reason", [
    ({}, "low_sample"),
    ({"n_defective": 100}, "provenance"), ({"false_supports": 0}, "provenance"),
    ({"n_defective": None, "false_supports": 0}, "provenance"), ({"n_defective": 100, "false_supports": None}, "provenance"),
    ({"n_defective": 0, "false_supports": 0}, "low_sample"), ({"n_defective": 0, "false_supports": 1}, "provenance"),
    ({"n_defective": 100, "false_supports": 0}, "pass"),
    ({"n_defective": 1000, "false_supports": 50}, "pass"), ({"n_defective": 1000, "false_supports": 51}, "bound"),
    ({"n_defective": 35, "false_supports": 0}, "pass"), ({"n_defective": 34, "false_supports": 0}, "bound"),
    ({"n_defective": 100, "false_supports": 5}, "bound"), ({"n_defective": 100, "false_supports": 100}, "bound"),
    ({"n_defective": 100, "false_supports": 101}, "provenance"), ({"n_defective": -1, "false_supports": 0}, "provenance"),
    ({"n_defective": 100, "false_supports": -1}, "provenance"), ({"n_defective": True, "false_supports": 0}, "provenance"),
    ({"n_defective": 100, "false_supports": False}, "provenance"), ({"n_defective": "100", "false_supports": 0}, "provenance"),
    ({"n_defective": 100.0, "false_supports": 0}, "provenance"), ({"n_defective": 100, "false_supports": 0.0}, "provenance"),
    ({"n_defective": 2**53, "false_supports": 0}, "provenance"), ({"n_defective": 2**53 - 1, "false_supports": 0}, "pass"),
    ({"n_defective": 100, "false_supports": 0, "n": 10}, "bound"),       # the false-decline side still decides too
    ({"n_defective": 100, "false_supports": 0, "n": 0}, "low_sample"),
])
def test_positive_admission_needs_both_sides_inside_the_bounds(judge_positive, changes, reason):
    result = judge_positive(**changes)
    assert verdict(result) == (reason == "pass", reason), changes
    if reason == "pass":
        assert (result.n_defective, result.false_supports) == (changes["n_defective"], changes["false_supports"])


def test_every_small_false_support_sample_gets_the_verdict_my_arithmetic_gives(judge_positive):
    wrong = []
    for nd in range(0, 61):
        for fs in range(0, min(nd, 4) + 1):
            result = judge_positive(n_defective=nd, false_supports=fs)
            if result.reason != want(fs, nd):
                wrong.append((fs, nd, result.reason, want(fs, nd)))
    assert wrong == []


@pytest.mark.parametrize("changes,reason", [
    ({"n_defective": 100, "false_supports": 0}, "pass"), ({"n_defective": 34, "false_supports": 0}, "bound"),
    ({"n_defective": 100, "false_supports": 6}, "bound"), ({"n_defective": 100}, "provenance"),
    ({"false_supports": 0}, "provenance"), ({"n_defective": 0, "false_supports": 0}, "low_sample"),
    ({"n_defective": 5, "false_supports": 6}, "provenance"),
])
def test_positive_counts_on_another_signal_are_checked_too(judge, changes, reason):
    result = judge(envelope(row(**changes)))
    assert verdict(result) == (reason == "pass", reason), changes


def test_the_positive_side_cannot_be_dropped_by_naming_the_class_another_signal_in_the_file(judge):
    """The host expects symptom_positive; a file row that says variant (and so carries no false-support counts) is a
    wrong identity, not an admitted variant."""
    result = judge(envelope(row(signal="variant")), bound=expected(signal="symptom_positive"))
    assert verdict(result) == (False, "provenance") and result.signal == "symptom_positive"
