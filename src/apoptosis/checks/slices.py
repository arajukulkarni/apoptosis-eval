"""Slice-level regression test using Holm-Bonferroni multiple-testing correction."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd  # type: ignore[import-untyped]
from pydantic import BaseModel, Field

from apoptosis.checks.paired import align_paired_series, run_paired_comparison_test
from apoptosis.models import ComparisonConfig, ComparisonResult, GateVerdict
from apoptosis.stats.multiple_testing import holm_bonferroni
from apoptosis.stats.power import compute_mde_from_se


class SliceComparison(BaseModel):
    """Statistical comparison result for a single subgroup/slice."""

    slice_name: str
    result: ComparisonResult
    adjusted_p_value: float
    regressed: bool
    mde: float = 0.0
    verdict: GateVerdict = GateVerdict.SHIP
    note: str = ""


class SliceReport(BaseModel):
    """Aggregated Holm-Bonferroni & non-inferiority report across all slices."""

    slices: list[SliceComparison]
    regressed_slices: list[str]
    inconclusive_slices: list[str] = Field(default_factory=list)
    skipped_slices: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    verdict: GateVerdict
    reason: str


class SliceRegressionChecker:
    """Checker for subgroup/slice-level regressions with Holm-Bonferroni & non-inferiority."""

    def __init__(
        self,
        slice_labels: Sequence[object] | pd.Series,
        champion_scores: Sequence[float] | np.ndarray,
        challenger_scores: Sequence[float] | np.ndarray,
        config: ComparisonConfig | None = None,
        margin: float | None = None,
    ) -> None:
        """Initialize the slice checker with labels, paired scores, config, and margin."""
        self.slice_labels = slice_labels
        self.champion_scores = champion_scores
        self.challenger_scores = challenger_scores
        self.cfg = config or ComparisonConfig()
        resolved_margin = (
            float(margin)
            if margin is not None
            else float(getattr(self.cfg, "non_inferiority_margin", 0.05))
        )
        if resolved_margin < 0.0:
            raise ValueError(f"Non-inferiority margin must be >= 0.0, got {resolved_margin}.")
        self.margin = resolved_margin

    def _validate_and_group(self) -> tuple[np.ndarray, np.ndarray, dict[str, list[int]]]:
        """Validate equal input lengths, align Series indices, and group by slice label."""
        raw_labels = self.slice_labels
        if isinstance(raw_labels, pd.Series) and isinstance(self.champion_scores, pd.Series):
            if not raw_labels.index.equals(self.champion_scores.index):
                if len(raw_labels) != len(self.champion_scores) or set(raw_labels.index) != set(
                    self.champion_scores.index
                ):
                    raise ValueError(
                        "slice_labels and champion_scores Series indices do not match."
                    )
                if raw_labels.index.has_duplicates or self.champion_scores.index.has_duplicates:
                    raise ValueError(
                        "slice_labels and champion_scores have misaligned duplicate indices."
                    )
                raw_labels = raw_labels.loc[self.champion_scores.index]

        aligned_champ, aligned_chal = align_paired_series(
            self.champion_scores, self.challenger_scores
        )
        labels = list(raw_labels)
        champ = np.asarray(aligned_champ, dtype=np.float64)
        chal = np.asarray(aligned_chal, dtype=np.float64)

        if not (len(labels) == champ.shape[0] == chal.shape[0]):
            raise ValueError(
                "slice_labels, champion_scores, and challenger_scores must have equal length."
            )

        raw_grouped: dict[tuple[type[Any], Any], list[int]] = {}
        for idx, raw_lbl in enumerate(labels):
            lbl = raw_lbl.item() if isinstance(raw_lbl, np.generic) else raw_lbl
            if lbl is None or lbl is pd.NA or lbl is pd.NaT:
                raise ValueError("Slice labels cannot contain None or NA values.")
            if isinstance(lbl, float) and math.isnan(lbl):
                raise ValueError("Slice labels cannot contain NaN values.")
            if isinstance(lbl, str) and not lbl.strip():
                raise ValueError("Slice labels cannot contain empty or whitespace-only strings.")
            raw_grouped.setdefault((type(lbl), lbl), []).append(idx)

        str_counts: dict[str, int] = {}
        for _, lbl in raw_grouped:
            s = str(lbl)
            str_counts[s] = str_counts.get(s, 0) + 1

        grouped_indices: dict[str, list[int]] = {}
        for (lbl_type, lbl), idxs in raw_grouped.items():
            s = str(lbl)
            slice_name = f"{s} ({lbl_type.__name__})" if str_counts[s] > 1 else s
            grouped_indices[slice_name] = idxs
        return champ, chal, grouped_indices

    def _partition_slices(
        self,
        grouped_indices: dict[str, list[int]],
    ) -> tuple[list[tuple[str, list[int]]], list[str], list[str], list[str]]:
        """Partition slices by min_slice_n and apply small_slice_policy."""
        min_slice_n = self.cfg.min_slice_n
        policy = self.cfg.small_slice_policy

        eligible: list[tuple[str, list[int]]] = []
        small_names: list[str] = []
        other_idxs: list[int] = []
        for name, idxs in grouped_indices.items():
            if len(idxs) >= min_slice_n:
                eligible.append((name, idxs))
            else:
                small_names.append(name)
                other_idxs.extend(idxs)

        inconclusive_slices: list[str] = []
        skipped_slices: list[str] = []
        warnings: list[str] = []

        if small_names:
            if policy == "inconclusive":
                inconclusive_slices.extend(small_names)
                warnings.append(
                    f"{len(small_names)} slice(s) below min_slice_n={min_slice_n}: "
                    "use a coarser slice_col, define a slice hierarchy, or set small_slice_policy."
                )
            elif policy == "merge_other":
                if len(other_idxs) >= min_slice_n:
                    eligible.append(("__other__", other_idxs))
                else:
                    inconclusive_slices.append("__other__")
                    warnings.append(
                        f"Pooled '__other__' slice (from {len(small_names)} small slice(s)) "
                        f"has n={len(other_idxs)} < min_slice_n={min_slice_n}."
                    )
            elif policy == "warn_skip":
                skipped_slices.extend(small_names)
                warnings.append(
                    f"{len(small_names)} slice(s) unverified (n < {min_slice_n}): {small_names}."
                )

        if not eligible and not inconclusive_slices:
            raise ValueError(f"No slices had at least {min_slice_n} paired observations.")
        return eligible, inconclusive_slices, skipped_slices, warnings

    def _run_per_slice_tests(
        self,
        champ: np.ndarray,
        chal: np.ndarray,
        eligible_slices: list[tuple[str, list[int]]],
    ) -> list[tuple[str, ComparisonResult]]:
        """Run paired comparison tests for each eligible slice at alpha_eff = alpha / m."""
        m = len(eligible_slices)
        if m == 0:
            return []
        alpha_eff = self.cfg.alpha / m
        slice_cfg = self.cfg.model_copy(update={"alpha": alpha_eff})
        per_slice: list[tuple[str, ComparisonResult]] = []
        for name, idxs in eligible_slices:
            res = run_paired_comparison_test(champ[idxs], chal[idxs], config=slice_cfg)
            per_slice.append((name, res))
        return per_slice

    def _apply_holm_and_non_inferiority(
        self,
        per_slice: list[tuple[str, ComparisonResult]],
    ) -> tuple[list[SliceComparison], list[str], list[str]]:
        """Apply Holm-Bonferroni correction and 3-way non-inferiority rule per slice."""
        if not per_slice:
            return [], [], []
        m = len(per_slice)
        raw_ps = [res.p_value for _, res in per_slice]
        adj_ps, _ = holm_bonferroni(raw_ps, alpha=self.cfg.alpha)

        slice_results: list[SliceComparison] = []
        regressed_names: list[str] = []
        inconclusive_names: list[str] = []
        threshold = -self.margin

        for (name, res), adj_p in zip(per_slice, adj_ps, strict=True):
            mde = compute_mde_from_se(
                res.standard_error,
                alpha=self.cfg.alpha,
                power=self.cfg.power,
                n_tests=m,
                n=res.n,
            )
            if res.ci_upper < threshold:
                slice_verdict = GateVerdict.DO_NOT_SHIP
                is_regressed = True
                note = (
                    f"regressed (CI=[{res.ci_lower:+.4f}, {res.ci_upper:+.4f}], "
                    f"adj_p={adj_p:.4f})"
                )
                regressed_names.append(name)
            elif res.ci_lower > threshold and (self.margin == 0.0 or mde <= self.margin):
                slice_verdict = GateVerdict.SHIP
                is_regressed = False
                note = ""
            else:
                slice_verdict = GateVerdict.INCONCLUSIVE
                is_regressed = False
                note = f"can't rule out drops up to {mde:.2f}"
                inconclusive_names.append(name)

            slice_results.append(
                SliceComparison(
                    slice_name=name,
                    result=res,
                    adjusted_p_value=adj_p,
                    regressed=is_regressed,
                    mde=mde,
                    verdict=slice_verdict,
                    note=note,
                )
            )
        return slice_results, regressed_names, inconclusive_names

    def run(self) -> SliceReport:
        """Execute slice-level regression and non-inferiority testing and return a SliceReport."""
        champ, chal, grouped = self._validate_and_group()
        eligible, small_inconclusive, skipped, warnings = self._partition_slices(grouped)
        per_slice = self._run_per_slice_tests(champ, chal, eligible)
        slice_results, regressed_names, ni_inconclusive = self._apply_holm_and_non_inferiority(
            per_slice
        )
        inconclusive_all = small_inconclusive + ni_inconclusive

        if regressed_names:
            return SliceReport(
                slices=slice_results,
                regressed_slices=regressed_names,
                inconclusive_slices=inconclusive_all,
                skipped_slices=skipped,
                warnings=warnings,
                verdict=GateVerdict.DO_NOT_SHIP,
                reason=(
                    "Slice regression detected in slice(s): "
                    f"{regressed_names}."
                ),
            )
        if inconclusive_all:
            return SliceReport(
                slices=slice_results,
                regressed_slices=[],
                inconclusive_slices=inconclusive_all,
                skipped_slices=skipped,
                warnings=warnings,
                verdict=GateVerdict.INCONCLUSIVE,
                reason=(
                    "Slice non-inferiority inconclusive for slice(s): "
                    f"{inconclusive_all}."
                ),
            )
        return SliceReport(
            slices=slice_results,
            regressed_slices=[],
            inconclusive_slices=[],
            skipped_slices=skipped,
            warnings=warnings,
            verdict=GateVerdict.SHIP,
            reason=f"All {len(slice_results)} slice(s) passed non-inferiority.",
        )


def run_slice_regression_test(
    slice_labels: Sequence[object] | pd.Series,
    champion_scores: Sequence[float] | np.ndarray,
    challenger_scores: Sequence[float] | np.ndarray,
    config: ComparisonConfig | None = None,
    margin: float | None = None,
) -> SliceReport:
    """Run paired comparisons per slice with Holm-Bonferroni and non-inferiority checks."""
    return SliceRegressionChecker(
        slice_labels,
        champion_scores,
        challenger_scores,
        config=config,
        margin=margin,
    ).run()


# Backward-compatible alias
evaluate_slices = run_slice_regression_test
