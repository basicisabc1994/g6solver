# SPDX-License-Identifier: Apache-2.0
"""Rooted diagnostics never expose the rest of a space- or punctuation-bearing field."""
from __future__ import annotations

import json

import pytest

from g6.completion_certificate import trusted
from g6.core.errors import ISOLATION_UNAVAILABLE
from g6.lean import search
from tests.lean.test_certk_fu3_repair2 import copies

ENTRY = ("checker", "run", "run_certificate", "check_proof", "search")
SECRET = "fixturesecret"


def rooted_reason(kind):
    """Build every rooted input at runtime so source path guards stay effective."""
    slash, backslash, drive = "/", chr(92), "X" + ":"
    component = {
        "space": "Fixture fixturesecret",
        "two-spaces": "Fixture Middle fixturesecret",
        "apostrophe": "O'fixturesecret",
        "comma": "Fixture,fixturesecret",
        "semicolon": "Fixture;fixturesecret",
        "parenthesis": "Fixture(fixturesecret)",
        "equals": "Fixture=fixturesecret",
        "bracket": "Fixture[fixturesecret]",
    }
    if kind in component:
        path = backslash.join((drive, "data", component[kind]))
    elif kind == "forward-space":
        path = slash.join((drive, "data", component["space"]))
    elif kind.startswith("unc-"):
        sep = backslash if kind == "unc-backslash" else slash
        path = sep * 2 + sep.join(("fixturehost", "fixtureshare", component["space"], "bin"))
        if kind == "unc-mixed":
            path = slash + backslash + backslash.join(("fixturehost", "fixtureshare", component["space"]))
    elif kind.startswith("dollar-"):
        variable = {"dollar-home": "$HOME", "dollar-braced": "${HOME}",
                    "dollar-profile": "$USERPROFILE"}[kind]
        path = slash.join((variable, SECRET, "bin"))
    elif kind == "percent-profile":
        path = backslash.join(("%USERPROFILE%", SECRET))
    elif kind.startswith("dotdot-"):
        sep = slash if kind == "dotdot-posix" else backslash
        path = sep.join(("..",) * 8 + ("data", SECRET, "bin"))
    elif kind == "fullwidth-solidus":
        path = chr(0xFF0F).join(("", "ho" + "me", SECRET))
    elif kind.startswith("glued-"):
        sep = backslash if kind == "glued-backslash" else slash
        path = "\u30d5\u30a9\u30eb\u30c0" + sep.join(("", "data", SECRET, "bin"))
    else:
        raise AssertionError(kind)
    return "cannot read " + path


KINDS = ("space", "two-spaces", "apostrophe", "comma", "semicolon", "parenthesis", "equals", "bracket",
         "forward-space", "unc-backslash", "unc-forward", "unc-mixed", "dollar-home", "dollar-braced",
         "dollar-profile", "percent-profile", "dotdot-posix", "dotdot-windows", "fullwidth-solidus",
         "glued-posix", "glued-backslash")


def public_copies(entry, reason, tmp_path, monkeypatch):
    texts = copies("run" if entry == "search" else entry, reason, tmp_path, monkeypatch)
    if entry == "search":
        result = search.prove("True", tactics=search.CORE_TACTICS[:1], budget=1).model_dump()
        assert result["candidates"]
        assert all(c["code"] == ISOLATION_UNAVAILABLE for c in result["candidates"])
        return [c["reason"] for c in result["candidates"]]
    return texts


@pytest.mark.parametrize("entry", ENTRY)
@pytest.mark.parametrize("kind", KINDS)
def test_rooted_field_hides_every_component(entry, kind, tmp_path, monkeypatch):
    for text in public_copies(entry, rooted_reason(kind), tmp_path, monkeypatch):
        assert SECRET not in text.lower(), text
        assert "fixturehost" not in text and "fixtureshare" not in text, text
        assert f"[{ISOLATION_UNAVAILABLE}]" in text and "Lean was not run" in text
        body = text.removeprefix(ISOLATION_UNAVAILABLE + ": ")
        assert body.isascii() and len(body) <= (300 if entry == "search" else 400)
        json.loads('"' + body + '"')


@pytest.mark.parametrize("entry", ENTRY)
@pytest.mark.parametrize("quote", ['"', "'", "`"])
def test_only_the_opening_quote_can_end_a_path_field(entry, quote, tmp_path, monkeypatch):
    reason = "before " + quote + rooted_reason("comma") + quote + " after\nnext line"
    for text in public_copies(entry, reason, tmp_path, monkeypatch):
        assert SECRET not in text
        assert "before" in text and "after" in text and "next line" in text


@pytest.mark.parametrize("entry", ENTRY)
def test_unquoted_path_consumes_punctuation_and_prose_to_newline(entry, tmp_path, monkeypatch):
    reason = rooted_reason("apostrophe") + " suffix-secret,;=[]()\nnext line [G6_E_SYNTHETIC]"
    for text in public_copies(entry, reason, tmp_path, monkeypatch):
        assert SECRET not in text and "suffix-secret" not in text
        assert "next line" in text and "G6_E_SYNTHETIC" in text


