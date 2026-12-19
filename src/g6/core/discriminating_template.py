# SPDX-License-Identifier: Apache-2.0
"""Data offered by the kernel selector for a discriminating review check.

The review component re-exports these names; validation and observation stay there.
"""

#: What ``g6_select`` offers to fill and run: one ``change`` check of what the task asks for the case the review
#: reproduced, and two explanations that predict different results of it (``diagnose.WORDS``' own two for an
#: accepted check that fails on the patch).
REQUIREMENT = {"id": "diagnosis", "checks": [],
               "text": "<what the task asks of the case the reproduced failure is about>"}
CHECK = {"id": "discriminate", "requirement_id": "diagnosis", "intent": "change", "file": "tests/test_g6_discriminate.py",
         "source": "<a pytest test of what the task asks for that case, written from the task and not from the patch>",
         "test": "",
         "explanations": [
             {"id": "patch_wrong_for_case", "said": "the patch is wrong for this case",
              "predicts": "unconfirmed_failure"},
             {"id": "check_stale_or_wrong", "said": "the reproduced test expects behaviour the task changes, so the "
                                                    "test is stale or wrong", "predicts": "not_refuted"}]}
TEMPLATE = {"requirements": [REQUIREMENT], "proposed_checks": [CHECK]}
FILL = ["repo", "task", "requirements.0.text", "proposed_checks.0.source"]
SAY = ("Before repairing, tell the explanations apart: fill requirements.0.text with what the task asks of the case the "
       "review reproduced, and proposed_checks.0.source with a pytest test of it written from the task, not the patch "
       "(name your own stated requirement in requirement_id if you have one). Each explanation predicts a different "
       "result of that check; restate them if you see others, each with a different predicts. G6 reads the result "
       "against them in assessment.explanations: consistent with, never the cause.")

