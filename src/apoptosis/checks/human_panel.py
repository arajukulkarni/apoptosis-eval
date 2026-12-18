"""Multi-human panel agreement, outlier detection, and consensus checks (Scenarios 2 & 4)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import pandas as pd  # type: ignore[import-untyped]
from pydantic import BaseModel

from apoptosis.models import GateVerdict
from apoptosis.stats.agreement import AgreementSummary, compute_inter_rater_agreement


class PairwiseRaterAgreement(BaseModel):
    """Pairwise Cohen's kappa agreement between two named raters."""

    rater_a: str
    rater_b: str
    kappa: float


class HumanPanelReport(BaseModel):
    """Release-gate report summarizing multi-human panel agreement and consensus."""

    n_items: int
    n_raters: int
    rater_names: list[str]
    is_numeric: bool
    fleiss_kappa: float
    krippendorff_alpha: float
    primary_agreement_metric: str
    primary_agreement_score: float
    pairwise_kappas: list[PairwiseRaterAgreement]
    mean_rater_kappas: dict[str, float]
    outlier_raters: list[str]
    consensus: list[Any]
    min_rater_agreement: float
    verdict: GateVerdict
    reason: str


def _validate_min_rater_agreement(min_rater_agreement: float) -> None:
    """Validate that min_rater_agreement is finite and within [-1.0, 1.0]."""
    if not math.isfinite(min_rater_agreement) or not (-1.0 <= min_rater_agreement <= 1.0):
        raise ValueError(
            f"min_rater_agreement must be within [-1.0, 1.0], got {min_rater_agreement}."
        )


def decide_human_panel_verdict(
    *,
    agreement_score: float,
    metric_name: str,
    min_rater_agreement: float,
    outlier_raters: list[str],
) -> tuple[GateVerdict, str]:
    """Determine Go/No-Go verdict for a multi-human annotation panel."""
    _validate_min_rater_agreement(min_rater_agreement)
    if math.isnan(agreement_score) or agreement_score < min_rater_agreement:
        score_repr = "NaN" if math.isnan(agreement_score) else f"{agreement_score:.4f}"
        return (
            GateVerdict.DO_NOT_SHIP,
            f"Human panel agreement is below threshold "
            f"({metric_name}={score_repr} < {min_rater_agreement:.4f}); "
            "rubric or raters need alignment before trusting panel labels.",
        )

    if outlier_raters:
        flagged = ", ".join(outlier_raters)
        return (
            GateVerdict.SHIP,
            f"Human panel agreement passed "
            f"({metric_name}={agreement_score:.4f} >= {min_rater_agreement:.4f}); "
            f"flagged outlier raters: {flagged}.",
        )

    return (
        GateVerdict.SHIP,
        f"Human panel agreement passed "
        f"({metric_name}={agreement_score:.4f} >= {min_rater_agreement:.4f}).",
    )


def _is_numeric_dataframe(df: pd.DataFrame) -> bool:
    """Return True if all columns in df have non-boolean numeric dtypes."""
    return len(df.columns) > 0 and all(
        pd.api.types.is_numeric_dtype(dtype) and not pd.api.types.is_bool_dtype(dtype)
        for dtype in df.dtypes
    )


def _prepare_ratings_matrix(
    ratings: pd.DataFrame | Sequence[Sequence[Any]],
    *,
    is_numeric: bool | None,
) -> tuple[list[list[Any]], bool, list[str] | None]:
    """Normalize DataFrame or 2D sequence into a matrix, numeric flag, and column names."""
    if isinstance(ratings, pd.DataFrame):
        resolved_numeric = _is_numeric_dataframe(ratings) if is_numeric is None else is_numeric
        matrix = [
            [None if pd.isna(val) else val for val in row]
            for row in ratings.itertuples(index=False, name=None)
        ]
        default_names = [str(col) for col in ratings.columns]
        return matrix, resolved_numeric, default_names

    resolved_numeric = False if is_numeric is None else is_numeric
    matrix = [list(row) for row in ratings]
    return matrix, resolved_numeric, None


