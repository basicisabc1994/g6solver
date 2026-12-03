"""Additional deterministic controls: last manifest boundaries and current certificate scope."""
import hashlib
import json
from pathlib import Path
import subprocess
import pytest
from g6.core import component_process
from g6.harness import probe_custody as pc
from tests.harness.test_model_free_followup1_repair1 import custody_transport
from tests.harness.test_model_free_repair3 import clock

@pytest.mark.parametrize('interruption', ['none', 'time', 'stop', 'write-error', 'replace-error'])
@pytest.mark.parametrize('operation', [13, 14, 15, 16])
def test_second_save_manifest_failure_preserves_earlier_source(monkeypatch, clock, custody_transport, interruption, operation):
    root, files, starts, reads, state = custody_transport
    manifest = dict(review_sha256='a'*64, artifact_sha256='b'*64, outputs={'out':b'old'})
    earlier = pc.save(root,b'first source',manifest,lambda:None)
    assert earlier.status == 'saved'
    assert pc.load(root,earlier.check_sha256) == b'first source'
    starts.clear()
    count = [0]
    write, replace = Path.write_bytes, pc.os.replace

    def hook(path):
        if not isinstance(path,Path): return
        count[0] += 1
        if count[0] == operation:
            if interruption == 'time': clock[0] = 1061
            elif interruption == 'stop': state['stopped'] = True

    def writing(path,body):
        if interruption == 'write-error' and count[0]+1 == operation:
            clock[0] = 1061
            raise OSError('recorded write failure')
        return write(path,body)

    def replacing(source,target):
        if interruption == 'replace-error' and count[0]+1 == operation:
            clock[0] = 1061
            raise OSError('recorded replacement failure')
        return replace(source,target)

    def guard():
        if clock[0] >= 1060 or state['stopped']:
            raise component_process.ExecutionInterrupted('recorded guard failure')

    state['hook'] = hook
    monkeypatch.setattr(Path,'write_bytes',writing)
    monkeypatch.setattr(pc.os,'replace',replacing)
    saved = pc.save(root,b'second source',dict(manifest,outputs={'out':b'new'}),guard)
    assert pc.load(root,earlier.check_sha256) == b'first source'
    assert all(at < 1060 and not stopped for _,at,stopped in starts)
    if saved.status == 'error':
        assert saved.reason == 'io'
        assert (saved.source_bytes,saved.output_bytes,saved.artifacts) == (0,0,0)
        with pytest.raises(ValueError, match='io'):
            pc.load(root,hashlib.sha256(b'second source').hexdigest())
    else:
        assert pc.load(root,saved.check_sha256) == b'second source'
    # Reservation completed before the injected manifest seam.
    index = root/'probe_custody'/('a'*64+'.json')
    assert pc._index(index,'a'*64)['output_bytes'] == len(b'oldnew')


def test_actual_tip_source_paths_are_unbound():
    root = Path(__file__).resolve().parents[2]
    changed = subprocess.check_output(['git','diff','--name-only','70e44e1d','0ac3d033'],encoding='utf-8').splitlines()
    paths = [p.removeprefix('src/') for p in changed if p.startswith('src/')]
    assert paths == ['g6/harness/model_free_probes.py','g6/harness/probe_custody.py','g6/workforce/receipt_store.py']
    certificates = subprocess.check_output(['git','ls-files','**/certificate/certificate.json'],encoding='utf-8').splitlines()
    assert len(certificates) == 5
    for path in certificates:
        body = (root/path).read_text(encoding='utf-8')
        assert all(source not in body for source in paths)
