# SPDX-License-Identifier: Apache-2.0
"""Review 4 of claude/wire-typed-fix: a structured input with a key given twice is refused as the line grammar refuses
an answer given twice. (The review's request-count cases belong to the completion loop's own tests.)"""


def _compliance(answers="", records=""):
    from g6.bundles.compliance_gap import run

    return run({"regulations": "GDPR", "as_of": "2026-01-01", "answers": answers, "records": records})


def test_duplicate_structured_answers_do_not_hide_a_reported_gap():
    lines = _compliance("GDPR-30: no\nGDPR-30: yes | a processing register")
    assert lines.completion_state == "blocked-escalated"
    result = _compliance('{"GDPR-30":{"answer":"no","evidence":""},'
                         '"GDPR-30":{"answer":"yes","evidence":"a processing register"}}')
    assert result.completion_state == "blocked-escalated", result.summary
    assert result.code == "G6_E_INPUT_VALIDATION"


def test_a_field_given_twice_inside_one_structured_answer_is_refused():
    result = _compliance('{"GDPR-30":{"answer":"no","answer":"yes","evidence":"a processing register"}}')
    assert (result.completion_state, result.code) == ("blocked-escalated", "G6_E_INPUT_VALIDATION")


def test_a_field_given_twice_in_a_structured_record_does_not_hide_an_overdue_notice():
    record = '[{"regulation":"GDPR","kind":"breach","fields":{"start":"2025-12-01T09:00Z",%s}}]'
    late = '"authority":"2025-12-10T09:00Z"'
    assert _compliance(records=record % late).code == "G6_E_COMPLIANCE_GAP"     # read alone, the late notice is overdue
    result = _compliance(records=record % f'{late},"authority":"2025-12-02T09:00Z"')
    assert (result.completion_state, result.code) == ("blocked-escalated", "G6_E_INPUT_VALIDATION")
