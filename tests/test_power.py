"""Unit tests for the statistical power, MDE, and sample-size engine."""

from __future__ import annotations

import math

import pytest

from apoptosis.stats import (
    PowerAnalyzer,
    PowerSummary,
    compute_mde,
    compute_mde_from_se,
    compute_power,
    compute_required_sample_size,
)


def test_user_example_mde_with_slices() -> None:
    """n=40, n_tests=10, alpha=0.05 (alpha_eff=0.005), power=0.80, std_diff=0.45 -> t-based MDE."""
    alpha_eff = PowerAnalyzer.effective_alpha(0.05, n_tests=10)
    assert math.isclose(alpha_eff, 0.005, rel_tol=0.0, abs_tol=1e-12)

    mde = compute_mde(n=40, std_diff=0.45, alpha=0.05, power=0.80, n_tests=10)
    assert 0.26 < mde < 0.29


def test_mde_from_se_matches_compute_mde() -> None:
    """compute_mde_from_se(std_diff / sqrt(n), n=n) equals compute_mde(n, std_diff)."""
    n = 64
    std_diff = 0.32
    se = std_diff / math.sqrt(n)
    mde_n = compute_mde(n, std_diff, alpha=0.05, power=0.85, n_tests=4)
    mde_se = compute_mde_from_se(se, alpha=0.05, power=0.85, n_tests=4, n=n)
    assert math.isclose(mde_n, mde_se, rel_tol=1e-12)


def test_halving_mde_quadruples_required_sample_size() -> None:
    """Halving target_mde requires 4x the sample size."""
    n_base = compute_required_sample_size(
        target_mde=0.10,
        std_diff=0.50,
        alpha=0.05,
        power=0.80,
        n_tests=1,
    )
    n_half = compute_required_sample_size(
        target_mde=0.05,
        std_diff=0.50,
        alpha=0.05,
        power=0.80,
        n_tests=1,
    )
    ratio = n_half / n_base
    assert 3.95 <= ratio <= 4.05


def test_compute_power_recovers_target_power_at_mde() -> None:
    """Power at target_effect == mde matches target power and is symmetric in sign."""
    mde = compute_mde(n=50, std_diff=0.40, alpha=0.05, power=0.80, n_tests=5)
    pwr_pos = compute_power(n=50, std_diff=0.40, target_effect=mde, alpha=0.05, n_tests=5)
    pwr_neg = compute_power(n=50, std_diff=0.40, target_effect=-mde, alpha=0.05, n_tests=5)
    assert math.isclose(pwr_pos, 0.80, abs_tol=1e-4)
    assert math.isclose(pwr_pos, pwr_neg, rel_tol=1e-12)


def test_summarize_with_and_without_target_mde() -> None:
    """PowerAnalyzer.summarize returns frozen PowerSummary with optional target_mde fields."""
    summary_none = PowerAnalyzer.summarize(n=40, std_diff=0.45, n_tests=10)
    assert isinstance(summary_none, PowerSummary)
    assert summary_none.n == 40
    assert summary_none.std_diff == 0.45
    assert math.isclose(summary_none.alpha_effective, 0.005, abs_tol=1e-12)
    assert summary_none.target_power == 0.80
    assert summary_none.achieved_power is None
    assert summary_none.required_n is None

    summary_target = PowerAnalyzer.summarize(
        n=40,
        std_diff=0.45,
        n_tests=10,
        target_mde=0.15,
    )
    assert summary_target.achieved_power is not None
    assert 0.0 < summary_target.achieved_power < 0.80
    assert summary_target.required_n is not None
    assert summary_target.required_n > 40

    with pytest.raises(AttributeError):
        summary_target.n = 100  # type: ignore[misc]


def test_zero_std_diff_edge_cases() -> None:
    """Zero variance gives MDE=0, required_n=2, and deterministic power."""
    assert compute_mde(n=30, std_diff=0.0) == 0.0
    assert compute_mde_from_se(0.0) == 0.0
    assert compute_required_sample_size(target_mde=0.1, std_diff=0.0) == 2
    assert compute_power(n=30, std_diff=0.0, target_effect=0.05, alpha=0.05, n_tests=2) == 1.0
    assert math.isclose(
        compute_power(n=30, std_diff=0.0, target_effect=0.0, alpha=0.05, n_tests=2),
        0.025,
        abs_tol=1e-12,
    )


@pytest.mark.parametrize("bad_n", [0, 1, -5])
def test_invalid_sample_size_raises(bad_n: int) -> None:
    """n < 2 raises ValueError."""
    with pytest.raises(ValueError, match="Sample size n"):
        compute_mde(n=bad_n, std_diff=0.5)
    with pytest.raises(ValueError, match="Sample size n"):
        compute_power(n=bad_n, std_diff=0.5, target_effect=0.1)


@pytest.mark.parametrize("bad_alpha", [0.0, 1.0, -0.1, 1.5, math.nan, math.inf])
def test_invalid_alpha_raises(bad_alpha: float) -> None:
    """Invalid alpha outside (0, 1) raises ValueError."""
    with pytest.raises(ValueError, match="alpha"):
        PowerAnalyzer.effective_alpha(bad_alpha)


@pytest.mark.parametrize("bad_power", [0.0, 1.0, -0.2, 1.2, math.nan, math.inf])
def test_invalid_power_raises(bad_power: float) -> None:
    """Invalid power outside (0, 1) raises ValueError."""
    with pytest.raises(ValueError, match="power"):
        compute_mde(n=30, std_diff=0.5, power=bad_power)


@pytest.mark.parametrize("bad_mde", [0.0, -0.1, math.nan, math.inf])
def test_invalid_target_mde_raises(bad_mde: float) -> None:
    """target_mde <= 0 or non-finite raises ValueError."""
    with pytest.raises(ValueError, match="target_mde"):
        compute_required_sample_size(target_mde=bad_mde, std_diff=0.5)


def test_invalid_n_tests_and_negative_std_diff_raise() -> None:
    """n_tests < 1 and negative/non-finite std_diff raise ValueError."""
    with pytest.raises(ValueError, match="n_tests"):
        PowerAnalyzer.effective_alpha(0.05, n_tests=0)
    with pytest.raises(ValueError, match="std_diff"):
        compute_mde(n=20, std_diff=-0.1)
    with pytest.raises(ValueError, match="std_diff"):
        compute_mde(n=20, std_diff=math.nan)


def test_empirical_t_test_detection_rate_at_reported_mde() -> None:
    """At true effect == reported MDE (n=40, alpha=0.05, power=0.80), t-test power is ~80%."""
    import numpy as np
    from scipy.stats import ttest_1samp

    n = 40
    std_diff = 1.0
    mde = compute_mde(n=n, std_diff=std_diff, alpha=0.05, power=0.80)
    rng = np.random.default_rng(12345)
    trials = 2000
    samples = rng.normal(loc=mde, scale=std_diff, size=(trials, n))
    _, p_vals = ttest_1samp(samples, popmean=0.0, axis=1)
    detection_rate = float(np.mean(p_vals < 0.05))
    assert 0.77 <= detection_rate <= 0.83
