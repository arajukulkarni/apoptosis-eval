"""Tests for Scenario 19 unpaired / shadow-traffic statistical comparison."""

from __future__ import annotations

import math

import numpy as np
import pytest

from apoptosis import (
    ComparisonConfig,
    GateVerdict,
    compute_unpaired_bootstrap_stats,
    run_unpaired_comparison_test,
)


def test_compute_unpaired_bootstrap_stats_unequal_samples() -> None:
    champ = [0.70, 0.72, 0.71, 0.73, 0.69, 0.74, 0.71, 0.72]
    chal = [0.84, 0.86, 0.85, 0.87, 0.83, 0.88, 0.85, 0.86, 0.87, 0.85, 0.84, 0.86]

    s1 = compute_unpaired_bootstrap_stats(champ, chal, n_bootstrap=500, seed=None)
    s2 = compute_unpaired_bootstrap_stats(champ, chal, n_bootstrap=500, seed=None)

    assert s1 == s2  # deterministic seed via derive_seed
    assert s1.n_champion == 8
    assert s1.n_challenger == 12
    assert s1.mean_diff == pytest.approx(float(np.mean(chal) - np.mean(champ)))
    assert s1.mean_diff > 0.0
    assert s1.ci_lower > 0.0
    assert s1.ci_upper > s1.ci_lower
    assert s1.p_value < 0.01
    assert s1.cohens_d > 1.0
    assert s1.confidence_level == pytest.approx(0.95)

    # Verify exact SE and pooled Cohen's d
    var_c = float(np.var(champ, ddof=1))
    var_ch = float(np.var(chal, ddof=1))
    expected_se = math.sqrt(var_c / len(champ) + var_ch / len(chal))
    expected_pooled = math.sqrt(
        ((len(champ) - 1) * var_c + (len(chal) - 1) * var_ch) / (len(champ) + len(chal) - 2)
    )
    assert s1.standard_error == pytest.approx(expected_se)
    assert s1.cohens_d == pytest.approx(s1.mean_diff / expected_pooled)


def test_compute_unpaired_bootstrap_stats_lower_is_better() -> None:
    champ = [0.20, 0.22, 0.21, 0.23, 0.19, 0.21]
    chal = [0.05, 0.06, 0.04, 0.05, 0.07, 0.05, 0.06, 0.04]

    stats = compute_unpaired_bootstrap_stats(
        champ,
        chal,
        n_bootstrap=400,
        higher_is_better=False,
        seed=7,
    )
    assert stats.mean_diff > 0.0
    assert stats.cohens_d > 0.0
    assert stats.ci_lower > 0.0
    assert stats.p_value < 0.01


def test_compute_unpaired_bootstrap_stats_zero_variance() -> None:
    tied = compute_unpaired_bootstrap_stats([1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0], n_bootstrap=200)
    assert tied.mean_diff == 0.0
    assert tied.standard_error == 0.0
    assert tied.cohens_d == 0.0
    assert tied.p_value == 1.0
    assert tied.ci_lower == 0.0
    assert tied.ci_upper == 0.0

    win_const = compute_unpaired_bootstrap_stats(
        [0.0, 0.0, 0.0, 0.0, 0.0],
        [1.0, 1.0, 1.0, 1.0, 1.0, 1.0],
        n_bootstrap=200,
    )
    assert win_const.mean_diff == 1.0
    assert math.isinf(win_const.cohens_d) and win_const.cohens_d > 0.0
    assert win_const.p_value < 0.05


def test_compute_unpaired_bootstrap_stats_validation() -> None:
    with pytest.raises(ValueError, match="At least 2 champion"):
        compute_unpaired_bootstrap_stats([0.5], [0.6, 0.7])
    with pytest.raises(ValueError, match="At least 2 challenger"):
        compute_unpaired_bootstrap_stats([0.5, 0.6], [0.7])
    with pytest.raises(ValueError, match="NaN or Inf"):
        compute_unpaired_bootstrap_stats([0.5, float("nan")], [0.6, 0.7])
    with pytest.raises(ValueError, match="alpha"):
        compute_unpaired_bootstrap_stats([0.5, 0.6], [0.7, 0.8], alpha=1.0)
    with pytest.raises(ValueError, match="n_bootstrap"):
        compute_unpaired_bootstrap_stats([0.5, 0.6], [0.7, 0.8], n_bootstrap=0)


