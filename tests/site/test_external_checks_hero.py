# SPDX-License-Identifier: Apache-2.0
"""The 0.4.0 positioning (owner, 2026-12-05): "now your AI agents can check their own work using external checks", a
failure-engineering framework whose selling points are evidence-gated completion and self-improvement that has to win
an experiment. Only the hero and the README's opening change; the rest of the site stays as it is."""
from __future__ import annotations

import html
import re
from pathlib import Path

OSS = Path(__file__).resolve().parents[2]
H1 = "Now your<br>AI agents can<br>check their<br>own work."


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _hero(client) -> str:
    page = client.get("/").content.decode()
    return page.split('<header class="hero">', 1)[1].split("</header>", 1)[0]


def test_the_hero_says_agents_check_their_own_work_from_outside(client):
    hero = _hero(client)
    assert f'id="hero-title">{H1}</h1>' in hero
    lede = _text(re.findall(r'<p class="lede[^"]*">(.*?)</p>', hero, re.S)[0])
    assert lede.startswith("For developers using Claude Code and Codex on Python")
    assert "failure-engineering framework" in lede and "checks the work from outside" in lede


def test_the_hero_names_both_selling_points_as_rules_not_results(client):
    lede = _text(re.findall(r'<p class="lede[^"]*">(.*?)</p>', _hero(client), re.S)[0])
    # evidence-gated completion: a defect counts only when reproduced, and it goes back to the agent
    assert "A defect counts only when it reproduces, and goes back to your agent to fix." in lede
    # self-improvement gated by an experiment: a rule G6 follows, not a claimed gain
    assert "G6's harness changes only when a change wins on held-out tasks." in lede
    assert not re.search(r"\bimproves? (?:results|outcomes|performance)\b|better results", lede)


def test_the_readme_opens_with_the_same_positioning_and_keeps_its_status_line():
    readme = (OSS / "README.md").read_text(encoding="utf-8")
    opening = " ".join(readme.split("**Beta.", 1)[0].split())
    assert "Now your AI agents can check their own work with checks from outside the agent." in opening
    assert "failure-engineering framework" in opening
    assert "A defect counts only when it reproduces as a failing test" in opening
    assert "keeps a change only when it clearly wins" in opening and "until you approve" in opening
    assert "is not yet established" in opening
