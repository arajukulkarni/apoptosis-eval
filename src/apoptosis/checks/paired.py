"""Paired superiority, cold-start, and human-annotation release-gate tests."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
import pandas as pd  # type: ignore[import-untyped]

from apoptosis.checks.decision import decide_superiority_verdict
from apoptosis.models import ComparisonConfig, ComparisonResult
from apoptosis.stats.bootstrap import compute_paired_bootstrap_stats
from apoptosis.stats.power import compute_mde_from_se

_PAIRWISE_PREFERENCE_MAP: dict[str, tuple[float, float]] = {
    "challenger": (0.0, 1.0),
    "champion": (1.0, 0.0),
    "tie": (0.5, 0.5),
}


def parse_pairwise_preferences(
    series: Sequence[Any] | pd.Series,
) -> tuple[list[float], list[float]]:
    """Convert pairwise human preference labels into numeric (champion, challenger) scores."""
    champ_scores: list[float] = []
    chal_scores: list[float] = []
    for raw_pref in series:
        key = str(raw_pref).strip().lower()
        if key not in _PAIRWISE_PREFERENCE_MAP:
            raise ValueError(
                f"Invalid pairwise preference '{raw_pref}'. "
                f"Expected one of {sorted(_PAIRWISE_PREFERENCE_MAP)}."
            )
        c_val, ch_val = _PAIRWISE_PREFERENCE_MAP[key]
        champ_scores.append(c_val)
        chal_scores.append(ch_val)
    return champ_scores, chal_scores


def _normalize_exact_match_value(value: Any) -> str | None:
    """Normalize a scalar label to text, returning None for None/NaN."""
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, (float, np.floating)):
        fval = float(value)
        if math.isnan(fval):
            return None
        if fval.is_integer():
            return str(int(fval))
        return str(fval)
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    return str(value).strip()


def default_exact_match_scorer(model_output: Any, human_annotation: Any) -> float:
    """Return 1.0 if model_output matches human_annotation (text-normalized), else 0.0."""
    norm_out = _normalize_exact_match_value(model_output)
    norm_ann = _normalize_exact_match_value(human_annotation)
    if norm_out is None or norm_ann is None:
        return 0.0
    return 1.0 if norm_out == norm_ann else 0.0


def align_paired_series(
    champion_scores: Sequence[float] | np.ndarray | pd.Series,
    challenger_scores: Sequence[float] | np.ndarray | pd.Series,
) -> tuple[Sequence[float] | np.ndarray, Sequence[float] | np.ndarray]:
    """Align champion and challenger pd.Series by index if both are Series."""
    if isinstance(champion_scores, pd.Series) and isinstance(challenger_scores, pd.Series):
        if champion_scores.index.equals(challenger_scores.index):
            return champion_scores.to_numpy(), challenger_scores.to_numpy()
        if len(champion_scores) != len(challenger_scores) or set(champion_scores.index) != set(
            challenger_scores.index
        ):
            raise ValueError(
                "champion_scores and challenger_scores Series indices do not match."
            )
        if champion_scores.index.has_duplicates or challenger_scores.index.has_duplicates:
            raise ValueError(
                "champion_scores and challenger_scores have misaligned duplicate indices."
            )
        aligned_chal = challenger_scores.loc[champion_scores.index]
        return champion_scores.to_numpy(), aligned_chal.to_numpy()
    return champion_scores, challenger_scores


def run_paired_comparison_test(
    champion_scores: Sequence[float] | np.ndarray | pd.Series,
    challenger_scores: Sequence[float] | np.ndarray | pd.Series,
    config: ComparisonConfig | None = None,
) -> ComparisonResult:
    """Run paired Champion vs. Challenger statistical test and return gated ComparisonResult."""
    cfg = config or ComparisonConfig()
    aligned_champ, aligned_chal = align_paired_series(champion_scores, challenger_scores)
    stats = compute_paired_bootstrap_stats(
        list(aligned_champ) if not isinstance(aligned_champ, np.ndarray) else aligned_champ,
        list(aligned_chal) if not isinstance(aligned_chal, np.ndarray) else aligned_chal,
        alpha=cfg.alpha,
        n_bootstrap=cfg.n_bootstrap,
        higher_is_better=cfg.higher_is_better,
        seed=cfg.seed,
    )
    significant = stats.p_value < cfg.alpha
    verdict, reason = decide_superiority_verdict(
        mean_diff=stats.mean_diff,
        p_value=stats.p_value,
        cohens_dz=stats.cohens_dz,
        significant=significant,
        cfg=cfg,
    )
    mde = compute_mde_from_se(
        stats.standard_error,
        alpha=cfg.alpha,
        power=cfg.power,
        n_tests=1,
        n=stats.n,
    )
    warnings: list[str] = []
    if cfg.min_n is not None and stats.n < cfg.min_n:
        warnings.append(
            f"Small sample size (n={stats.n} < min_n={cfg.min_n}): result may be fragile."
        )
    return ComparisonResult(
        metric_name=cfg.metric_name,
        n=stats.n,
        champion_mean=stats.champion_mean,
        challenger_mean=stats.challenger_mean,
        mean_diff=stats.mean_diff,
        std_diff=stats.std_diff,
        standard_error=stats.standard_error,
        ci_lower=stats.ci_lower,
        ci_upper=stats.ci_upper,
        confidence_level=stats.confidence_level,
        p_value=stats.p_value,
        cohens_dz=stats.cohens_dz,
        significant=significant,
        verdict=verdict,
        reason=reason,
        mde=mde,
        warnings=warnings,
    )


def run_cold_start_test(
    scores: Sequence[float] | np.ndarray,
    target_floor: float,
    config: ComparisonConfig | None = None,
) -> ComparisonResult:
    """Evaluate a single model's scores against a fixed quality floor T."""
    baseline = [float(target_floor)] * len(scores)
    return run_paired_comparison_test(baseline, scores, config=config)


def run_human_annotation_test(
    records: pd.DataFrame | Sequence[dict[str, Any]],
    *,
    champion_col: str = "champion_output",
    challenger_col: str = "challenger_output",
    annotation_col: str = "human_annotation",
    scorer: Callable[[Any, Any], float] | None = None,
    config: ComparisonConfig | None = None,
) -> ComparisonResult:
    """Score Champion and Challenger outputs against human annotations and run paired test."""
    df = records if isinstance(records, pd.DataFrame) else pd.DataFrame(records)
    if annotation_col not in df.columns:
        raise ValueError(f"Missing required column '{annotation_col}' in records.")

    has_champ = champion_col in df.columns
    has_chal = challenger_col in df.columns
    if has_champ != has_chal:
        missing_col = challenger_col if has_champ else champion_col
        raise ValueError(
            f"Missing required model column '{missing_col}' for paired human annotation test."
        )

    score_fn = scorer or default_exact_match_scorer
    if has_champ and has_chal:
        champ_scores = [
            float(score_fn(out, ann))
            for out, ann in zip(df[champion_col], df[annotation_col], strict=True)
        ]
        chal_scores = [
            float(score_fn(out, ann))
            for out, ann in zip(df[challenger_col], df[annotation_col], strict=True)
        ]
        return run_paired_comparison_test(champ_scores, chal_scores, config=config)

    champ_scores, chal_scores = parse_pairwise_preferences(df[annotation_col])
    return run_paired_comparison_test(champ_scores, chal_scores, config=config)


# Backward-compatible aliases
compare_paired_scores = run_paired_comparison_test
compare_with_human_annotations = run_human_annotation_test
