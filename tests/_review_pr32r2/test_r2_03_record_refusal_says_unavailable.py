# Review 2 of PR #32, finding R2-03: one refused record is reported, and fed back to the model, as
# "investigation unavailable (<Class>)" while the investigation goes on.
# investigator.py 523-524 and 555-556 word a record's refusal with ``_exception("investigation unavailable", exc)``.
from __future__ import annotations


def test_finding_a_refused_record_is_not_called_an_unavailable_investigation(kit):
    good = kit.probe("good")
    bad = {**kit.probe("bad"), "extra": 1}
    report, session = kit.investigate([kit.write_round([good, bad]), lambda request: None], max_rounds=2)
    assert [r["probe"]["id"] for r in report.results] == ["good"] and report.rounds == 2
    reasons = [r["reason"] for r in report.refused]
    # observed: ['investigation unavailable (ValidationError)'], and the same words in round 2's prompt
    assert not any(reason.startswith("investigation unavailable") for reason in reasons), reasons


def test_control_a_duplicate_id_is_refused_in_g6_s_own_fixed_words(kit):
    first = kit.probe("same")
    second = {**kit.probe("same"), "path": "tests/test_other.py"}
    report, _ = kit.investigate([kit.write_round([first, second])], max_rounds=1)
    assert [r["reason"] for r in report.refused] == ["duplicate probe id", "duplicate probe id"]
