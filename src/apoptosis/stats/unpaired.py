"""Unpaired two-sample bootstrap confidence intervals and permutation p-value calculations."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from apoptosis.stats.descriptive import to_validated_array
from apoptosis.utils.seeding import derive_seed


@dataclass(frozen=True, slots=True)
class UnpairedStatsSummary:
    """Pure statistical summary for an unpaired Champion vs. Challenger comparison."""

    n_champion: int
    n_challenger: int
    champion_mean: float
    challenger_mean: float
    mean_diff: float
    standard_error: float
    ci_lower: float
    ci_upper: float
    confidence_level: float
    p_value: float
    cohens_d: float


@dataclass(frozen=True, slots=True)
class _UnpairedDescriptiveStats:
    """Intermediate descriptive statistics for unpaired two-sample comparison."""

    n_champion: int
    n_challenger: int
    champion_mean: float
    challenger_mean: float
    mean_diff: float
    var_champion: float
    var_challenger: float
    standard_error: float
    cohens_d: float


class UnpairedBootstrapAnalyzer:
    """Analyzer for unpaired two-sample bootstrap CI and permutation p-value."""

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
        """Initialize the analyzer with sample scores and bootstrap configuration."""
        self.champion_scores = champion_scores
        self.challenger_scores = challenger_scores
        self.alpha = alpha
        self.n_bootstrap = n_bootstrap
        self.higher_is_better = higher_is_better
        self.seed = seed

    def _validate_inputs(self) -> tuple[np.ndarray, np.ndarray]:
        """Validate configuration parameters and convert both score inputs to float64 arrays."""
        if self.n_bootstrap < 1:
            raise ValueError(f"n_bootstrap must be >= 1, got {self.n_bootstrap}.")
        if not (0.0 < self.alpha < 1.0):
            raise ValueError(f"alpha must be strictly between 0 and 1, got {self.alpha}.")

        champ = to_validated_array(self.champion_scores, "champion_scores")
        chal = to_validated_array(self.challenger_scores, "challenger_scores")

        n_champ = int(champ.shape[0])
        n_chal = int(chal.shape[0])
        if n_champ < 2:
            raise ValueError(f"At least 2 champion observations are required, got n={n_champ}.")
        if n_chal < 2:
            raise ValueError(f"At least 2 challenger observations are required, got n={n_chal}.")

        return champ, chal

    def _compute_descriptive_stats(
        self, champ: np.ndarray, chal: np.ndarray
    ) -> _UnpairedDescriptiveStats:
        """Compute group means, directional mean difference, SE, and pooled Cohen's d."""
        n_champ = int(champ.shape[0])
        n_chal = int(chal.shape[0])
        champ_mean = float(np.mean(champ))
        chal_mean = float(np.mean(chal))
        raw_diff = chal_mean - champ_mean
        mean_diff = raw_diff if self.higher_is_better else -raw_diff
        if not math.isfinite(mean_diff):
            raise ValueError("Unpaired mean difference is non-finite.")

        champ_const = bool(np.all(champ == champ[0]))
        chal_const = bool(np.all(chal == chal[0]))
        var_champ = 0.0 if champ_const else float(np.var(champ, ddof=1))
        var_chal = 0.0 if chal_const else float(np.var(chal, ddof=1))

        standard_error = math.sqrt(var_champ / n_champ + var_chal / n_chal)

        pooled_var = ((n_champ - 1) * var_champ + (n_chal - 1) * var_chal) / (
            n_champ + n_chal - 2
        )
        pooled_std = math.sqrt(pooled_var)
        if pooled_std == 0.0:
            cohens_d = 0.0 if mean_diff == 0.0 else math.copysign(math.inf, mean_diff)
        else:
            cohens_d = mean_diff / pooled_std

        return _UnpairedDescriptiveStats(
            n_champion=n_champ,
            n_challenger=n_chal,
            champion_mean=champ_mean,
            challenger_mean=chal_mean,
            mean_diff=mean_diff,
            var_champion=var_champ,
            var_challenger=var_chal,
            standard_error=standard_error,
            cohens_d=cohens_d,
        )

    def _resolve_rng(self, champ: np.ndarray, chal: np.ndarray) -> np.random.Generator:
        """Build a deterministic NumPy Generator from the explicit seed or input arrays."""
        if self.seed is not None:
            resolved_seed = self.seed
        else:
            n_champ = float(champ.shape[0])
            n_chal = float(chal.shape[0])
            seed_payload = np.concatenate([np.array([n_champ, n_chal]), champ, chal])
            resolved_seed = derive_seed(seed_payload)
        return np.random.default_rng(resolved_seed)

    def _bootstrap_ci(
        self,
        champ: np.ndarray,
        chal: np.ndarray,
        desc: _UnpairedDescriptiveStats,
        rng: np.random.Generator,
    ) -> tuple[float, float]:
        """Compute the independent two-sample bootstrap percentile confidence interval."""
        if desc.var_champion == 0.0 and desc.var_challenger == 0.0:
            return desc.mean_diff, desc.mean_diff

        idx_champ = rng.integers(0, desc.n_champion, size=(self.n_bootstrap, desc.n_champion))
        idx_chal = rng.integers(0, desc.n_challenger, size=(self.n_bootstrap, desc.n_challenger))
        boot_champ_means = champ[idx_champ].mean(axis=1)
        boot_chal_means = chal[idx_chal].mean(axis=1)
        boot_diffs = (
            (boot_chal_means - boot_champ_means)
            if self.higher_is_better
            else (boot_champ_means - boot_chal_means)
        )
        q_lo = 100.0 * (self.alpha / 2.0)
        q_hi = 100.0 * (1.0 - self.alpha / 2.0)
        ci_lower, ci_upper = (float(x) for x in np.percentile(boot_diffs, [q_lo, q_hi]))
        return ci_lower, ci_upper

    def _permutation_p_value(
        self,
        champ: np.ndarray,
        chal: np.ndarray,
        mean_diff: float,
        rng: np.random.Generator,
    ) -> float:
        """Compute the two-sided Monte Carlo permutation p-value in memory-bounded chunks."""
        combined = np.concatenate([champ, chal])
        if bool(np.all(combined == combined[0])):
            return 1.0

        n_champ = int(champ.shape[0])
        n_chal = int(chal.shape[0])
        n_total = n_champ + n_chal
        total_sum = float(np.sum(combined))
        exceed_count = 0
        abs_obs = abs(mean_diff)
        chunk_size = max(1, min(self.n_bootstrap, 500_000 // max(1, n_total)))
        remaining = self.n_bootstrap
        while remaining > 0:
            batch = min(chunk_size, remaining)
            keys = rng.random((batch, n_total))
            champ_idx = np.argpartition(keys, kth=n_champ - 1, axis=1)[:, :n_champ]
            perm_champ_sum = combined[champ_idx].sum(axis=1)
            perm_chal_sum = total_sum - perm_champ_sum
            perm_diff = (perm_chal_sum / n_chal) - (perm_champ_sum / n_champ)
            exceed_count += int(np.sum(np.abs(perm_diff) >= abs_obs))
            remaining -= batch
        return (1 + exceed_count) / (self.n_bootstrap + 1)

    def run(self) -> UnpairedStatsSummary:
        """Execute input validation, descriptive stats, bootstrap CI, and permutation p-value."""
        champ, chal = self._validate_inputs()
        desc = self._compute_descriptive_stats(champ, chal)
        rng = self._resolve_rng(champ, chal)
        ci_lower, ci_upper = self._bootstrap_ci(champ, chal, desc, rng)
        p_value = self._permutation_p_value(champ, chal, desc.mean_diff, rng)

        return UnpairedStatsSummary(
            n_champion=desc.n_champion,
            n_challenger=desc.n_challenger,
            champion_mean=desc.champion_mean,
            challenger_mean=desc.challenger_mean,
            mean_diff=desc.mean_diff,
            standard_error=desc.standard_error,
            ci_lower=ci_lower,
            ci_upper=ci_upper,
            confidence_level=1.0 - self.alpha,
            p_value=p_value,
            cohens_d=desc.cohens_d,
        )


def compute_unpaired_bootstrap_stats(
    champion_scores: Sequence[float] | np.ndarray,
    challenger_scores: Sequence[float] | np.ndarray,
    *,
    alpha: float = 0.05,
    n_bootstrap: int = 2000,
    higher_is_better: bool = True,
    seed: int | None = None,
) -> UnpairedStatsSummary:
    """Compute unpaired two-sample statistics (means, SE, bootstrap CI, permutation p, Cohen's d).

    Positive ``mean_diff`` and ``cohens_d`` always indicate Challenger improvement
    over Champion (negated automatically when ``higher_is_better=False``).
    """
    return UnpairedBootstrapAnalyzer(
        champion_scores,
        challenger_scores,
        alpha=alpha,
        n_bootstrap=n_bootstrap,
        higher_is_better=higher_is_better,
        seed=seed,
    ).run()
