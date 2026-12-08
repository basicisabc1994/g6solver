"""All runtime state stays in this review; ordinary mkdir avoids Windows tempfile ACLs."""
from pathlib import Path
import os
import uuid
import pytest


class ReviewTemp:
    def mktemp(self, basename, numbered=True):
        path = Path(os.environ["TEMP"]) / (basename + "_" + uuid.uuid4().hex[:10])
        path.mkdir(parents=True)
        return path


@pytest.fixture(scope="session")
def tmp_path_factory():
    return ReviewTemp()


@pytest.fixture
def tmp_path(tmp_path_factory, request):
    return tmp_path_factory.mktemp(request.node.originalname or request.node.name)


@pytest.fixture(autouse=True)
def listing_compatibility(monkeypatch):
    from fastmcp import FastMCP
    if not hasattr(FastMCP, "get_tools"):
        async def get_tools(self):
            return {tool.name: tool for key, tool in self._local_provider._components.items() if key.startswith("tool:")}
        monkeypatch.setattr(FastMCP, "get_tools", get_tools, raising=False)
