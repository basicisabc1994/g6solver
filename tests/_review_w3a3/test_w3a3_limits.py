# SPDX-License-Identifier: Apache-2.0
"""Review 3 of W3a at 0645a164: the repair's Limit sentences, word for word, and the N1 walk.

Self-contained (importlib mode). Every test uses tmp_path; G6_HOME is a folder inside it.
"""
from tests.host_guard import restore_host_guard  # LEAD NOTE 2026-12-06: undo() also undid the autouse no_real_host_program guard; restore it
import base64
import hashlib
import os
from collections import Counter
from pathlib import Path

import pytest

from g6.core.ledger import digest
from g6.harness import memory_manifest as mm
from g6.harness.workflow.typed_writer import WriteResult

D = digest('review three limits')
OLD = '2025-01-01T00:00:00+00:00'


class Answer:
    def __init__(self, status='written'):
        self.status, self.events = status, []

    def write(self, kind, data):
        self.events.append((kind, data))
        return WriteResult(self.status)


@pytest.fixture
def scope(tmp_path, monkeypatch):
    value = mm.HomeScope(tmp_path / 'home', D)
    monkeypatch.setenv('G6_HOME', str(value.home))
    monkeypatch.delenv('G6_LEARNING', raising=False)
    return value


def put(home, relative, raw=b'a'):
    target = home / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    return target


def bundle(rows):
    files = [dict(path=p, mode=0o100666 if os.name == 'nt' else 0o100644, length=len(raw),
                  sha256=hashlib.sha256(raw).hexdigest(), data=base64.b64encode(raw).decode('ascii'))
             for p, raw in sorted(rows.items())]
    manifest = mm.Manifest(D, tuple(mm.File(f['path'], f['mode'], f['length'], f['sha256']) for f in files),
                           'valid' if files else 'empty')
    return dict(schema='g6_local_learning_backup_v1', scope_id=D, manifest_sha256=manifest.sha256, files=files)


def tree(home):
    return sorted(p.relative_to(home).as_posix() for p in home.rglob('*'))


# ---------------------------------------------------------------------------------------------------------------
# N6 Limit: "... they refuse and change nothing beyond completing pending transaction recovery."

N6_LIMIT = ('Limit: `restore` and `remove` act only when the workflow record stores their BEFORE event; with the record '
            "switched off, or on a run the record never started, they refuse and change nothing beyond taking the writers' "
            'lock and completing pending transaction recovery.')


# LEAD NOTE 2026-12-01 (ruling N9, stated limit): the lead chose the wording fix. The node now asserts what the code
# does (the only new path is the writers' lock file) and the reworded N6 Limit, word for word.
@pytest.mark.parametrize('status', ['off', 'missing'])
def test_n6_states_the_limit_a_refused_remove_with_no_pending_intent_adds_only_the_writers_lock(scope, status):
    put(scope.home, 'distill/failure_records.jsonl', b'')
    put(scope.home, 'evidence/checks/a.py')
    before = tree(scope.home)
    with pytest.raises(ValueError, match='learning event not recorded'):
        mm.remove(scope, [mm.RetainedEntry(D, ('evidence/checks/a.py',), OLD)], [D], boundary=Answer(status),
                  learning_allowed=lambda: True, previous_after=mm.snapshot(scope))
    after = tree(scope.home)
    print('paths before:', before, 'after:', after)
    assert after == sorted(before + ['distill/failure_records.lock']), sorted(set(after) ^ set(before))
    policy = ' '.join((Path(mm.__file__).resolve().parents[3] / 'docs/product_global_specs/learning_store_policy.md')
                      .read_text(encoding='utf-8').split())
    assert N6_LIMIT in policy


def test_n6_control_a_refused_restore_into_an_empty_home_changes_no_path(scope):
    with pytest.raises(ValueError, match='learning event not recorded'):
        mm.restore(scope, bundle({'evidence/checks/a.py': b'a'}), boundary=Answer('off'),
                   learning_allowed=lambda: True)
    assert not scope.home.exists() or tree(scope.home) == []


# ---------------------------------------------------------------------------------------------------------------
# N5 Limit: "`restore` also rewrites its intent before each file, so its cost grows with the square of the file
# count." Observed shape: one intent rewrite before each file, each holding every name declared so far.