def test_run_unpaired_comparison_test_verdicts() -> None:
    cfg = ComparisonConfig(metric_name="accuracy", alpha=0.05, n_bootstrap=400, seed=42)

    ship = run_unpaired_comparison_test(
        [0.70, 0.72, 0.71, 0.69, 0.73, 0.71, 0.70, 0.72],
        [0.85, 0.87, 0.86, 0.84, 0.88, 0.86, 0.85, 0.87, 0.86, 0.85],
        config=cfg,
    )
    assert ship.verdict is GateVerdict.SHIP
    assert ship.significant is True
    assert ship.metric_name == "accuracy"
    assert ship.n_champion == 8
    assert ship.n_challenger == 10

    no_diff = run_unpaired_comparison_test(
        [0.70, 0.72, 0.71, 0.73, 0.71],
        [0.71, 0.72, 0.70, 0.73, 0.71, 0.72],
        config=cfg,
    )
    assert no_diff.verdict is GateVerdict.DO_NOT_SHIP

    regressed = run_unpaired_comparison_test(
        [0.85, 0.87, 0.86, 0.84, 0.88, 0.86],
        [0.70, 0.72, 0.71, 0.69, 0.73, 0.71, 0.70],
        config=cfg,
    )
    assert regressed.verdict is GateVerdict.DO_NOT_SHIP
    assert "regressed" in regressed.reason.lower()


def test_unpaired_row_order_invariance() -> None:
    """Shuffling champion and challenger arrays independently gives identical stats."""
    champ = np.array([0.70, 0.75, 0.68, 0.72, 0.74, 0.69, 0.71, 0.73, 0.67, 0.76])
    chal = np.array([0.82, 0.79, 0.85, 0.81, 0.84, 0.78, 0.83, 0.80, 0.86, 0.77, 0.88, 0.81])
    baseline = compute_unpaired_bootstrap_stats(champ, chal, n_bootstrap=500)

    rng = np.random.default_rng(1234)
    for _ in range(10):
        c_perm = rng.permutation(len(champ))
        ch_perm = rng.permutation(len(chal))
        shuffled = compute_unpaired_bootstrap_stats(champ[c_perm], chal[ch_perm], n_bootstrap=500)
        assert shuffled.p_value == baseline.p_value
        assert shuffled.ci_lower == baseline.ci_lower
        assert shuffled.ci_upper == baseline.ci_upper


def test_unpaired_unbalanced_unequal_variance_null_calibration() -> None:
    """Studentized Welch bootstrap controls false SHIP rate <= 0.04 under Behrens-Fisher null."""
    rng = np.random.default_rng(98765)
    trials = 250
    cfg = ComparisonConfig(alpha=0.05, n_bootstrap=400)

    for n_champ, sd_champ, n_chal, sd_chal in [
        (1000, 1.0, 20, 5.0),
        (20, 5.0, 1000, 1.0),
    ]:
        false_ships = 0
        for i in range(trials):
            champ = rng.normal(0.0, sd_champ, size=n_champ)
            chal = rng.normal(0.0, sd_chal, size=n_chal)
            trial_cfg = ComparisonConfig(alpha=cfg.alpha, n_bootstrap=cfg.n_bootstrap, seed=100 + i)
            res = run_unpaired_comparison_test(champ, chal, config=trial_cfg)
            if res.verdict is GateVerdict.SHIP:
                false_ships += 1
        false_ship_rate = false_ships / trials
        assert false_ship_rate <= 0.04, (
            f"False SHIP rate {false_ship_rate:.4f} > 0.04 for "
            f"n1={n_champ} (sd={sd_champ}) vs n2={n_chal} (sd={sd_chal})"
        )
