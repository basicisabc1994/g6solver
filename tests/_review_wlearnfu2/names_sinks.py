"""Print the sinks tests/harness/test_git_names.py reports at a snapshot (known item 2). Usage: names_sinks.py SNAPSHOT"""
import importlib.util
import sys
from pathlib import Path

snapshot = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(snapshot / "src"), str(snapshot)]
spec = importlib.util.spec_from_file_location("names_under_review", snapshot / "tests" / "harness" / "test_git_names.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
program = module._Program(module.ROOTS)
for sink in program.sinks(module.ALLOWED):
    print(sink)
