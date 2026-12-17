# SPDX-License-Identifier: Apache-2.0
"""The stable ``G6_E_*`` codes of g6.algorithm_design's replies."""
from __future__ import annotations

INPUT_INVALID = "G6_E_ALGO_INPUT_INVALID"
CATALOGUE = "G6_E_ALGO_CATALOGUE"
ONTOLOGY = "G6_E_ALGO_ONTOLOGY"
PROPOSAL = "G6_E_ALGO_PROPOSAL"
NO_CANDIDATE = "G6_E_ALGO_NO_CANDIDATE"
UNKNOWN_CANDIDATE = "G6_E_ALGO_UNKNOWN_CANDIDATE"
ESTIMATE = "G6_E_ALGO_ESTIMATE"
KERNEL_CHECKED = "G6_E_ALGO_KERNEL_CHECKED"
KERNEL_REFUSED = "G6_E_ALGO_KERNEL_REFUSED"
#: The design mission's step (``autonomous_step``): the caller's candidate passed the frozen tests, failed them (a
#: counterexample the next candidate must address), repeated an earlier candidate, or came after the last attempt.
CANDIDATE_PASSED = "G6_E_ALGO_CANDIDATE_PASSED"
COUNTEREXAMPLE = "G6_E_ALGO_COUNTEREXAMPLE"
CANDIDATE_REPEATED = "G6_E_ALGO_CANDIDATE_REPEATED"
REPAIR_LIMIT = "G6_E_ALGO_REPAIR_LIMIT"

__all__ = ["CANDIDATE_PASSED", "CANDIDATE_REPEATED", "CATALOGUE", "COUNTEREXAMPLE", "ESTIMATE", "INPUT_INVALID",
           "KERNEL_CHECKED", "KERNEL_REFUSED", "NO_CANDIDATE", "ONTOLOGY", "PROPOSAL", "REPAIR_LIMIT", "UNKNOWN_CANDIDATE"]
