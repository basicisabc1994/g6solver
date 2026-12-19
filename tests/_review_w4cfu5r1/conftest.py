"""Review-folder setup: the suite's dialog fixture, and the nodes a later repair superseded."""
import asyncio
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

import pytest

# Each node below asserts an answer a later repair replaced on purpose. It is held strict, so the run fails the
# moment it starts passing again.
SUPERSEDED = {
    ("test_findings.py", "test_a_correct_with_unstatable_corrections_file_keeps_its_old_answer"),
    ("test_findings.py", "test_a_enrolment_with_dangling_store_link_is_not_enrolled"),
}
REASON = "superseded: a later repair replaced this contract (see test docstring)"


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    here = Path(__file__).parent
    seen = {(item.path.name, getattr(item, "originalname", item.name)) for item in items if item.path.parent == here}
    if seen and all("::" not in argument for argument in config.args):
        missing = {key for key in SUPERSEDED if key[0] in {name for name, _ in seen}} - seen
        if missing:
            raise pytest.UsageError("Missing expected review nodes:\n" + "\n".join(sorted("::".join(k) for k in missing)))
    for item in items:
        if item.path.parent == here and (item.path.name, getattr(item, "originalname", item.name)) in SUPERSEDED:
            item.add_marker(pytest.mark.xfail(strict=True, raises=pytest.fail.Exception, reason=REASON))


@pytest.fixture
def accepted_cloud_dialog():
    """The suite's opt-in grant through the MCP client's dialog acceptance path.

    This folder's pytest.ini makes it the rootdir of a single-file run, so the suite conftest that defines this
    fixture is not loaded; this copy keeps the same behaviour and changes no production policy or setting.
    """
    from g6.core.cloud_consent import Source, request_sources
    from g6.mcp.cloud_consent import request_grant

    class Session:
        async def elicit_form(self, **kwargs):
            assert "cannot be recalled" in kwargs["message"]
            return SimpleNamespace(action="accept", content={"value": "Fixture person"})

    with ExitStack() as scopes:
        def grant(source, provider, *, text):
            ctx = SimpleNamespace(session=Session(), request_id="fixture-dialog")
            result = asyncio.run(request_grant(ctx, source, provider))
            assert result["status"] == "granted"
            refs = (Source.text(source, "fixture-inputs", text),)
            scopes.enter_context(request_sources(refs))
            return refs
        yield grant
