"""Passing controls and explicit scope limits, not new findings by themselves."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json

import pytest

from fu3_support import call, setup, persistence, other_instance, nested, blocked


def test_canonical_content_key_boundaries(monkeypatch, setup):
    from g6.abstraction import Library
    server, original, _ = setup
    if not hasattr(Library, "evidence_key"):
        pytest.skip("baseline predates full-content cache key")
    domain = server._library.domains["toy"]
    spec = original["spec"]
    key = Library.evidence_key(spec, domain)
    assert len(key.split(":")) == 3 and all(len(p) == 64 for p in key.split(":"))
    assert key == Library.evidence_key(dict(reversed(list(spec.items()))), domain)
    reordered = deepcopy(domain)
    reordered.params = dict(reversed(list(domain.params.items())))
    reordered.records[0].config = dict(reversed(list(reordered.records[0].config.items())))
    assert key == Library.evidence_key(spec, reordered)
    for field in ("trace-value", "trace-order", "param", "direction", "objective", "domain-budget"):
        changed = deepcopy(domain)
        if field == "trace-value":
            changed.records[-1].objective += 1.
        elif field == "trace-order":
            changed.records.reverse()
        elif field == "param":
            from dataclasses import replace
            changed.params["x"] = replace(changed.params["x"], high=2.)
        elif field == "direction":
            changed.maximise = False
        elif field == "objective":
            changed.objective_name += "changed"
        else:
            changed.budget = 1
        assert Library.evidence_key(spec, changed) != key, field
    malformed = deepcopy(domain)
    malformed.records[0].config["x"] = float("nan")
    with pytest.raises(ValueError):
        Library.evidence_key(spec, malformed)
    # JSON identity is lexical here: signed zero is not numerically normalised.
    positive, negative = deepcopy(domain), deepcopy(domain)
    positive.records[0].config["x"] = 0.0
    negative.records[0].config["x"] = -0.0
    assert positive == negative
    assert Library.evidence_key(spec, positive) != Library.evidence_key(spec, negative)
    unicode_a, unicode_b = deepcopy(domain), deepcopy(domain)
    unicode_a.objective_name, unicode_b.objective_name = "\u00e9", "e\u0301"
    assert Library.evidence_key(spec, unicode_a) != Library.evidence_key(spec, unicode_b)


def test_persisted_legacy_missing_key_is_a_cache_miss(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    if not hasattr(Library, "evidence_key"):
        pytest.skip("baseline predates evidence_key")
    path = persistence(monkeypatch, server, tmp_path)
    data = json.loads(path.read_text())
    data.pop("generation", None)
    for entry in data["library"]["entries"]:
        entry.pop("evidence_key", None)
    path.write_text(json.dumps(data))
    # LEAD NOTE 2026-12-09 (expose-fu2 repair 3 step 4, legacy load): a legacy file
    # with no generation loads as generation 0. That is a compatible import only on a
    # FRESH facade (a fresh server with no confirmed state); on the server that already
    # confirmed generation 1 it is a rollback, covered by the node below. Every assert
    # is unchanged; only the server they run against is fresh.
    server = other_instance(server)
    loaded = call(monkeypatch, server, "load_state", {"path": str(path)})
    assert loaded["loaded"] == str(path), loaded
    result = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps(original["spec"]), "domain": "toy", "budget": 20})
    assert result["entry_id"] != original["entry_id"], result
    assert result["evidence_key"]
    assert json.loads(path.read_text())["generation"] == 1


def test_persisted_legacy_load_behind_live_generation_is_blocked_rollback(monkeypatch, setup, tmp_path):
    # LEAD NOTE 2026-12-09 (expose-fu2 repair 3 step 4, legacy load): the same legacy
    # file loaded while live state is at generation 1 is a rollback. It is refused
    # blocked-escalated with a stable G6_E_ code and a warning_card, not adopted (live
    # generation unchanged), and not current (a following read is blocked).
    from g6.abstraction import Library
    server, original, _ = setup
    if not hasattr(Library, "evidence_key"):
        pytest.skip("baseline predates evidence_key")
    path = persistence(monkeypatch, server, tmp_path)
    data = json.loads(path.read_text())
    assert data["generation"] == 1
    data.pop("generation", None)
    for entry in data["library"]["entries"]:
        entry.pop("evidence_key", None)
    path.write_text(json.dumps(data))
    generation = server._library._generation
    loaded = call(monkeypatch, server, "load_state", {"path": str(path)})
    assert "escaped" not in loaded, loaded
    assert loaded["completion_state"] == "blocked-escalated", loaded
    assert str(loaded["warning_card"]["code"]).startswith("G6_E_"), loaded
    assert loaded["warning_card"].get("message"), loaded
    assert loaded["request_id"] and loaded["run_id"]
    assert loaded.get("loaded") != str(path), loaded
    assert server._library._generation == generation
    read = call(monkeypatch, server, "find_counterexamples", {"entry_id": original["entry_id"], "budget": 20})
    assert "escaped" not in read, read
    assert read["completion_state"] not in {"qualified-draft", "verified"}, read
    assert read["completion_state"] == "blocked-escalated", read
    assert str(read["warning_card"]["code"]).startswith("G6_E_"), read
    assert read["warning_card"].get("message"), read
    assert server._library._generation == generation


def test_retained_publication_survives_mcp_evaluation_and_append(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    if not hasattr(server._library, "_publication"):
        pytest.skip("baseline predates Publication")
    persistence(monkeypatch, server, tmp_path)
    old = server._library._publication
    copy = deepcopy(old)
    reply = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
    assert reply["completion_state"] == "qualified-draft", reply
    appended = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x": 0.3}', "objective": 0.})
    assert appended["n_records"] == 41, appended
    assert old == copy
    assert server._library._publication is not old


def test_disk_reply_lock_contention_refuses_writer_then_releases(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    if not hasattr(Library, "saved_current"):
        pytest.skip("baseline predates reply-time disk lock")
    path = persistence(monkeypatch, server, tmp_path)
    other = other_instance(server)
    build = server.attach_abstraction_envelope
    fired = []

    def instrument(*args, **kwargs):
        if not fired:
            fired.append(True)
            other._library, other._domains = Library.load(str(path))
            saved = path.read_bytes()
            contender = nested(monkeypatch, other, "revalidate", {
                "entry_id": original["entry_id"], "budget": 20})
            blocked(contender, "revalidate")
            assert path.read_bytes() == saved
        return build(*args, **kwargs)

    monkeypatch.setattr(server, "attach_abstraction_envelope", instrument)
    reply = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
    assert reply["completion_state"] == "qualified-draft", reply
    assert fired
    other._library, other._domains = Library.load(str(path))
    retry = call(monkeypatch, other, "revalidate", {"entry_id": reply["new_entry"]["entry_id"], "budget": 20})
    assert retry["completion_state"] == "qualified-draft", retry


@pytest.mark.parametrize("fault", [RuntimeError, KeyboardInterrupt, SystemExit, GeneratorExit])
def test_guarded_error_serialization_and_shutdown(monkeypatch, setup, fault):
    server, _, _ = setup
    if not hasattr(server, "_guarded_reply"):
        pytest.skip("baseline predates unified guard")
    raised = fault("error serialization interrupted")

    def fail(*args, **kwargs):
        raise raised

    monkeypatch.setattr(server, "_j", fail)
    result = call(monkeypatch, server, "revalidate", {"entry_id": "missing"})
    if fault in (SystemExit, GeneratorExit):
        assert result["escaped"] == fault.__name__, result
    else:
        blocked(result, "revalidate")
    def acquire():
        for lock in (server._commit_lock, server._library._lock):
            assert lock.acquire(timeout=2)
            lock.release()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(acquire).result(timeout=5)
