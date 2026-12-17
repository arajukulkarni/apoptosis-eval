"""Bootstrap confidence intervals and null-shifted p-value calculations."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from apoptosis.stats.descriptive import (
    compute_cohens_dz,
    compute_paired_differences,
    compute_standard_error,
)
from apoptosis.utils.seeding import derive_seed


@dataclass(frozen=True, slots=True)
class PairedStatsSummary:
    """Pure statistical summary for a paired Champion vs. Challenger comparison."""

    n: int
    champion_mean: float
    challenger_mean: float
    mean_diff: float
    std_diff: float
    standard_error: float
    ci_lower: float
    ci_upper: float
    confidence_level: float
    p_value: float
    cohens_dz: float


def _validate_bootstrap_params(n_bootstrap: int, alpha: float | None = None) -> None:
    if n_bootstrap < 1:
        raise ValueError(f"n_bootstrap must be >= 1, got {n_bootstrap}.")
    if alpha is not None and not (0.0 < alpha < 1.0):
        raise ValueError(f"alpha must be strictly between 0 and 1, got {alpha}.")


def _is_zero_variance(differences: np.ndarray, std_diff: float) -> bool:
    return std_diff == 0.0 or (differences.size > 0 and bool(np.all(differences == differences[0])))


def _sample_bootstrap_indices(
    n: int,
    n_bootstrap: int,
    seed: int | None,
    payload: np.ndarray,
) -> np.ndarray:
    resolved_seed = seed if seed is not None else derive_seed(payload)
    rng = np.random.default_rng(resolved_seed)
    return rng.integers(0, n, size=(n_bootstrap, n))


def bootstrap_confidence_interval(
    differences: np.ndarray,
    *,
    alpha: float = 0.05,
    n_bootstrap: int = 2000,
    seed: int | None = None,
    _indices: np.ndarray | None = None,
) -> tuple[float, float]:
    """Compute a two-sided (1 - alpha) percentile bootstrap confidence interval."""
    _validate_bootstrap_params(n_bootstrap, alpha=alpha)
    mean_diff = float(np.mean(differences))
    std_diff = float(np.std(differences, ddof=1))
    if _is_zero_variance(differences, std_diff):
        return mean_diff, mean_diff

    idx = (
        _indices
        if _indices is not None
        else _sample_bootstrap_indices(int(differences.shape[0]), n_bootstrap, seed, differences)
    )
    boot_means = differences[idx].mean(axis=1)
    q_lo = 100.0 * (alpha / 2.0)
    q_hi = 100.0 * (1.0 - alpha / 2.0)
    lo, hi = (float(x) for x in np.percentile(boot_means, [q_lo, q_hi]))
    return lo, hi


def null_shifted_bootstrap_p_value(
    differences: np.ndarray,
    *,
    n_bootstrap: int = 2000,
    seed: int | None = None,
    _indices: np.ndarray | None = None,
) -> float:
    """Compute a two-sided p-value via null-shifted paired bootstrap (H0: mu_d = 0)."""
    _validate_bootstrap_params(n_bootstrap)
    mean_diff = float(np.mean(differences))
    std_diff = float(np.std(differences, ddof=1))
    if _is_zero_variance(differences, std_diff):
        return 1.0 if mean_diff == 0.0 else 1.0 / (n_bootstrap + 1)

    idx = (
        _indices
        if _indices is not None
        else _sample_bootstrap_indices(int(differences.shape[0]), n_bootstrap, seed, differences)
    )
    null_diff = differences - mean_diff
    null_means = null_diff[idx].mean(axis=1)
    exceed_count = int(np.sum(np.abs(null_means) >= abs(mean_diff)))
    return (1 + exceed_count) / (n_bootstrap + 1)


def compute_paired_bootstrap_stats(
    champion_scores: np.ndarray | list[float],
    challenger_scores: np.ndarray | list[float],
    *,
    alpha: float = 0.05,
    n_bootstrap: int = 2000,
    higher_is_better: bool = True,
    seed: int | None = None,
) -> PairedStatsSummary:
    """Compute all paired statistical quantities (mean, SE, CI, p-value, Cohen's dz)."""
    _validate_bootstrap_params(n_bootstrap, alpha=alpha)
    champ, chal, diff = compute_paired_differences(
        champion_scores,
        challenger_scores,
        higher_is_better=higher_is_better,
    )
    n = int(champ.shape[0])
    mean_diff = float(np.mean(diff))
    raw_std_diff = float(np.std(diff, ddof=1))
    zero_var = _is_zero_variance(diff, raw_std_diff)
    std_diff = 0.0 if zero_var else raw_std_diff
    standard_error = compute_standard_error(diff)
    cohens_dz = compute_cohens_dz(diff)

    idx = (
        None
        if zero_var
        else _sample_bootstrap_indices(n, n_bootstrap, seed, diff)
    )
    ci_lower, ci_upper = bootstrap_confidence_interval(
        diff,
        alpha=alpha,
        n_bootstrap=n_bootstrap,
        seed=seed,
        _indices=idx,
    )
    p_value = null_shifted_bootstrap_p_value(
        diff,
        n_bootstrap=n_bootstrap,
        seed=seed,
        _indices=idx,
    )

    return PairedStatsSummary(
        n=n,
        champion_mean=float(np.mean(champ)),
        challenger_mean=float(np.mean(chal)),
        mean_diff=mean_diff,
        std_diff=std_diff,
        standard_error=standard_error,
        ci_lower=ci_lower,
        ci_upper=ci_upper,
        confidence_level=1.0 - alpha,
        p_value=p_value,
        cohens_dz=cohens_dz,
    )
