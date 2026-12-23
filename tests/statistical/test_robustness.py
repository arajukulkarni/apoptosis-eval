"""Determinism, input handling, data-type traps, and memory bounds."""

from __future__ import annotations

import tracemalloc

import numpy as np
import pandas as pd
import pytest
from stat_helpers import SIM_CFG

from apoptosis import (
    ComparisonConfig,
    GateVerdict,
    default_exact_match_scorer,
    run_paired_comparison_test,
    run_slice_regression_test,
)

pytestmark = pytest.mark.statistical


def _borderline_pair(rng: np.random.Generator, n: int = 150) -> tuple[np.ndarray, np.ndarray]:
    """Data engineered so the p-value sits right at alpha: the hardest case for stability."""
    a = rng.normal(0.0, 1.0, n)
    b = a + rng.normal(0.0, 1.0, n)
    d = b - a
    b = b - d.mean() + 1.96 * d.std(ddof=1) / np.sqrt(n)
    return a, b


def test_same_data_same_result() -> None:
    a, b = _borderline_pair(np.random.default_rng(8000))
    results = {run_paired_comparison_test(a, b, SIM_CFG).p_value for _ in range(3)}
    assert len(results) == 1


def test_row_order_does_not_change_result() -> None:
    """Reordering rows must not change the p-value or verdict, even at the boundary."""
    rng = np.random.default_rng(8100)
    for _ in range(10):
        a, b = _borderline_pair(rng)
        outcomes = set()
        for k in range(8):
            perm = np.random.default_rng(k).permutation(len(a))
            res = run_paired_comparison_test(a[perm], b[perm], SIM_CFG)
            outcomes.add((round(res.p_value, 12), res.verdict))
        assert len(outcomes) == 1


@pytest.mark.parametrize(
    ("champ", "chal"),
    [
        ([1.0, 2.0, np.nan, 4.0], [1.0, 2.0, 3.0, 4.0]),
        ([1.0, 2.0, np.inf, 4.0], [1.0, 2.0, 3.0, 4.0]),
        ([], []),
        ([1.0], [2.0]),
        ([1.0, 2.0, 3.0], [1.0, 2.0]),
        (np.ones((5, 2)), np.ones((5, 2))),
    ],
    ids=["nan", "inf", "empty", "n1", "length-mismatch", "2d"],
)
def test_invalid_inputs_raise(champ: object, chal: object) -> None:
    with pytest.raises(ValueError):
        run_paired_comparison_test(champ, chal, SIM_CFG)  # type: ignore[arg-type]


def test_no_change_never_ships() -> None:
    res = run_paired_comparison_test([0.5] * 100, [0.5] * 100, SIM_CFG)
    assert res.verdict is not GateVerdict.SHIP


def test_pandas_series_are_paired_by_index_not_position() -> None:
    champ = pd.Series([0.1, 0.2, 0.3, 0.9], index=[0, 1, 2, 3])
    chal = pd.Series([0.9, 0.3, 0.2, 0.1], index=[3, 2, 1, 0])  # identical values per index
    res = run_paired_comparison_test(champ, chal, SIM_CFG)
    assert res.mean_diff == 0.0


def test_misaligned_series_indices_raise() -> None:
    with pytest.raises(ValueError):
        run_paired_comparison_test(
            pd.Series([1.0, 2.0], index=[0, 1]), pd.Series([1.0, 2.0], index=[5, 6]), SIM_CFG
        )


@pytest.mark.parametrize(
    ("output", "annotation"),
    [("1", 1), (1, "1"), ("1", 1.0), (" yes ", "yes"), (np.int64(2), "2")],
)
def test_exact_match_normalizes_numeric_looking_labels(output: object, annotation: object) -> None:
    """CSV readers turn '1' into 1 in some columns only; matching must not depend on dtype."""
    assert default_exact_match_scorer(output, annotation) == 1.0


def test_exact_match_missing_values_never_match() -> None:
    assert default_exact_match_scorer(None, None) == 0.0
    assert default_exact_match_scorer(float("nan"), float("nan")) == 0.0


def test_slice_labels_are_not_merged_across_types() -> None:
    labels = [1] * 30 + ["1"] * 30
    rep = run_slice_regression_test(labels, np.zeros(60), np.ones(60), SIM_CFG)
    assert len(rep.slices) == 2


@pytest.mark.parametrize("bad_label", [np.nan, None, "  "])
def test_invalid_slice_labels_raise(bad_label: object) -> None:
    labels = [bad_label] * 10 + ["ok"] * 10
    with pytest.raises(ValueError):
        run_slice_regression_test(labels, np.zeros(20), np.zeros(20), SIM_CFG)


def test_paired_bootstrap_memory_is_bounded() -> None:
    """300k rows must not materialize an (n_bootstrap x n) matrix (~1.2 GB before chunking)."""
    rng = np.random.default_rng(8200)
    n = 300_000
    a = rng.normal(0.0, 1.0, n)
    b = a + rng.normal(0.01, 1.0, n)
    tracemalloc.start()
    run_paired_comparison_test(a, b, ComparisonConfig(n_bootstrap=500, min_n=None))
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 400 * 1024 * 1024


@pytest.mark.xfail(
    reason="Known limitation: min_n only warns, so n=2 can still SHIP. Remove xfail once "
    "small samples are blocked by default.",
    strict=False,
)
def test_tiny_samples_do_not_ship_known_limitation() -> None:
    res = run_paired_comparison_test([1.0, 2.0], [2.0, 3.5], ComparisonConfig(n_bootstrap=500))
    assert res.verdict is not GateVerdict.SHIP
