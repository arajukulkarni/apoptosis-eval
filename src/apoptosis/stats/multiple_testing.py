"""Multiple-testing correction procedures (Holm-Bonferroni)."""

from __future__ import annotations

import math
from collections.abc import Sequence


def holm_bonferroni(
    p_values: Sequence[float], alpha: float = 0.05
) -> tuple[list[float], list[bool]]:
    """Compute Holm-Bonferroni step-down adjusted p-values and rejection flags.

    Preserves the input order of ``p_values``.
    """
    m = len(p_values)
    if m == 0:
        return [], []

    for idx, p in enumerate(p_values):
        if math.isnan(p) or p < 0.0 or p > 1.0:
            raise ValueError(f"Invalid p-value at index {idx}: {p}. Expected float in [0.0, 1.0].")

    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    rejected = [False] * m

    running_max = 0.0
    still_rejecting = True
    for rank, orig_idx in enumerate(order):
        k = rank + 1
        raw_p = float(p_values[orig_idx])
        threshold = alpha / (m - k + 1)
        if still_rejecting and raw_p <= threshold:
            rejected[orig_idx] = True
        else:
            still_rejecting = False

        adj_p = min(1.0, (m - k + 1) * raw_p)
        running_max = max(running_max, adj_p)
        adjusted[orig_idx] = running_max

    return adjusted, rejected
