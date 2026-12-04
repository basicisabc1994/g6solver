"""Unexecuted review-local accounting guards; real locks/ledger, admitted-row seam."""
import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from g6.core.ledger import ChainLedger
from g6.harness import outcome_history as history, patch_review, session_frame


@pytest.fixture
def recording(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_LEARNING", "on")
    monkeypatch.setattr(session_frame, "current", lambda: SimpleNamespace(learning_allowed=lambda: True))
    monkeypatch.setattr(history, "repository_id", lambda root: hashlib.sha256(str(root).encode()).hexdigest())
    monkeypatch.setattr(history, "store_path", lambda repository: tmp_path / "ledgers" / (repository + ".jsonl"))
    monkeypatch.setattr(history, "_admitted", lambda row, repository: True)
    monkeypatch.setattr(history, "take_notice", lambda root: "")
    return tmp_path


def note(root):
    reply = {"assessment": {"completion": {"activities": []}}}
    return history.disclose(reply, root)["assessment"]["completion"]["learning"]["note"]


def test_threads_do_not_share_counts_or_clear_each_other(recording):
    root = recording
    gate = threading.Barrier(2)

    def review(count):
        with history.review_records():
            for index in range(count):
                history._record(root, {"thread": count, "index": index})
            gate.wait(timeout=10)
            return note(root)

    with ThreadPoolExecutor(max_workers=2) as pool:
        one, two = pool.submit(review, 1), pool.submit(review, 2)
        first, second = one.result(timeout=15), two.result(timeout=15)
    assert "1 outcome(s) recorded earlier in this review." in first
    assert "2 outcome(s) recorded earlier in this review." in second
    assert "outcome(s) recorded earlier" not in note(root)


@pytest.mark.parametrize("raised", [RuntimeError, OSError, patch_review._Refused])
def test_nested_real_review_restores_outer_count_on_error_or_refusal(recording, monkeypatch, raised):
    root = recording

    def fail(*a, **kw):
        assert "outcome(s) recorded earlier" not in note(root)
        history._record(root, {"nested": raised.__name__})
        assert "1 outcome(s) recorded earlier" in note(root)
        if raised is patch_review._Refused:
            raise raised("G6_E_INPUT_VALIDATION", "scripted refusal")
        raise raised("scripted review failure")

    monkeypatch.setattr(patch_review, "_inputs", fail)
    with history.review_records():
        history._record(root, {"outer": 1})
        history._record(root, {"outer": 2})
        if raised is RuntimeError:
            with pytest.raises(RuntimeError, match="scripted review failure"):
                patch_review.review_patch(root, task="task", requirements=[])
        else:
            reply = patch_review.review_patch(root, task="task", requirements=[])
            assert not reply.get("ok")
        assert "2 outcome(s) recorded earlier" in note(root)
    assert "outcome(s) recorded earlier" not in note(root)


def test_nested_roots_keep_their_own_facts(recording):
    one, two = recording / "one", recording / "two"
    with history.review_records():
        history._record(one, {"outer": 1})
        with history.review_records():
            history._record(two, {"nested": 1})
            history._record(two, {"nested": 2})
            assert "2 outcome(s) recorded earlier" in note(two)
            assert "outcome(s) recorded earlier" not in note(one)
        assert "1 outcome(s) recorded earlier" in note(one)
        assert "outcome(s) recorded earlier" not in note(two)


@pytest.mark.parametrize("mode", ["failed", "duplicate", "successful"])
def test_only_new_successful_appends_count_and_held_disclosure_never_reads(recording, monkeypatch, mode):
    root = recording
    with history.review_records():
        if mode == "failed":
            def fail(*a, **kw):
                raise OSError("scripted append failure")
            monkeypatch.setattr(ChainLedger, "append", fail)
            with pytest.raises(OSError, match="scripted append failure"):
                history._record(root, {"row": 1})
        else:
            history._record(root, {"row": 1})
            if mode == "duplicate":
                history._record(root, {"row": 1})
            assert len(ChainLedger(history.store_path(history.repository_id(root))).entries()) == 1
        monkeypatch.setenv("G6_LEARNING", "off")
        def forbidden(*a, **kw):
            pytest.fail("held disclosure reread history or repository identity")
        monkeypatch.setattr(history, "read", forbidden)
        monkeypatch.setattr(history, "repository_id", forbidden)
        monkeypatch.setattr(history, "store_path", forbidden)
        found = note(root)
        assert "G6_LEARNING=off" in found
        assert ("1 outcome(s) recorded earlier" in found) is (mode != "failed")
        assert ("no outcomes recorded" in found) is (mode == "failed")
