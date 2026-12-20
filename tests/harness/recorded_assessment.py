# SPDX-License-Identifier: Apache-2.0
"""Shared stand-in for assessments whose fixture supplies no base observations."""


def no_base_observations(*args, **_):
    # restated (lead ruling, 0.5.1): accept additive assessor context without changing recorded observations.
    return []
