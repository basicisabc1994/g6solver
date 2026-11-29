# SPDX-License-Identifier: Apache-2.0
"""Two launch-day sections are retired (owner, 2026-11-29).

"What happened when we tried it" described the October worked example only, and the README's evidence section now
reports the later studies. "G6 maintaining G6, in public" said a maintainer merges every change and that the agents'
transcripts are public; neither holds. Both go from the README, the home page and the FAQs. The October miss stays
visible: the evidence section still states it and links its full record.
"""
from __future__ import annotations

import html
import re
from pathlib import Path

OSS = Path(__file__).resolve().parents[2]
RESULTS = "validation/worked_examples/RESULTS.md"
LINK = f"https://github.com/basicisabc1994/g6solver/blob/main/{RESULTS}"
COPY = ("README.md", "web/content/faq.md", "site/docs/faq.md")
#: Statements the retired sections made that no longer hold, or that only they made.
GONE = (
    "What happened when we tried it",
    "G6 maintaining G6",
    "not yet a defect finder",
    "A maintainer reviews and merges every change",
    "the agents' transcripts",
    "building a loop in which G6 maintains its own GitHub repository",
    "being built in the open",
)


def _words(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())


def test_the_home_page_has_neither_retired_section(client):
    page = client.get("/").content.decode()
    assert 'id="tried-it"' not in page and 'id="in-public"' not in page
    words = _words(page)
    assert not [phrase for phrase in GONE if phrase in words]


def test_the_readme_and_the_faqs_no_longer_make_the_retired_statements():
    for name in COPY:
        text = " ".join((OSS / name).read_text(encoding="utf-8").split())
        assert not [phrase for phrase in GONE if phrase in text], name


def test_the_readme_evidence_section_still_states_the_october_miss_and_links_its_record():
    text = " ".join((OSS / "README.md").read_text(encoding="utf-8").split())
    section = text.split("### Does G6 work in practice?", 1)[1].split("## Install", 1)[0]
    assert "G6 reproduced no defect" in section
    assert "ten" in section and "October" in section
    assert LINK in section


def test_the_record_the_readme_links_to_is_in_the_repository_and_labelled_a_worked_example():
    record = (OSS / RESULTS).read_text(encoding="utf-8")
    assert "Worked examples" in record
    assert "say nothing" in record and "how often G6 helps" in record
