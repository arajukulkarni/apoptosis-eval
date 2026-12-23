"""Monte Carlo calibration of the paired superiority test (Scenarios 1, 3, 14, 16)."""

from __future__ import annotations

import numpy as np
import pytest
from stat_helpers import SIM_CFG, lower_bound, paired_data, upper_bound, verdict_rates

from apoptosis import GateVerdict, run_paired_comparison_test
from apoptosis.stats.power import compute_mde

pytestmark = pytest.mark.statistical

REPS = 400
# Two-sided alpha = 0.05, so a false SHIP (wrong direction is never shipped) has rate <= 0.025.
FALSE_SHIP_TARGET = 0.025


@pytest.mark.parametrize(
    ("kind", "n"),
    [
        ("normal", 5),
        ("normal", 10),
        ("normal", 30),
        ("normal", 300),
        ("skewed", 10),
        ("skewed", 300),
        ("heavy", 10),
        ("heavy", 30),
        ("heavy", 300),
        ("binary", 30),
        ("binary", 300),
        ("rare", 300),
    ],
)
def test_identical_models_rarely_ship(kind: str, n: int) -> None:
    """When nothing changed, SHIP must be rare (<= 2.5%), for any data shape and size."""
    rng = np.random.default_rng(1000 + n)
    rates = verdict_rates(
        lambda: run_paired_comparison_test(*paired_data(rng, kind, n), SIM_CFG).verdict, REPS
    )
    assert rates[GateVerdict.SHIP] <= upper_bound(FALSE_SHIP_TARGET, REPS)


@pytest.mark.parametrize("n", [10, 30, 100])
def test_ci_coverage_normal(n: int) -> None:
    """The 95% CI must contain the true difference ~95% of the time on well-behaved data."""
    rng = np.random.default_rng(2000 + n)
    hits = 0
    for _ in range(REPS):
        res = run_paired_comparison_test(*paired_data(rng, "normal", n), SIM_CFG)
        hits += res.ci_lower <= 0.0 <= res.ci_upper
    assert hits / REPS >= lower_bound(0.95, REPS)


@pytest.mark.parametrize("n", [30, 100])
def test_ci_coverage_heavy_tails(n: int) -> None:
    """Heavy tails may lose a little coverage, but never more than 6 points."""
    rng = np.random.default_rng(2100 + n)
    hits = 0
    for _ in range(REPS):
        res = run_paired_comparison_test(*paired_data(rng, "heavy", n), SIM_CFG)
        hits += res.ci_lower <= 0.0 <= res.ci_upper
    assert hits / REPS >= 0.89


@pytest.mark.xfail(
    reason="Known limitation: CI coverage on very skewed data is ~87-89% (target 95%).",
    strict=False,
)
def test_ci_coverage_very_skewed_known_limitation() -> None:
    rng = np.random.default_rng(2200)
    hits = 0
    for _ in range(REPS):
        res = run_paired_comparison_test(*paired_data(rng, "skewed", 100), SIM_CFG)
        hits += res.ci_lower <= 0.0 <= res.ci_upper
    assert hits / REPS >= lower_bound(0.95, REPS)


def test_real_power_at_reported_mde_large_n() -> None:
    """At a true effect equal to the reported MDE, the gate should ship ~80% of the time."""
    reps, n = 300, 200
    rng = np.random.default_rng(3000)
    mde = compute_mde(n, 1.0, alpha=0.05, power=0.80)  # paired_data('normal') has sd(diff)~1
    rates = verdict_rates(
        lambda: (
            run_paired_comparison_test(*paired_data(rng, "normal", n, shift=mde), SIM_CFG).verdict
        ),
        reps,
    )
    assert rates[GateVerdict.SHIP] >= lower_bound(0.80, reps)


def test_real_power_at_reported_mde_small_n() -> None:
    """Same property at n=15, where the t-based MDE correction matters most."""
    reps, n = 300, 15
    rng = np.random.default_rng(3100)
    mde = compute_mde(n, 1.0, alpha=0.05, power=0.80)
    rates = verdict_rates(
        lambda: (
            run_paired_comparison_test(*paired_data(rng, "normal", n, shift=mde), SIM_CFG).verdict
        ),
        reps,
    )
    assert rates[GateVerdict.SHIP] >= lower_bound(0.80, reps)


def test_clear_improvement_ships() -> None:
    """A large, real improvement must be detected (guards against an over-conservative gate)."""
    rng = np.random.default_rng(3200)
    rates = verdict_rates(
        lambda: (
            run_paired_comparison_test(*paired_data(rng, "normal", 200, shift=0.4), SIM_CFG).verdict
        ),
        100,
    )
    assert rates[GateVerdict.SHIP] >= 0.95


def test_clear_regression_never_ships() -> None:
    rng = np.random.default_rng(3300)
    rates = verdict_rates(
        lambda: (
            run_paired_comparison_test(
                *paired_data(rng, "normal", 100, shift=-0.4), SIM_CFG
            ).verdict
        ),
        100,
    )
    assert rates[GateVerdict.SHIP] == 0.0
