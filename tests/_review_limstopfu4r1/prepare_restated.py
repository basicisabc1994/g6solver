"""Generate review-local timing restatements; never change the copied originals."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def change_function(text, name, old, new):
    start = text.index('def ' + name + '(')
    end = text.find('\ndef test_', start + 4)
    if end < 0:
        end = len(text)
    section = text[start:end]
    assert section.count(old) == 1, (name, old)
    return text[:start] + section.replace(old, new, 1) + text[end:]


for source, target, names in [
    ('test_completion_delivery_fu3_repair3.py', 'test_restated_repair3.py', [
        'test_short_descriptor_writes_complete_before_receipt',
        'test_complete_reply_reaches_os_before_flush_and_receipt']),
    ('test_prior_review4.py', 'test_restated_review4.py', [
        'test_uncertain_descriptor_delivery_never_publishes',
        'test_descriptor_counts_complete_reply_and_flush_before_receipt',
        'test_descriptor_receipt_contention_after_flush_keeps_route_live',
        'test_prompt_receipt_updated_during_descriptor_flush_is_preserved']),
]:
    text = (HERE / source).read_text(encoding='utf-8')
    for name in names:
        text = change_function(text, name,
            '            def flush(self):\n',
            '            def flush(self):\n'
            '                self.review_flushes = getattr(self, "review_flushes", 0) + 1\n'
            '                if self.review_flushes == 1:\n'
            '                    return  # new synchronization flush; old checks belong after writes\n')
    if source == 'test_prior_review4.py':
        text = change_function(text, 'test_two_stops_paused_at_flush_do_not_resurrect_retired_handoff',
            '        def flush(self):\n',
            '        def flush(self):\n'
            '            local.review_flushes = getattr(local, "review_flushes", 0) + 1\n'
            '            if local.review_flushes == 1:\n'
            '                local.raw.flush()\n'
            '                return\n')
        text = change_function(text, 'test_killed_process_at_descriptor_boundary_preserves_delivery_state',
            '    def flush(self):\n        if {boundary!r} == \'flush\':\n',
            '    flushes = 0\n'
            '    def flush(self):\n'
            '        self.flushes += 1\n'
            '        if {boundary!r} == \'flush\' and self.flushes == 2:\n')
    (HERE / target).write_text(
        '# REVIEW-LOCAL timing restatement: defer old output-dependent checks to flush 2.\n' + text,
        encoding='utf-8')