class HumanPanelChecker:
    """Checker for multi-human inter-rater agreement, outlier detection, and consensus."""

    def __init__(
        self,
        ratings: pd.DataFrame | Sequence[Sequence[Any]],
        *,
        rater_names: Sequence[str] | None = None,
        is_numeric: bool | None = None,
        min_rater_agreement: float = 0.4,
        outlier_drop_threshold: float = 0.15,
    ) -> None:
        """Initialize the checker with ratings data and agreement thresholds."""
        self.ratings = ratings
        self.rater_names = rater_names
        self.is_numeric = is_numeric
        self.min_rater_agreement = min_rater_agreement
        self.outlier_drop_threshold = outlier_drop_threshold

    def _resolve_rater_names(
        self,
        n_raters: int,
        default_names: list[str] | None,
    ) -> list[str]:
        """Resolve explicit, DataFrame-derived, or fallback rater names."""
        if self.rater_names is not None:
            resolved = [str(name) for name in self.rater_names]
            if len(resolved) != n_raters:
                raise ValueError(
                    f"rater_names length ({len(resolved)}) must match n_raters ({n_raters})."
                )
            return resolved
        if default_names is not None:
            return default_names
        return [f"rater_{i}" for i in range(n_raters)]

    def _build_report(
        self,
        summary: AgreementSummary,
        resolved_names: list[str],
        resolved_numeric: bool,
    ) -> HumanPanelReport:
        """Build the HumanPanelReport and compute its Go/No-Go verdict."""
        use_alpha = resolved_numeric or math.isnan(summary.fleiss_kappa)
        primary_metric = "krippendorff_alpha" if use_alpha else "fleiss_kappa"
        primary_score = summary.krippendorff_alpha if use_alpha else summary.fleiss_kappa

        pairwise = [
            PairwiseRaterAgreement(
                rater_a=resolved_names[pair.rater_a],
                rater_b=resolved_names[pair.rater_b],
                kappa=pair.kappa,
            )
            for pair in summary.pairwise_kappas
        ]
        mean_kappas = {
            resolved_names[idx]: score for idx, score in enumerate(summary.mean_rater_kappas)
        }
        outliers = [resolved_names[idx] for idx in summary.outlier_raters]

        verdict, reason = decide_human_panel_verdict(
            agreement_score=primary_score,
            metric_name=primary_metric,
            min_rater_agreement=self.min_rater_agreement,
            outlier_raters=outliers,
        )

        return HumanPanelReport(
            n_items=summary.n_items,
            n_raters=summary.n_raters,
            rater_names=resolved_names,
            is_numeric=resolved_numeric,
            fleiss_kappa=summary.fleiss_kappa,
            krippendorff_alpha=summary.krippendorff_alpha,
            primary_agreement_metric=primary_metric,
            primary_agreement_score=primary_score,
            pairwise_kappas=pairwise,
            mean_rater_kappas=mean_kappas,
            outlier_raters=outliers,
            consensus=list(summary.consensus),
            min_rater_agreement=self.min_rater_agreement,
            verdict=verdict,
            reason=reason,
        )

    def run(self) -> HumanPanelReport:
        """Execute inter-rater agreement analysis and return a HumanPanelReport."""
        _validate_min_rater_agreement(self.min_rater_agreement)
        matrix, resolved_numeric, default_names = _prepare_ratings_matrix(
            self.ratings, is_numeric=self.is_numeric
        )
        summary = compute_inter_rater_agreement(
            matrix,
            is_numeric=resolved_numeric,
            outlier_drop_threshold=self.outlier_drop_threshold,
        )
        resolved_names = self._resolve_rater_names(summary.n_raters, default_names)
        return self._build_report(summary, resolved_names, resolved_numeric)


def run_human_panel_check(
    ratings: pd.DataFrame | Sequence[Sequence[Any]],
    *,
    rater_names: Sequence[str] | None = None,
    is_numeric: bool | None = None,
    min_rater_agreement: float = 0.4,
    outlier_drop_threshold: float = 0.15,
) -> HumanPanelReport:
    """Evaluate inter-rater agreement, outlier raters, and consensus for a human panel.

    Works both standalone for 0-model human-panel audits (e.g., passing 3 human rater
    columns directly) and as the panel-reliability gate inside Scenario 2 (2 models +
    2+ humans) and Scenario 4 (1 model + 2+ humans).
    """
    return HumanPanelChecker(
        ratings,
        rater_names=rater_names,
        is_numeric=is_numeric,
        min_rater_agreement=min_rater_agreement,
        outlier_drop_threshold=outlier_drop_threshold,
    ).run()
