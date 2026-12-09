"""Use review 2's unchanged real-child adapter and paired search fixture."""
import importlib.util
import os
from pathlib import Path

spec = importlib.util.spec_from_file_location('fur3_prior_fixture',
    Path(os.environ['REVIEW_SNAPSHOT']) / 'tests/_review_w3bfur2/test_review.py')
prior = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prior)
paired = prior.paired
write = prior.write
