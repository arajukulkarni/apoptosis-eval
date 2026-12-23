"""Pure statistical power, Minimum Detectable Effect (MDE), and sample-size calculations."""

from __future__ import annotations

import math
from dataclasses import dataclass

from scipy.optimize import brentq  # type: ignore[import-untyped]
from scipy.stats import nct, norm, t  # type: ignore[import-untyped]


@dataclass(frozen=True, slots=True)
class PowerSummary:
    """Pure statistical power and MDE summary for a sample size and noise level."""

    n: int
    std_diff: float
    alpha_effective: float
    target_power: float
    mde: float
    achieved_power: float | None
    required_n: int | None


def _validate_alpha(alpha: float) -> float:
    """Validate significance level alpha in (0, 1)."""
    if not math.isfinite(alpha) or alpha <= 0.0 or alpha >= 1.0:
        raise ValueError(f"alpha must be a finite float in (0, 1), got {alpha}.")
    return float(alpha)


def _validate_power(power: float) -> float:
    """Validate target statistical power in (0, 1)."""
    if not math.isfinite(power) or power <= 0.0 or power >= 1.0:
        raise ValueError(f"power must be a finite float in (0, 1), got {power}.")
    return float(power)


def _validate_n_tests(n_tests: int) -> int:
    """Validate number of simultaneous tests >= 1."""
    if isinstance(n_tests, bool) or n_tests < 1:
        raise ValueError(f"n_tests must be an integer >= 1, got {n_tests}.")
    return int(n_tests)


def _validate_sample_size(n: int) -> int:
    """Validate sample size n >= 2."""
    if isinstance(n, bool) or n < 2:
        raise ValueError(f"Sample size n must be >= 2, got {n}.")
    return int(n)


def _validate_non_negative_finite(value: float, name: str) -> float:
    """Validate that a numeric parameter is finite and non-negative."""
    if not math.isfinite(value) or value < 0.0:
        raise ValueError(f"{name} must be finite and >= 0.0, got {value}.")
    return float(value)


def _validate_positive_finite(value: float, name: str) -> float:
    """Validate that a numeric parameter is finite and strictly positive."""
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError(f"{name} must be finite and > 0.0, got {value}.")
    return float(value)


def _two_sided_nct_power(t_crit: float, df: int, delta: float) -> float:
    """Compute two-sided power P(|T| > t_crit) under non-central t(df, delta >= 0)."""
    upper = float(nct.sf(t_crit, df, delta))
    lower_raw = float(nct.cdf(-t_crit, df, delta))
    lower = 0.0 if math.isnan(lower_raw) else lower_raw
    return min(1.0, max(0.0, upper + lower))


