"""Bootstrap confidence intervals and null-shifted p-value calculations."""

from __future__ import annotations

import math
from collections.abc import Sequence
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


class PairedBootstrapAnalyzer:
    """Analyzer for paired bootstrap confidence intervals and null-shifted p-values."""

    __slots__ = (
        "alpha",
        "challenger_scores",
        "champion_scores",
        "higher_is_better",
        "n_bootstrap",
        "seed",
    )

    def __init__(
        self,
        champion_scores: Sequence[float] | np.ndarray,
        challenger_scores: Sequence[float] | np.ndarray,
        *,
        alpha: float = 0.05,
        n_bootstrap: int = 2000,
        higher_is_better: bool = True,
        seed: int | None = None,
    ) -> None:
        """Initialize the analyzer with paired scores and bootstrap configuration."""
        self.champion_scores = champion_scores
        self.challenger_scores = challenger_scores
        self.alpha = alpha
        self.n_bootstrap = n_bootstrap
        self.higher_is_better = higher_is_better
        self.seed = seed

    @staticmethod
    def _validate_params(n_bootstrap: int, alpha: float | None = None) -> None:
        """Validate bootstrap sample count and optional significance level."""
        if n_bootstrap < 1:
            raise ValueError(f"n_bootstrap must be >= 1, got {n_bootstrap}.")
        if alpha is not None and not (0.0 < alpha < 1.0):
            raise ValueError(f"alpha must be strictly between 0 and 1, got {alpha}.")

    @staticmethod
    def _is_zero_variance(differences: np.ndarray, std_diff: float) -> bool:
        """Return True when paired differences are constant or have zero sample SD."""
        return std_diff == 0.0 or (
            differences.size > 0 and bool(np.all(differences == differences[0]))
        )

    @staticmethod
    def _sample_indices(
        n: int,
        n_bootstrap: int,
        seed: int | None,
        payload: np.ndarray,
    ) -> np.ndarray:
        """Sample (n_bootstrap, n) bootstrap index matrix using a deterministic seed."""
        resolved_seed = seed if seed is not None else derive_seed(payload)
        rng = np.random.default_rng(resolved_seed)
        return rng.integers(0, n, size=(n_bootstrap, n))

    @classmethod
    def _compute_t_star(
        cls,
        differences: np.ndarray,
        *,
        n_bootstrap: int,
        seed: int | None = None,
        indices: np.ndarray | None = None,
    ) -> np.ndarray:
        """Compute studentized bootstrap-t statistics in memory-bounded chunks."""
        if indices is None:
            differences = np.sort(differences)
        n = int(differences.shape[0])
        mean_diff = float(np.mean(differences))
        std_diff = float(np.std(differences, ddof=1))
        std_err = std_diff / math.sqrt(n)

        if indices is not None:
            samples = differences[indices]
            boot_means = samples.mean(axis=1)
            boot_stds = samples.std(axis=1, ddof=1)
            boot_ses = boot_stds / math.sqrt(n)
            safe_ses = np.where(boot_ses > 1e-15, boot_ses, std_err)
            return np.asarray((boot_means - mean_diff) / safe_ses, dtype=np.float64)

        resolved_seed = seed if seed is not None else derive_seed(differences)
        rng = np.random.default_rng(resolved_seed)
        chunk_size = max(1, min(n_bootstrap, 2_000_000 // max(1, n)))
        t_star = np.empty(n_bootstrap, dtype=np.float64)
        offset = 0
        while offset < n_bootstrap:
            cur = min(chunk_size, n_bootstrap - offset)
            idx = rng.integers(0, n, size=(cur, n))
            samples = differences[idx]
            boot_means = samples.mean(axis=1)
            boot_stds = samples.std(axis=1, ddof=1)
            boot_ses = boot_stds / math.sqrt(n)
            safe_ses = np.where(boot_ses > 1e-15, boot_ses, std_err)
            t_star[offset : offset + cur] = (boot_means - mean_diff) / safe_ses
            offset += cur
        return t_star

    @classmethod
    def _compute_ci(
        cls,
        differences: np.ndarray,
        *,
        alpha: float = 0.05,
        n_bootstrap: int = 2000,
        seed: int | None = None,
        indices: np.ndarray | None = None,
        t_star: np.ndarray | None = None,
    ) -> tuple[float, float]:
        """Compute a two-sided (1 - alpha) studentized bootstrap-t confidence interval."""
        cls._validate_params(n_bootstrap, alpha=alpha)
        if indices is None:
            differences = np.sort(differences)
        mean_diff = float(np.mean(differences))
        std_diff = float(np.std(differences, ddof=1))
        if cls._is_zero_variance(differences, std_diff):
            return mean_diff, mean_diff

        n = int(differences.shape[0])
        std_err = std_diff / math.sqrt(n)
        t_vals = (
            t_star
            if t_star is not None
            else cls._compute_t_star(
                differences,
                n_bootstrap=n_bootstrap,
                seed=seed,
                indices=indices,
            )
        )
        q_lo = 100.0 * (alpha / 2.0)
        q_hi = 100.0 * (1.0 - alpha / 2.0)
        t_lo, t_hi = (float(x) for x in np.percentile(t_vals, [q_lo, q_hi]))
        return mean_diff - t_hi * std_err, mean_diff - t_lo * std_err

    @classmethod
    def _compute_p_value(
        cls,
        differences: np.ndarray,
        *,
        n_bootstrap: int = 2000,
        seed: int | None = None,
        indices: np.ndarray | None = None,
        t_star: np.ndarray | None = None,
    ) -> float:
        """Compute a two-sided p-value via studentized null-shifted bootstrap (H0: mu_d = 0)."""
        cls._validate_params(n_bootstrap)
        if indices is None:
            differences = np.sort(differences)
        mean_diff = float(np.mean(differences))
        std_diff = float(np.std(differences, ddof=1))
        if cls._is_zero_variance(differences, std_diff):
            return 1.0 if mean_diff == 0.0 else 1.0 / (n_bootstrap + 1)

        n = int(differences.shape[0])
        std_err = std_diff / math.sqrt(n)
        t_vals = (
            t_star
            if t_star is not None
            else cls._compute_t_star(
                differences,
                n_bootstrap=n_bootstrap,
                seed=seed,
                indices=indices,
            )
        )
        t_obs = mean_diff / std_err
        exceed_count = int(np.sum(np.abs(t_vals) >= abs(t_obs)))
        return (1 + exceed_count) / (int(t_vals.shape[0]) + 1)

    def run(self) -> PairedStatsSummary:
        """Execute paired bootstrap analysis and return a PairedStatsSummary."""
        self._validate_params(self.n_bootstrap, alpha=self.alpha)
        champ, chal, diff = compute_paired_differences(
            self.champion_scores,
            self.challenger_scores,
            higher_is_better=self.higher_is_better,
        )
        diff = np.sort(diff)
        n = int(champ.shape[0])
        mean_diff = float(np.mean(diff))
        raw_std_diff = float(np.std(diff, ddof=1))
        zero_var = self._is_zero_variance(diff, raw_std_diff)
        std_diff = 0.0 if zero_var else raw_std_diff

        t_star = (
            None
            if zero_var
            else self._compute_t_star(diff, n_bootstrap=self.n_bootstrap, seed=self.seed)
        )
        ci_lower, ci_upper = self._compute_ci(
            diff,
            alpha=self.alpha,
            n_bootstrap=self.n_bootstrap,
            seed=self.seed,
            t_star=t_star,
        )
        p_value = self._compute_p_value(
            diff,
            n_bootstrap=self.n_bootstrap,
            seed=self.seed,
            t_star=t_star,
        )

        return PairedStatsSummary(
            n=n,
            champion_mean=float(np.mean(champ)),
            challenger_mean=float(np.mean(chal)),
            mean_diff=mean_diff,
            std_diff=std_diff,
            standard_error=compute_standard_error(diff),
            ci_lower=ci_lower,
            ci_upper=ci_upper,
            confidence_level=1.0 - self.alpha,
            p_value=p_value,
            cohens_dz=compute_cohens_dz(diff),
        )


def bootstrap_confidence_interval(
    differences: np.ndarray,
    *,
    alpha: float = 0.05,
    n_bootstrap: int = 2000,
    seed: int | None = None,
    _indices: np.ndarray | None = None,
) -> tuple[float, float]:
    """Compute a two-sided (1 - alpha) percentile bootstrap confidence interval."""
    return PairedBootstrapAnalyzer._compute_ci(
        differences,
        alpha=alpha,
        n_bootstrap=n_bootstrap,
        seed=seed,
        indices=_indices,
    )


def null_shifted_bootstrap_p_value(
    differences: np.ndarray,
    *,
    n_bootstrap: int = 2000,
    seed: int | None = None,
    _indices: np.ndarray | None = None,
) -> float:
    """Compute a two-sided p-value via null-shifted paired bootstrap (H0: mu_d = 0)."""
    return PairedBootstrapAnalyzer._compute_p_value(
        differences,
        n_bootstrap=n_bootstrap,
        seed=seed,
        indices=_indices,
    )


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
    return PairedBootstrapAnalyzer(
        champion_scores,
        challenger_scores,
        alpha=alpha,
        n_bootstrap=n_bootstrap,
        higher_is_better=higher_is_better,
        seed=seed,
    ).run()
