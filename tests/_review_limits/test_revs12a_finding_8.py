# SPDX-License-Identifier: Apache-2.0
"""Review revs12a, finding 8: passages the caller may not use fill the candidate window, and the search then reports
a usable source's matches as none. The lexical query runs over every passage of the project (revoked and ungranted
sources included) for ``top_k * 4`` candidates, and scope is applied to those candidates afterwards; when the
best-ranked candidates all belong to a revoked or ungranted source, a source the caller may use returns nothing while
the backend says ``answered``.

Correct behaviour (scope decided before retrieval; tool text: "a backend that did not answer is reported as such,
never as no match"): a search returns the matches of the sources the caller may use, whatever else the index holds."""
from __future__ import annotations

from g6.core import cloud_consent as cloud
from g6.knowledge import _engine as engine
from g6.knowledge._envelope import SearchRequest
from g6.knowledge._scope import consent_scope
from tests.knowledge.corpus.rig import NOW, make

CLAUDE = "anthropic:claude_code"
COMMON = "service"        # a word of the corpus's fixed vocabulary: most passages of the large source hold it
FILLER = " ".join(f"filler{n}" for n in range(150))


def _two_sources(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch)
    large = rig.add()["source"]
    more = rig.project / "more"
    more.mkdir()
    (more / "extra.md").write_text(f"# The pangolin decision\n\nThe pangolin {COMMON} is described here. {FILLER}\n",
                                   encoding="utf-8")
    small = rig.add(str(more))["source"]
    return rig, large, small


def test_control_the_small_source_is_found_by_its_own_word_and_holds_the_common_word(tmp_path, monkeypatch):
    rig, large, small = _two_sources(tmp_path, monkeypatch)
    found = rig.items("pangolin", top_k=1)
    assert [i["source"] for i in found] == [small] and COMMON in found[0]["view"]["text"]
    assert {i["source"] for i in rig.items(COMMON, top_k=1)} == {large}      # the large source outranks it


def test_a_revoked_source_does_not_hide_the_matches_of_an_active_one(tmp_path, monkeypatch):
    rig, large, small = _two_sources(tmp_path, monkeypatch)
    engine.revoke(rig.local("revoke"), large)
    response = rig.search(COMMON, top_k=1)
    assert [i["source"] for i in response.payload["items"]] == [small], (
        f"the active source holds '{COMMON}' and the search returned nothing from it "
        f"(backend {response.backends[0].state}, {len(response.denied)} denied)")


def test_an_ungranted_source_does_not_hide_the_matches_of_a_granted_one(tmp_path, monkeypatch):
    rig, large, small = _two_sources(tmp_path, monkeypatch)
    scope = consent_scope(small)
    assert cloud._grant(scope, CLAUDE, cloud.preview(scope, CLAUDE)[1], "Person") == "granted"
    response, _ = engine.search(rig.to(CLAUDE), SearchRequest(query=COMMON, top_k=1), clock=lambda: NOW)
    assert [i["source"] for i in response.payload["items"]] == [small], (
        f"the source shared with the provider holds '{COMMON}' and the search returned nothing from it "
        f"(backend {response.backends[0].state})")
