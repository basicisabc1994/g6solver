"""Lead rerun of review 1's C2 with a target under the 128,000-byte manifest limit."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("rp", Path(__file__).with_name("test_prefix.py"))
rp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rp)


def test_lead_admitted_metadata_under_manifest_limit_is_bounded(tmp_path):
    prefix, fits, sent = rp.exercise(tmp_path, "ordinary target " * 7000)
    assert len(prefix) <= 16_300 and fits and "candidate.patch:" in sent, (
        len(prefix), fits, "candidate.patch:" in sent)
