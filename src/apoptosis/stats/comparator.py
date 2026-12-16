"""Paired p-value comparator for Champion vs. Challenger with human annotations."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
import pandas as pd  # type: ignore[import-untyped]

from apoptosis.models import ComparisonConfig, ComparisonResult, GateVerdict
from apoptosis.utils.seeding import derive_seed


def _to_validated_array(values: Sequence[float] | np.ndarray, name: str) -> np.ndarray:
    """Convert sequence to a finite 1D float64 numpy array."""
    arr = np.asarray(values, dtype=np.float64)
    if arr.ndim != 1:
        raise ValueError(f"{name} must be 1-dimensional, got shape {arr.shape}.")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} contains NaN or Inf values.")
    return arr


def compare_paired_scores(
    champion_scores: Sequence[float] | np.ndarray,
    challenger_scores: Sequence[float] | np.ndarray,
    config: ComparisonConfig | None = None,
) -> ComparisonResult:
    """Compare paired Champion and Challenger scores and return SE, CI, p-value, and verdict.

    Positive ``mean_diff`` and ``cohens_dz`` always indicate Challenger improvement over
    Champion (differences are negated automatically when ``config.higher_is_better`` is False).
    """
    cfg = config or ComparisonConfig()
    champ = _to_validated_array(champion_scores, "champion_scores")
    chal = _to_validated_array(challenger_scores, "challenger_scores")

    if champ.shape[0] != chal.shape[0]:
        raise ValueError(
            f"Length mismatch: champion_scores ({champ.shape[0]}) != "
            f"challenger_scores ({chal.shape[0]})."
        )
    n = int(champ.shape[0])
    if n < 2:
        raise ValueError(f"At least 2 paired observations are required, got n={n}.")

    diff = (chal - champ) if cfg.higher_is_better else (champ - chal)
    mean_diff = float(np.mean(diff))
    std_diff = float(np.std(diff, ddof=1))
    standard_error = std_diff / math.sqrt(n)

    if std_diff == 0.0:
        cohens_dz = 0.0 if mean_diff == 0.0 else math.copysign(math.inf, mean_diff)
        ci_lower = mean_diff
        ci_upper = mean_diff
        p_value = 1.0 if mean_diff == 0.0 else 1.0 / (cfg.n_bootstrap + 1)
    else:
        cohens_dz = mean_diff / std_diff
        seed = cfg.seed if cfg.seed is not None else derive_seed(diff)
        rng = np.random.default_rng(seed)
        idx = rng.integers(0, n, size=(cfg.n_bootstrap, n))

        boot_means = diff[idx].mean(axis=1)
        q_lo = 100.0 * (cfg.alpha / 2.0)
        q_hi = 100.0 * (1.0 - cfg.alpha / 2.0)
        ci_lower, ci_upper = (float(x) for x in np.percentile(boot_means, [q_lo, q_hi]))

        # Null-shifted bootstrap: center differences at 0 so H0: mu_d = 0 holds.
        null_diff = diff - mean_diff
        null_means = null_diff[idx].mean(axis=1)
        exceed_count = int(np.sum(np.abs(null_means) >= abs(mean_diff)))
        p_value = (1 + exceed_count) / (cfg.n_bootstrap + 1)

    significant = p_value < cfg.alpha
    verdict, reason = _decide_verdict(
        mean_diff=mean_diff,
        p_value=p_value,
        cohens_dz=cohens_dz,
        significant=significant,
        cfg=cfg,
    )

    return ComparisonResult(
        metric_name=cfg.metric_name,
        n=n,
        champion_mean=float(np.mean(champ)),
        challenger_mean=float(np.mean(chal)),
        mean_diff=mean_diff,
        std_diff=std_diff,
        standard_error=standard_error,
        ci_lower=ci_lower,
        ci_upper=ci_upper,
        confidence_level=1.0 - cfg.alpha,
        p_value=p_value,
        cohens_dz=cohens_dz,
        significant=significant,
        verdict=verdict,
        reason=reason,
    )


def _decide_verdict(
    *,
    mean_diff: float,
    p_value: float,
    cohens_dz: float,
    significant: bool,
    cfg: ComparisonConfig,
) -> tuple[GateVerdict, str]:
    """Determine preliminary Go/No-Go verdict and human-readable explanation."""
    if not significant:
        return (
            GateVerdict.DO_NOT_SHIP,
            f"No statistically significant difference (p={p_value:.4f} >= alpha={cfg.alpha}).",
        )
    if mean_diff <= 0.0:
        return (
            GateVerdict.DO_NOT_SHIP,
            f"Challenger regressed vs. Champion (mean_diff={mean_diff:.4f}, p={p_value:.4f}).",
        )
    if mean_diff < cfg.min_mean_diff:
        return (
            GateVerdict.DO_NOT_SHIP,
            f"Mean improvement ({mean_diff:.4f}) is below min_mean_diff ({cfg.min_mean_diff}).",
        )
    if cohens_dz < cfg.min_effect_size:
        return (
            GateVerdict.DO_NOT_SHIP,
            f"Effect size (dz={cohens_dz:.4f}) is below min_effect_size ({cfg.min_effect_size}).",
        )
    return (
        GateVerdict.SHIP,
        f"Challenger significantly outperforms Champion "
        f"(mean_diff={mean_diff:+.4f}, p={p_value:.4f}, dz={cohens_dz:.4f}).",
    )


def default_exact_match_scorer(model_output: Any, human_annotation: Any) -> float:
    """Return 1.0 if model_output matches human_annotation (string-normalized), else 0.0."""
    if isinstance(model_output, str) and isinstance(human_annotation, str):
        return 1.0 if model_output.strip() == human_annotation.strip() else 0.0
    return 1.0 if model_output == human_annotation else 0.0


def compare_with_human_annotations(
    records: pd.DataFrame | Sequence[dict[str, Any]],
    *,
    champion_col: str = "champion_output",
    challenger_col: str = "challenger_output",
    annotation_col: str = "human_annotation",
    scorer: Callable[[Any, Any], float] | None = None,
    config: ComparisonConfig | None = None,
) -> ComparisonResult:
    """Score Champion and Challenger outputs against human annotations and run paired comparison.

    Supports either:
    - Reference-based evaluation: ``scorer(model_output, human_annotation) -> float``
      (defaults to exact match ``1.0`` / ``0.0``).
    - Pairwise human preference when ``champion_col``/``challenger_col`` are omitted or when
      ``annotation_col`` holds ``"challenger"``, ``"champion"``, or ``"tie"`` and ``scorer``
      is None and the output columns are absent.
    """
    df = records if isinstance(records, pd.DataFrame) else pd.DataFrame(records)
    if annotation_col not in df.columns:
        raise ValueError(f"Missing required column '{annotation_col}' in records.")

    score_fn = scorer or default_exact_match_scorer
    if champion_col in df.columns and challenger_col in df.columns:
        champ_scores = [
            float(score_fn(out, ann))
            for out, ann in zip(df[champion_col], df[annotation_col], strict=True)
        ]
        chal_scores = [
            float(score_fn(out, ann))
            for out, ann in zip(df[challenger_col], df[annotation_col], strict=True)
        ]
        return compare_paired_scores(champ_scores, chal_scores, config=config)

    # Pairwise human preference fallback:
    # "challenger" -> (0, 1), "champion" -> (1, 0), "tie" -> (0.5, 0.5)
    pref_map = {
        "challenger": (0.0, 1.0),
        "champion": (1.0, 0.0),
        "tie": (0.5, 0.5),
    }
    champ_scores = []
    chal_scores = []
    for raw_pref in df[annotation_col]:
        key = str(raw_pref).strip().lower()
        if key not in pref_map:
            raise ValueError(
                f"Invalid pairwise preference '{raw_pref}'. Expected one of {sorted(pref_map)}."
            )
        c_val, ch_val = pref_map[key]
        champ_scores.append(c_val)
        chal_scores.append(ch_val)

    return compare_paired_scores(champ_scores, chal_scores, config=config)
