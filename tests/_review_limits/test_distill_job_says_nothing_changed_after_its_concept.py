"""Review 4 of fu-3: on the server, a ``g6_distill_start`` job that recorded its concept still answers "The operation
was blocked before any state change; no rollback is required." when one later write is refused and rolled back.

Repair 3 gives a request that fails after rows it committed a reply that names them (``CommittedStepsRefusal``, the
shared ``g6.distill.refusal.refusal``, and ``Jobs._run`` rendering it). The steps are tracked only inside
``acceptance_gate._decide_batch`` (``_publication_context``). The job behind ``g6_distill_start``
(``Service.distill_start``: ``run``) commits before it gets there, each in its own transaction: the training label,
the concept, the method contract, the candidate. A refused write in any of the later ones is rolled back completely,
so ``failure_writer`` re-raises the plain ``OSError``; ``Jobs._run`` renders it as the generic failure of every job,
and the person polling is told G6_E_JOB_FAILED and ``rollback_or_containment`` "The operation was blocked before any
state change; no rollback is required.", with no ``committed_steps`` and no durable state, of a job whose concept row
is in ``concept.jsonl`` (review 3's finding for ``g6_extend``, one exception class further).

Real disk, the server's own ``Jobs``, no model (the synthesizer's caller is G6's ``FakeLLM``). Nothing is refused by
the test: another program opens ``authority_intent.pending`` (the file G6 writes and then renames onto the intent)
for reading, once, just as G6 is about to rename it, and lets go when that rename has failed (Python's default
sharing: Windows refuses to rename the file). The controls are the same moment at the job's first write (the concept
itself: nothing was recorded, and the words are true) and no other program.
"""
import json
import os
from pathlib import Path
import time

import pytest

from g6.core.ledger import digest
from g6.core.llm import FakeLLM
from g6.distill import records as r
from g6.distill.ledger import Stores
from g6.distill.synthesis import Synthesizer
from g6.mcp import distill
from g6.mcp.distill_backend import Service
from g6.metaharness.jobs import Jobs
from tests.distill.test_records import bodies

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='an open handle refuses renaming on Windows')


def another_program_opens_the_pending_intent(monkeypatch, when):
    """Once: at the first uncommitted intent of the job (``concept``), or at the first one after the concept row is
    in its ledger (``after_concept``)."""
    replace, held = os.replace, []

    def rename(source, destination, *args, **kwargs):
        if Path(destination).name != 'authority_intent.json' or held or not when:
            return replace(source, destination, *args, **kwargs)
        body = json.loads(Path(source).read_text(encoding='utf-8'))['body']
        concept = Path(destination).with_name('concept.jsonl')
        recorded = concept.exists() and concept.stat().st_size > 0
        if body['committed'] or 'undo_staging' in body or recorded != (when == 'after_concept'):
            return replace(source, destination, *args, **kwargs)
        held.append([row['path'] for row in body['writes']])
        with open(source, 'rb'):                                  # the other program has the file open
            return replace(source, destination, *args, **kwargs)  # Windows refuses; nothing is raised by the test

    monkeypatch.setattr(os, 'replace', rename)
    return held


@pytest.mark.parametrize('when', ['after_concept', 'concept', ''], ids=[
    'pending_intent_held_once_after_the_concept', 'control_held_once_at_the_concept', 'control_works'])
def test_a_distill_job_never_says_nothing_changed_after_rows_it_recorded(tmp_path, monkeypatch, when):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    (tmp_path / 'home' / 'distill').mkdir(parents=True)
    monkeypatch.setattr('g6.core.door.allowed_sensitive', lambda: {'metaharness.distill_start'})
    before = {'tests/test_train.py': 'def test_training():\n    assert answer(2) == 3\n'}
    after = {'tests/test_train.py': 'def test_training():\n    pass\n'}
    failure = r.FailureRecord(**(bodies()[0][1] | {'case_ref': digest((before, after)),
        'provenance': {'scope': 'g6_public_archive', 'case': {'before': before, 'after': after}}}))
    Stores().for_model(r.FailureRecord).put(failure)
    fake = FakeLLM(default=json.dumps({key: bodies()[1][1][key] for key in
        ('statement', 'observable_features', 'falsifier', 'prediction', 'worth')}))
    jobs, door = Jobs(), {}

    class Server:
        def tool(self):
            return lambda fn: door.setdefault(fn.__name__, fn)

    distill.register(Server(), object, jobs, backend=Service(jobs=jobs, synthesizer=Synthesizer(caller=fake)))
    held = another_program_opens_the_pending_intent(monkeypatch, when)
    try:
        started = door['g6_distill_start']('test_weakening', failure.record_id)
        assert started.get('job_id'), started
        deadline = time.monotonic() + 120
        while True:
            reply = door['g6_distill_job'](started['job_id'], 'full')
            if reply.get('status') not in {'pending', 'running'}:
                break
            assert time.monotonic() < deadline, 'the job did not finish'
            time.sleep(.02)
    finally:
        jobs.close()

    assert len(held) == (1 if when else 0), held
    concepts = Stores().for_model(r.Concept).list()
    words = str(reply.get('rollback_or_containment', ''))
    if not when:
        assert reply['status'] == 'completed' and len(concepts) == 1
        return
    assert reply['status'] == 'failed' and len(concepts) == (1 if when == 'after_concept' else 0)
    assert not (concepts and 'before any state change' in words.lower()), (
        f'this job recorded the concept {concepts[0].concept_id[:12]} (concept.jsonl holds {len(concepts)} row) and '
        f'then a write naming {held[0][-1]} was refused and rolled back; the person polling is answered '
        f"status={reply.get('status')!r}, {reply.get('warning_card', {}).get('code')}, {words!r}, committed_steps="
        f"{reply.get('committed_steps')!r}, durable_state={reply.get('durable_state')!r}")
