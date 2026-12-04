# Review 4 of PR #32, finding R4-05 (limit to state): two Limit sentences of investigator.py's docstring are narrower
# than the code.
# (a) Line 13 names the over-mask trigger as the root "followed by `/`". The lookahead of 417 accepts anything but a
#     word character, "." or "-" after the root, so "/api" followed by a space, "?", ":" or the end of the text is
#     masked too (and on Windows in any letter case).
# (b) Line 11, "masking finds only the shapes g6.context.redact knows": the investigator masks with ``_seen``, i.e.
#     ``redact.secret_spans`` (scrub's shapes) only. g6.context.redact also knows e-mail addresses, host names and IP
#     addresses (``mask_emails``, ``mask_hosts``; KEPT_TEXT_MASKS); neither is masked in what is sent. The sentence is true read as an upper bound, but it reads as "what redact knows is
#     masked". Each node passes when the code does what the sentence says, or when the sentence names what the code
#     does.
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

WORKSPACE = Path("/var/scratch/g6_repo_copy_abc123")


def doc():
    from g6.harness import investigator as inv

    return " ".join((inv.__doc__ or "").split())


@pytest.mark.parametrize("issue", ["GET /api returns 500", "GET /api?name= returns 500", "it fails at /api"])
def test_finding_a_short_root_not_followed_by_slash_is_masked_beyond_the_stated_limit(kit, issue):
    report = kit.mod.InvestigationReport()
    request = kit.mod._request(SimpleNamespace(repo=Path("/api")), WORKSPACE, issue, "+x = 1\n", "plan", 1, 100.0,
                               report, ({}, [], {}))
    stated = "text that begins with the repository's root path followed by `/` is masked" in doc()
    # observed: "GET [LOCAL PATH] returns 500" while the Limit names only a root followed by "/"
    assert request.data["issue"] == issue or not stated, request.data["issue"]


def test_finding_what_redact_knows_beyond_secrets_is_sent_unmasked(kit):
    from g6.context import redact

    # Home paths are left out on purpose: R2-01 keeps absolute-looking text a person wrote.
    issue = "Reported by alice@example.com; the server at 10.0.0.12 returns 500."
    assert redact.mask_hosts(redact.mask_emails(issue)) != issue   # redact knows these shapes
    report, session = kit.investigate([lambda request: None], issue=issue, max_rounds=1)
    sent = session.requests[0].data["issue"]
    stated = "Limit: masking finds only the shapes g6.context.redact knows." in doc()
    # observed: the issue is sent as written; the Limit names g6.context.redact as a whole
    assert sent != issue or not stated, sent


def test_control_a_secret_shape_is_masked_in_what_is_sent(kit):
    issue = "the key is api_key = abcd1234efgh5678 in settings"
    report, session = kit.investigate([lambda request: None], issue=issue, max_rounds=1)
    assert "abcd1234efgh5678" not in session.requests[0].data["issue"]


def test_control_a_short_root_followed_by_slash_is_masked_as_stated(kit):
    report = kit.mod.InvestigationReport()
    request = kit.mod._request(SimpleNamespace(repo=Path("/api")), WORKSPACE, "GET /api/users", "+x = 1\n", "plan", 1,
                               100.0, report, ({}, [], {}))
    assert request.data["issue"] == "GET [LOCAL PATH]/users"
