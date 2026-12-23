"""Monte Carlo checks of non-inferiority safeguards (Scenario 15) and slices (Scenario 16)."""

from __future__ import annotations

import numpy as np
import pytest
from stat_helpers import SIM_CFG, paired_data, upper_bound, verdict_rates

from apoptosis import GateVerdict, run_non_inferiority_test, run_slice_regression_test

pytestmark = pytest.mark.statistical

MARGIN = 0.1


@pytest.mark.parametrize(("kind", "n"), [("normal", 30), ("normal", 500), ("heavy", 500)])
def test_non_inferiority_never_ships_at_the_margin(kind: str, n: int) -> None:
    """If the challenger is truly worse by exactly the margin, SHIP must be rare (<= 2.5%)."""
    reps = 300
    rng = np.random.default_rng(4000 + n)
    rates = verdict_rates(
        lambda: (
            run_non_inferiority_test(
                *paired_data(rng, kind, n, shift=-MARGIN), margin=MARGIN, config=SIM_CFG
            ).verdict
        ),
        reps,
    )
    assert rates[GateVerdict.SHIP] <= upper_bound(0.025, reps)


def test_non_inferiority_ships_when_unchanged_and_well_powered() -> None:
    rng = np.random.default_rng(4100)
    rates = verdict_rates(
        lambda: (
            run_non_inferiority_test(
                *paired_data(rng, "normal", 1500), margin=MARGIN, config=SIM_CFG
            ).verdict
        ),
        100,
    )
    assert rates[GateVerdict.SHIP] >= 0.90


def test_non_inferiority_underpowered_is_inconclusive_not_ship() -> None:
    """Too little data to rule out a drop of MARGIN must give INCONCLUSIVE, never SHIP."""
    rng = np.random.default_rng(4200)
    rates = verdict_rates(
        lambda: (
            run_non_inferiority_test(
                *paired_data(rng, "normal", 50), margin=MARGIN, config=SIM_CFG
            ).verdict
        ),
        100,
    )
    assert rates[GateVerdict.SHIP] == 0.0
    assert rates[GateVerdict.INCONCLUSIVE] >= 0.90


def _slice_run(
    rng: np.random.Generator,
    n_slices: int,
    per_slice: int,
    *,
    margin: float = 0.05,
    drop_first_slice: float = 0.0,
    drop_everywhere: float = 0.0,
    kind: str = "normal",
) -> GateVerdict:
    labels = np.repeat([f"s{k}" for k in range(n_slices)], per_slice)
    champ, chal = paired_data(rng, kind, n_slices * per_slice)
    chal = chal - drop_everywhere
    chal[:per_slice] -= drop_first_slice
    return run_slice_regression_test(labels, champ, chal, SIM_CFG, margin=margin).verdict


def test_slices_identical_models_rarely_block() -> None:
    """Family-wise false alarm across 30 slices must stay near alpha (<= 5%)."""
    reps = 100
    rng = np.random.default_rng(5000)
    rates = verdict_rates(lambda: _slice_run(rng, 30, 50), reps)
    assert rates[GateVerdict.DO_NOT_SHIP] <= upper_bound(0.05, reps)


def test_slices_heavy_tails_rarely_block() -> None:
    reps = 100
    rng = np.random.default_rng(5100)
    rates = verdict_rates(lambda: _slice_run(rng, 20, 200, kind="heavy"), reps)
    assert rates[GateVerdict.DO_NOT_SHIP] <= upper_bound(0.05, reps)


def test_slice_regression_is_caught_and_never_shipped() -> None:
    """A 0.3 SD drop hidden in 1 of 10 slices must block the release."""
    rng = np.random.default_rng(5200)
    rates = verdict_rates(lambda: _slice_run(rng, 10, 500, drop_first_slice=0.3), 40)
    assert rates[GateVerdict.SHIP] == 0.0
    assert rates[GateVerdict.DO_NOT_SHIP] >= 0.90


def test_small_regression_in_many_slices_is_never_shipped() -> None:
    """Underpowered (1 of 50 slices): a real regression may be INCONCLUSIVE, never SHIP."""
    rng = np.random.default_rng(5300)
    rates = verdict_rates(lambda: _slice_run(rng, 50, 200, drop_first_slice=0.3), 30)
    assert rates[GateVerdict.SHIP] == 0.0


def test_drop_inside_margin_does_not_block_at_scale() -> None:
    """A tolerated drop (0.02 < margin 0.05) with lots of data must SHIP, not DO NOT SHIP."""
    rng = np.random.default_rng(5400)
    rates = verdict_rates(lambda: _slice_run(rng, 2, 40000, drop_everywhere=0.02), 10)
    assert rates[GateVerdict.DO_NOT_SHIP] == 0.0
    assert rates[GateVerdict.SHIP] >= 0.80