class PowerAnalyzer:
    """Stateless analyzer for two-sided normal power, MDE, and required sample size."""

    __slots__ = ()

    @staticmethod
    def effective_alpha(alpha: float, n_tests: int = 1) -> float:
        """Return Bonferroni / Holm step-1 effective alpha (alpha / n_tests)."""
        valid_alpha = _validate_alpha(alpha)
        valid_n_tests = _validate_n_tests(n_tests)
        return valid_alpha / valid_n_tests

    @staticmethod
    def compute_mde_from_se(
        standard_error: float,
        *,
        alpha: float = 0.05,
        power: float = 0.80,
        n_tests: int = 1,
        n: int | None = None,
    ) -> float:
        """Compute Minimum Detectable Effect from a standard error (paired or unpaired)."""
        se = _validate_non_negative_finite(standard_error, "standard_error")
        alpha_eff = PowerAnalyzer.effective_alpha(alpha, n_tests)
        valid_power = _validate_power(power)
        valid_n = _validate_sample_size(n) if n is not None else None
        if se == 0.0:
            return 0.0
        if valid_n is not None:
            if valid_power <= alpha_eff:
                return 0.0
            df = valid_n - 1
            t_crit = float(t.ppf(1.0 - alpha_eff / 2.0, df=df))
            guess = max(1.0, t_crit + float(t.ppf(valid_power, df=df)))
            hi = guess * 2.0

            def _power_gap(delta: float) -> float:
                return _two_sided_nct_power(t_crit, df, delta) - valid_power

            while _power_gap(hi) < 0.0:
                hi *= 2.0
            delta_star = float(brentq(_power_gap, 0.0, hi, xtol=1e-10))
            return delta_star * se
        crit_alpha = float(norm.ppf(1.0 - alpha_eff / 2.0))
        crit_power = float(norm.ppf(valid_power))
        return (crit_alpha + crit_power) * se

    @staticmethod
    def compute_mde(
        n: int,
        std_diff: float,
        *,
        alpha: float = 0.05,
        power: float = 0.80,
        n_tests: int = 1,
    ) -> float:
        """Compute Minimum Detectable Effect for sample size n and standard deviation std_diff."""
        valid_n = _validate_sample_size(n)
        valid_std = _validate_non_negative_finite(std_diff, "std_diff")
        se = valid_std / math.sqrt(valid_n)
        return PowerAnalyzer.compute_mde_from_se(
            se,
            alpha=alpha,
            power=power,
            n_tests=n_tests,
            n=valid_n,
        )

    @staticmethod
    def compute_power(
        n: int,
        std_diff: float,
        target_effect: float,
        *,
        alpha: float = 0.05,
        n_tests: int = 1,
    ) -> float:
        """Compute two-sided exact t-distribution power for a target effect size."""
        valid_n = _validate_sample_size(n)
        valid_std = _validate_non_negative_finite(std_diff, "std_diff")
        if not math.isfinite(target_effect):
            raise ValueError(f"target_effect must be finite, got {target_effect}.")
        alpha_eff = PowerAnalyzer.effective_alpha(alpha, n_tests)

        se = valid_std / math.sqrt(valid_n)
        if se == 0.0:
            return 1.0 if target_effect != 0.0 else alpha_eff

        df = valid_n - 1
        t_crit = float(t.ppf(1.0 - alpha_eff / 2.0, df=df))
        delta = abs(float(target_effect)) / se
        return _two_sided_nct_power(t_crit, df, delta)

    @staticmethod
    def compute_required_sample_size(
        target_mde: float,
        std_diff: float,
        *,
        alpha: float = 0.05,
        power: float = 0.80,
        n_tests: int = 1,
    ) -> int:
        """Compute minimum sample size n >= 2 required to achieve target_mde at given power."""
        valid_mde = _validate_positive_finite(target_mde, "target_mde")
        valid_std = _validate_non_negative_finite(std_diff, "std_diff")
        alpha_eff = PowerAnalyzer.effective_alpha(alpha, n_tests)
        valid_power = _validate_power(power)
        if valid_std == 0.0:
            return 2

        z_alpha = float(norm.ppf(1.0 - alpha_eff / 2.0))
        z_power = float(norm.ppf(valid_power))
        n = max(2, int(math.ceil(((z_alpha + z_power) * valid_std / valid_mde) ** 2)))
        while (
            PowerAnalyzer.compute_power(
                n, valid_std, valid_mde, alpha=alpha, n_tests=n_tests
            )
            < valid_power
        ):
            n += 1
        while (
            n > 2
            and PowerAnalyzer.compute_power(
                n - 1, valid_std, valid_mde, alpha=alpha, n_tests=n_tests
            )
            >= valid_power
        ):
            n -= 1
        return n

    @staticmethod
    def summarize(
        n: int,
        std_diff: float,
        *,
        alpha: float = 0.05,
        power: float = 0.80,
        n_tests: int = 1,
        target_mde: float | None = None,
    ) -> PowerSummary:
        """Compute a complete PowerSummary for sample size n and standard deviation std_diff."""
        valid_n = _validate_sample_size(n)
        valid_std = _validate_non_negative_finite(std_diff, "std_diff")
        alpha_eff = PowerAnalyzer.effective_alpha(alpha, n_tests)
        valid_power = _validate_power(power)
        mde = PowerAnalyzer.compute_mde(
            valid_n,
            valid_std,
            alpha=alpha,
            power=valid_power,
            n_tests=n_tests,
        )

        achieved_power: float | None = None
        required_n: int | None = None
        if target_mde is not None:
            achieved_power = PowerAnalyzer.compute_power(
                valid_n,
                valid_std,
                target_mde,
                alpha=alpha,
                n_tests=n_tests,
            )
            required_n = PowerAnalyzer.compute_required_sample_size(
                target_mde,
                valid_std,
                alpha=alpha,
                power=valid_power,
                n_tests=n_tests,
            )

        return PowerSummary(
            n=valid_n,
            std_diff=valid_std,
            alpha_effective=alpha_eff,
            target_power=valid_power,
            mde=mde,
            achieved_power=achieved_power,
            required_n=required_n,
        )


def compute_mde(
    n: int,
    std_diff: float,
    *,
    alpha: float = 0.05,
    power: float = 0.80,
    n_tests: int = 1,
) -> float:
    """Compute Minimum Detectable Effect for sample size n and standard deviation std_diff."""
    return PowerAnalyzer.compute_mde(
        n,
        std_diff,
        alpha=alpha,
        power=power,
        n_tests=n_tests,
    )


def compute_mde_from_se(
    standard_error: float,
    *,
    alpha: float = 0.05,
    power: float = 0.80,
    n_tests: int = 1,
    n: int | None = None,
) -> float:
    """Compute Minimum Detectable Effect from a standard error (paired or unpaired)."""
    return PowerAnalyzer.compute_mde_from_se(
        standard_error,
        alpha=alpha,
        power=power,
        n_tests=n_tests,
        n=n,
    )


def compute_power(
    n: int,
    std_diff: float,
    target_effect: float,
    *,
    alpha: float = 0.05,
    n_tests: int = 1,
) -> float:
    """Compute two-sided normal power approximation for a target effect size."""
    return PowerAnalyzer.compute_power(
        n,
        std_diff,
        target_effect,
        alpha=alpha,
        n_tests=n_tests,
    )


def compute_required_sample_size(
    target_mde: float,
    std_diff: float,
    *,
    alpha: float = 0.05,
    power: float = 0.80,
    n_tests: int = 1,
) -> int:
    """Compute minimum sample size n >= 2 required to achieve target_mde at given power."""
    return PowerAnalyzer.compute_required_sample_size(
        target_mde,
        std_diff,
        alpha=alpha,
        power=power,
        n_tests=n_tests,
    )
