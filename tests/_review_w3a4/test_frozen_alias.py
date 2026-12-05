"""The backup validator must keep frozen evaluator paths outside byte custody."""
import base64
import hashlib
import os
from pathlib import PureWindowsPath

import pytest

from g6.core.ledger import digest
from g6.harness import memory_manifest as mm

SCOPE = digest('review four frozen exclusion')


def bundle(path):
    raw = b'not portable learning'
    mode = 0o100666 if os.name == 'nt' else 0o100644
    sha = hashlib.sha256(raw).hexdigest()
    return {'schema': 'g6_local_learning_backup_v1', 'scope_id': SCOPE,
            'manifest_sha256': digest(['g6.memory_manifest.v1', SCOPE, [[path, mode, len(raw), sha]]]),
            'files': [{'path': path, 'mode': mode, 'length': len(raw), 'sha256': sha,
                       'data': base64.b64encode(raw).decode('ascii')}]}


@pytest.mark.skipif(os.name != 'nt', reason='Windows case-insensitive frozen path identity')
@pytest.mark.parametrize('spelling', ['HELD_OUT', 'Held_Out'])
def test_frozen_case_variant_is_not_admitted_by_backup_validation(spelling):
    path = f'distill/{spelling}/cases.json'
    assert PureWindowsPath(path) == PureWindowsPath('distill/held_out/cases.json')
    with pytest.raises(ValueError, match='frozen evaluator'):
        mm.validate_backup(bundle(path), SCOPE)


def test_control_canonical_frozen_path_is_refused():
    with pytest.raises(ValueError, match='frozen evaluator'):
        mm.validate_backup(bundle('distill/held_out/cases.json'), SCOPE)


def test_control_ordinary_distill_backup_is_admitted():
    result = mm.validate_backup(bundle('distill/objects/check.json'), SCOPE)
    assert len(result) == 1 and result[0][1] == b'not portable learning'