def test_sound_n5_one_intent_rewrite_before_each_restored_file(scope, monkeypatch):
    from g6.distill import ledger
    order, real_intent, real_open = [], ledger._replace_intent, Path.open

    def replace_intent(content):
        order.append(('intent', len(content)))
        return real_intent(content)

    def opening(self, mode='r', *a, **k):
        if mode == 'xb':
            order.append(('file', self.name))
        return real_open(self, mode, *a, **k)

    monkeypatch.setattr(ledger, '_replace_intent', replace_intent)
    monkeypatch.setattr(Path, 'open', opening)
    mm.restore(scope, bundle({f'evidence/checks/{i}.py': b'x' for i in range(4)}), boundary=Answer(),
               learning_allowed=lambda: True)
    monkeypatch.undo()
    restore_host_guard(monkeypatch)  # LEAD NOTE 2026-12-06: undo() also undid the autouse no_real_host_program guard; restore it
    kinds = [kind for kind, _ in order]
    files = [i for i, kind in enumerate(kinds) if kind == 'file']
    assert len(files) == 4 and all(kinds[i - 1] == 'intent' for i in files), order
    sizes = [size for kind, size in order if kind == 'intent']
    assert sizes[:4] == sorted(sizes[:4]) and sizes[3] > sizes[0], sizes


# ---------------------------------------------------------------------------------------------------------------
# N1 policy: "Each root and entered directory is checked once per snapshot and listed once". The safety checks
# that `_path` used to repeat for entered directories still refuse a junction, a case alias and a secret name.

def counted(monkeypatch, module, name):
    seen = Counter()
    real = getattr(module, name)

    def wrapper(path, *a, **k):
        seen[os.path.normcase(os.path.abspath(os.fspath(path)))] += 1
        return real(path, *a, **k)

    monkeypatch.setattr(module, name, wrapper)
    return seen


def test_sound_n1_every_entered_directory_is_listed_once_at_depth(scope, monkeypatch):
    for a in range(3):
        for b in range(3):
            put(scope.home, f'evidence/index/d{a}/e{b}/f.json')
            put(scope.home, f'distill/objects/d{a}/e{b}.json')
    seen = counted(monkeypatch, os, 'scandir')
    found = mm.snapshot(scope)
    monkeypatch.undo()
    restore_host_guard(monkeypatch)  # LEAD NOTE 2026-12-06: undo() also undid the autouse no_real_host_program guard; restore it
    assert found.status == 'valid' and len(found.files) == 18
    entered = [p for p in scope.home.rglob('*') if p.is_dir() and p.relative_to(scope.home).as_posix() != 'evidence']
    for folder in entered:
        assert seen[os.path.normcase(str(folder))] == 1, (folder, seen[os.path.normcase(str(folder))])


def _junction(link, target):
    import subprocess
    done = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(target)], capture_output=True, text=True)
    if done.returncode != 0:
        pytest.skip('cannot create a junction here: ' + done.stdout + done.stderr)


@pytest.mark.skipif(os.name != 'nt', reason='junctions are Windows only')
@pytest.mark.parametrize('depth', ['evidence/checks/deep', 'evidence/checks/deep/deeper'])
def test_sound_n1_a_junction_below_a_root_is_still_contaminated(scope, tmp_path, depth):
    put(scope.home, 'evidence/checks/a.py')
    outside = tmp_path / 'outside'
    put(outside, 'x.py')
    link = scope.home / depth
    link.parent.mkdir(parents=True, exist_ok=True)
    _junction(link, outside)
    try:
        assert mm.snapshot(scope).status == 'contaminated'
    finally:
        os.rmdir(link)   # removes the junction itself, never its target


def test_sound_n1_a_secret_named_folder_below_a_root_is_contaminated_before_listing(scope, monkeypatch):
    put(scope.home, 'evidence/checks/.aws/config', b'secret')
    seen = counted(monkeypatch, os, 'scandir')
    status = mm.snapshot(scope).status
    monkeypatch.undo()
    restore_host_guard(monkeypatch)  # LEAD NOTE 2026-12-06: undo() also undid the autouse no_real_host_program guard; restore it
    assert status == 'contaminated'
    assert seen[os.path.normcase(str(scope.home / 'evidence/checks/.aws'))] == 0
