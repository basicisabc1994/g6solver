"""The roots inventory (``tests/s16r1/test_roots.py::source_sites``) after repair 2.

The three sites that declared repository, workspace and folder-text roots (``Retriever.retrieve``,
``Workspace._notes``, ``TextRetriever.search``) left the inventory: they now call ``semantic.directory_sources``,
and only the helper itself is listed. The inventory treats a caller of the source helper ``model_sources`` (and of
``_scouts``/``_scout``) as a site of its own; it does not so treat a caller of ``directory_sources``. So a NEW
component that declares (or mis-declares) the roots of what its reading sends, through the helper, is not seen.
"""
from __future__ import annotations

import importlib

import pytest


@pytest.fixture(scope="module")
def roots():
    try:
        return importlib.import_module("tests.s16r1.test_roots")
    except ImportError as error:  # pragma: no cover - only when not run from the tree's root
        pytest.skip(f"run from the tree's root: {error}")


def test_a_new_component_declaring_roots_through_the_helper_is_inventoried(tmp_path, roots):
    path = tmp_path / "fresh.py"
    path.write_text("from g6.core import semantic\n"
                    "def fresh_reading(query, roots, floor):\n"
                    "    with semantic.directory_sources(roots[:1]):\n"
                    "        return semantic.decide('retrieval', query, floor, ['0', '1'])\n", encoding="utf-8")
    assert roots.source_sites((path,)) - roots.SOURCE_SITES == {"new.fresh_reading"}, (
        "a new caller of semantic.directory_sources declares the roots its reading sends, and the inventory does not "
        "list it for review")


def test_control_a_new_component_calling_the_consent_join_directly_is_inventoried(tmp_path, roots):
    path = tmp_path / "fresh.py"
    path.write_text("from g6.core import cloud_consent as cloud, semantic\n"
                    "def fresh_reading(query, roots, floor):\n"
                    "    with cloud.request_sources(cloud.boundary_sources(directories=roots[:1])):\n"
                    "        return semantic.decide('retrieval', query, floor, ['0', '1'])\n", encoding="utf-8")
    assert roots.source_sites((path,)) - roots.SOURCE_SITES == {"new.fresh_reading"}


def test_control_a_new_caller_of_model_sources_is_inventoried(tmp_path, roots):
    path = tmp_path / "fresh.py"
    path.write_text("from g6.core.consent_declarations import model_sources\n"
                    "def fresh_send():\n"
                    "    return model_sources()\n", encoding="utf-8")
    assert roots.source_sites((path,)) - roots.SOURCE_SITES == {"new.fresh_send"}


def test_the_inventory_matches_the_tree(roots):
    assert roots.source_sites() == roots.SOURCE_SITES