@pytest.mark.parametrize("entry", ENTRY)
def test_codes_survive_inside_the_masked_tail(entry, tmp_path, monkeypatch):
    reason = rooted_reason("space") + " [G6_E_SYNTHETIC] suffix-secret"
    for text in public_copies(entry, reason, tmp_path, monkeypatch):
        assert SECRET not in text and "suffix-secret" not in text
        assert "G6_E_SYNTHETIC" in text and "Lean was not run" in text


@pytest.mark.parametrize("entry", ENTRY)
def test_home_after_an_exact_root_withholds_the_whole_field(entry, tmp_path, monkeypatch):
    reason = rooted_reason("space") + " ~fixturesecret"
    for text in public_copies(entry, reason, tmp_path, monkeypatch):
        assert SECRET not in text and "cannot read" not in text
        assert "G6_E_DIAGNOSTIC_PATH_WITHHELD" in text and "g6 doctor" in text
        assert f"[{ISOLATION_UNAVAILABLE}]" in text and "Lean was not run" in text


@pytest.mark.parametrize("entry", ENTRY)
@pytest.mark.parametrize("home", ["~", "~" + SECRET + "/x", "~/" + SECRET + "/x",
                                 "~" + chr(92) + SECRET + chr(92) + "x"],
                         ids=["bare", "named", "slash", "backslash"])
def test_mid_sentence_home_keeps_prefix_and_masks_the_field(entry, home, tmp_path, monkeypatch):
    reason = "cannot read " + home + " suffix-secret"
    for text in public_copies(entry, reason, tmp_path, monkeypatch):
        assert text.endswith("cannot read <path>")
        assert SECRET not in text and "suffix-secret" not in text and "~" not in text
        assert "G6_E_DIAGNOSTIC_PATH_WITHHELD" not in text
        assert f"[{ISOLATION_UNAVAILABLE}]" in text and "Lean was not run" in text


@pytest.mark.parametrize("quote", ['"', "'", "`"])
def test_named_home_stops_only_at_its_opening_quotes_mate(quote):
    reason = "before " + quote + "opened ~" + SECRET + " other,;=[]()" + quote + " after"
    text = trusted.format_detail("compiler", "broken", reason)
    expected = "compiler: `broken`: before " + quote + "opened <path>" + quote + " after"
    assert text == expected.replace('"', r'\"')
    assert SECRET not in text


def test_named_home_stops_at_newline():
    text = trusted.format_detail("compiler", "broken", "opened ~" + SECRET + " tail\nnext line")
    assert text == "compiler: `broken`: opened <path>\\nnext line"
    assert SECRET not in text


def test_tilde_inside_a_word_is_unchanged():
    assert trusted.format_detail("compiler", "broken", "before a~b after") == (
        "compiler: `broken`: before a~b after")


@pytest.mark.parametrize("entry", ENTRY)
@pytest.mark.parametrize("separator", ["/", chr(92)], ids=["slash", "backslash"])
def test_short_name_tilde_masks_from_word_start_to_field_end(entry, separator, tmp_path, monkeypatch):
    reason = "cannot read FIXTUR~1" + separator + SECRET + " suffix-secret"
    for text in public_copies(entry, reason, tmp_path, monkeypatch):
        assert text.endswith("cannot read <path>"), text
        assert "FIXTUR" not in text and SECRET not in text and "suffix-secret" not in text
        assert "G6_E_DIAGNOSTIC_PATH_WITHHELD" not in text


@pytest.mark.parametrize("quote", ['"', "'", "`"])
@pytest.mark.parametrize("separator", ["/", chr(92)], ids=["slash", "backslash"])
def test_short_name_tilde_stops_at_the_opening_quotes_mate(quote, separator):
    reason = "before " + quote + "opened FIXTUR~1" + separator + SECRET + " tail" + quote + " after"
    text = trusted.format_detail("compiler", "broken", reason)
    assert json.loads('"' + text + '"') == "compiler: `broken`: before " + quote + "opened <path>" + quote + " after"


@pytest.mark.parametrize("separator", ["/", chr(92)], ids=["slash", "backslash"])
def test_short_name_tilde_stops_at_newline(separator):
    reason = "opened FIXTUR~1" + separator + SECRET + " tail\nnext line"
    assert trusted.format_detail("compiler", "broken", reason) == (
        "compiler: `broken`: opened <path>\\nnext line")


@pytest.mark.parametrize("word", ["FIXTUR~1", "a~b", "a~b c/d"])
def test_tilde_word_without_a_separator_is_unchanged(word):
    assert trusted.format_detail("compiler", "broken", "before " + word + " after") == (
        "compiler: `broken`: before " + word + " after")
