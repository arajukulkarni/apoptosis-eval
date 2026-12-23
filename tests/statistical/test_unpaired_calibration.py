"""Monte Carlo calibration of the unpaired / shadow-traffic test (Scenario 19)."""

from __future__ import annotations

import numpy as np
import pytest
from stat_helpers import SIM_CFG, lower_bound, upper_bound, verdict_rates

from apoptosis import GateVerdict, run_unpaired_comparison_test

pytestmark = pytest.mark.statistical

REPS = 300


@pytest.mark.parametrize(
    ("n_champ", "sd_champ", "n_chal", "sd_chal"),
    [
        (200, 1.0, 200, 1.0),  # balanced
        (500, 1.0, 50, 3.0),  # unequal size AND spread (classic permutation-test failure)
        (50, 3.0, 500, 1.0),
        (1000, 1.0, 20, 5.0),  # extreme imbalance
        (8, 1.0, 8, 4.0),  # tiny groups
    ],
)
def test_equal_means_rarely_ship(
    n_champ: int, sd_champ: float, n_chal: int, sd_chal: float
) -> None:
    """With equal true means, SHIP must be rare (<= 2.5%) even with unequal sizes/variances."""
    rng = np.random.default_rng(6000 + n_champ + n_chal)
    rates = verdict_rates(
        lambda: (
            run_unpaired_comparison_test(
                rng.normal(0.0, sd_champ, n_champ), rng.normal(0.0, sd_chal, n_chal), SIM_CFG
            ).verdict
        ),
        REPS,
    )
    assert rates[GateVerdict.SHIP] <= upper_bound(0.025, REPS)


def test_equal_means_skewed_rarely_ship() -> None:
    rng = np.random.default_rng(6100)
    rates = verdict_rates(
        lambda: (
            run_unpaired_comparison_test(
                rng.lognormal(0.0, 1.0, 400), rng.lognormal(0.0, 1.0, 40), SIM_CFG
            ).verdict
        ),
        REPS,
    )
    assert rates[GateVerdict.SHIP] <= upper_bound(0.025, REPS)


def test_equal_rates_binary_rarely_ship() -> None:
    """Binary metric; currently ~3%, slightly above 2.5% but within tolerance."""
    rng = np.random.default_rng(6200)
    rates = verdict_rates(
        lambda: (
            run_unpaired_comparison_test(
                rng.binomial(1, 0.8, 500).astype(float),
                rng.binomial(1, 0.8, 500).astype(float),
                SIM_CFG,
            ).verdict
        ),
        REPS,
    )
    assert rates[GateVerdict.SHIP] <= upper_bound(0.025, REPS)


def test_real_improvement_is_detected() -> None:
    """A +0.3 SD improvement with 200 vs 200 has ~85% power; the gate must find it."""
    reps = 150
    rng = np.random.default_rng(6300)
    rates = verdict_rates(
        lambda: (
            run_unpaired_comparison_test(
                rng.normal(0.0, 1.0, 200), rng.normal(0.3, 1.0, 200), SIM_CFG
            ).verdict
        ),
        reps,
    )
    assert rates[GateVerdict.SHIP] >= lower_bound(0.85, reps)
