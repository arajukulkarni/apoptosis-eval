"""Slice-level regression test using Holm-Bonferroni multiple-testing correction."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd  # type: ignore[import-untyped]
from pydantic import BaseModel

from apoptosis.checks.paired import run_paired_comparison_test
from apoptosis.models import ComparisonConfig, ComparisonResult, GateVerdict
from apoptosis.stats.multiple_testing import holm_bonferroni


class SliceComparison(BaseModel):
    """Statistical comparison result for a single subgroup/slice."""

    slice_name: str
    result: ComparisonResult
    adjusted_p_value: float
    regressed: bool


class SliceReport(BaseModel):
    """Aggregated Holm-Bonferroni report across all slices."""

    slices: list[SliceComparison]
    regressed_slices: list[str]
    verdict: GateVerdict
    reason: str


def run_slice_regression_test(
    slice_labels: Sequence[object] | pd.Series,
    champion_scores: Sequence[float] | np.ndarray,
    challenger_scores: Sequence[float] | np.ndarray,
    config: ComparisonConfig | None = None,
) -> SliceReport:
    """Run paired comparisons per slice and apply Holm-Bonferroni correction."""
    cfg = config or ComparisonConfig()
    labels = list(slice_labels)
    champ = np.asarray(champion_scores, dtype=np.float64)
    chal = np.asarray(challenger_scores, dtype=np.float64)

    if not (len(labels) == champ.shape[0] == chal.shape[0]):
        raise ValueError(
            "slice_labels, champion_scores, and challenger_scores must have equal length."
        )

    grouped_indices: dict[str, list[int]] = {}
    for idx, lbl in enumerate(labels):
        grouped_indices.setdefault(str(lbl), []).append(idx)

    per_slice: list[tuple[str, ComparisonResult]] = []
    for name, idxs in grouped_indices.items():
        if len(idxs) < 2:
            continue
        res = run_paired_comparison_test(champ[idxs], chal[idxs], config=cfg)
        per_slice.append((name, res))

    if not per_slice:
        raise ValueError("No slices had at least 2 paired observations.")

    raw_ps = [res.p_value for _, res in per_slice]
    adj_ps, rejected = holm_bonferroni(raw_ps, alpha=cfg.alpha)

    slice_results: list[SliceComparison] = []
    regressed_names: list[str] = []
    for (name, res), adj_p, is_rej in zip(per_slice, adj_ps, rejected, strict=True):
        is_regressed = bool(is_rej and res.mean_diff < 0.0)
        if is_regressed:
            regressed_names.append(name)
        slice_results.append(
            SliceComparison(
                slice_name=name,
                result=res,
                adjusted_p_value=adj_p,
                regressed=is_regressed,
            )
        )

    if regressed_names:
        return SliceReport(
            slices=slice_results,
            regressed_slices=regressed_names,
            verdict=GateVerdict.DO_NOT_SHIP,
            reason=(
                f"Holm-Bonferroni detected significant regression in slice(s): {regressed_names}."
            ),
        )
    return SliceReport(
        slices=slice_results,
        regressed_slices=[],
        verdict=GateVerdict.SHIP,
        reason=f"No significant regressions detected across {len(slice_results)} slice(s).",
    )


# Backward-compatible alias
evaluate_slices = run_slice_regression_test
