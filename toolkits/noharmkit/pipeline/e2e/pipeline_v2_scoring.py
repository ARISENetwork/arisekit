"""Medians across a case's rater slots (never an average), with a tie rule for even counts."""
from __future__ import annotations

from typing import Literal

from pipeline.e2e import noharm_p2_loader

TieRule = Literal["less", "more"]
MIN_SLOTS = 3


def _middle(count: int, tie: TieRule, lower_is_less: bool) -> int:
    if count % 2:
        return count // 2
    # Even counts have two middle ranks: pick the less severe or the more severe one.
    return count // 2 - 1 if lower_is_less == (tie == "less") else count // 2


def slot_median_level(levels: list[str], tie: TieRule) -> str:
    ordered = sorted(levels, key=noharm_p2_loader.load().v2.LEVELS.index)
    return ordered[_middle(len(ordered), tie, True)]


def slot_median_value(values: list[float], tie: TieRule) -> float:
    """Less severe means a higher value (recall, precision, F1)."""
    return sorted(values)[_middle(len(values), tie, False)]
