"""Unit and edge-case tests for the paired p-value comparator."""

from __future__ import annotations

import math

import pytest

from apoptosis import (
    ComparisonConfig,
    GateVerdict,
    compare_paired_scores,
    compare_with_human_annotations,
)


def test_clear_improvement_ships() -> None:
    champion = [100, 102, 98, 101, 99, 100, 103, 97]
    challenger = [106, 107, 103, 106, 104, 105, 108, 102]
    res = compare_paired_scores(champion, challenger)

    assert res.n == 8
    assert res.mean_diff == pytest.approx(5.125)
    assert res.standard_error > 0.0
    assert res.ci_lower > 0.0
    assert res.ci_upper >= res.ci_lower
    assert res.p_value < 0.05
    assert res.cohens_dz > 0.0
    assert res.significant is True
    assert res.verdict is GateVerdict.SHIP


def test_regression_does_not_ship() -> None:
    champion = [60, 62, 58, 61, 59, 60]
    challenger = [54, 57, 52, 56, 54, 55]
    res = compare_paired_scores(champion, challenger)

    assert res.mean_diff < 0.0
    assert res.ci_upper < 0.0
    assert res.p_value < 0.05
    assert res.cohens_dz < 0.0
    assert res.significant is True
    assert res.verdict is GateVerdict.DO_NOT_SHIP


def test_flat_noisy_difference_does_not_ship() -> None:
    champion = [80, 82, 79, 81, 78, 80]
    challenger = [81, 80, 80, 81, 79, 79]
    res = compare_paired_scores(champion, challenger)

    assert res.p_value >= 0.05
    assert res.significant is False
    assert res.verdict is GateVerdict.DO_NOT_SHIP


def test_lower_is_better_flips_direction() -> None:
    champion_latency = [250.0, 260.0, 240.0, 255.0, 245.0]
    challenger_latency = [180.0, 190.0, 175.0, 185.0, 170.0]
    cfg = ComparisonConfig(higher_is_better=False)
    res = compare_paired_scores(champion_latency, challenger_latency, config=cfg)

    assert res.mean_diff > 0.0
    assert res.ci_lower > 0.0
    assert res.p_value < 0.05
    assert res.verdict is GateVerdict.SHIP


def test_min_effect_size_blocks_trivial_win() -> None:
    champion = [10.0, 10.1, 9.9, 10.0, 10.2, 9.8]
    challenger = [10.05, 10.15, 9.95, 10.05, 10.25, 9.85]
    cfg = ComparisonConfig(min_mean_diff=0.5)
    res = compare_paired_scores(champion, challenger, config=cfg)

    assert res.significant is True
    assert res.verdict is GateVerdict.DO_NOT_SHIP


def test_compare_with_human_annotations_exact_match() -> None:
    records = [
        {
            "input": f"q{i}",
            "champion_output": "no",
            "challenger_output": "yes",
            "human_annotation": "yes",
        }
        for i in range(10)
    ] + [
        {
            "input": "q10",
            "champion_output": "yes",
            "challenger_output": "yes",
            "human_annotation": "yes",
        },
        {
            "input": "q11",
            "champion_output": "no",
            "challenger_output": "no",
            "human_annotation": "no",
        },
    ]
    res = compare_with_human_annotations(records)

    assert res.n == 12
    assert res.champion_mean == pytest.approx(2 / 12)
    assert res.challenger_mean == pytest.approx(1.0)
    assert res.p_value < 0.05
    assert res.verdict is GateVerdict.SHIP


def test_compare_with_human_annotations_custom_scorer() -> None:
    records = [
        {"champion_output": 10.0, "challenger_output": 12.0, "human_annotation": 12.0},
        {"champion_output": 20.0, "challenger_output": 25.0, "human_annotation": 24.0},
        {"champion_output": 15.0, "challenger_output": 18.0, "human_annotation": 18.0},
        {"champion_output": 30.0, "challenger_output": 33.0, "human_annotation": 34.0},
        {"champion_output": 25.0, "challenger_output": 29.0, "human_annotation": 30.0},
    ]
    res = compare_with_human_annotations(
        records,
        scorer=lambda out, truth: -abs(float(out) - float(truth)),
    )
    assert res.mean_diff > 0.0
    assert res.verdict is GateVerdict.SHIP


def test_compare_with_human_annotations_pairwise_preferences() -> None:
    records = [{"human_annotation": "challenger"} for _ in range(9)] + [
        {"human_annotation": "tie"},
        {"human_annotation": "champion"},
    ]
    res = compare_with_human_annotations(records)
    assert res.n == 11
    assert res.mean_diff > 0.0
    assert res.p_value < 0.05
    assert res.verdict is GateVerdict.SHIP


def test_deterministic_seeding() -> None:
    champion = [1.0, 2.0, 3.0, 4.0, 5.0]
    challenger = [1.5, 2.2, 3.8, 3.9, 5.4]
    r1 = compare_paired_scores(champion, challenger)
    r2 = compare_paired_scores(champion, challenger)
    assert r1 == r2


def test_zero_variance_identical_scores() -> None:
    scores = [5.0, 5.0, 5.0, 5.0, 5.0]
    res = compare_paired_scores(scores, scores)
    assert res.mean_diff == 0.0
    assert res.std_diff == 0.0
    assert res.standard_error == 0.0
    assert res.ci_lower == 0.0
    assert res.ci_upper == 0.0
    assert res.p_value == 1.0
    assert res.cohens_dz == 0.0
    assert res.verdict is GateVerdict.DO_NOT_SHIP


def test_zero_variance_constant_improvement() -> None:
    champion = [1.0, 2.0, 3.0, 4.0, 5.0]
    challenger = [2.0, 3.0, 4.0, 5.0, 6.0]
    cfg = ComparisonConfig(n_bootstrap=500)
    res = compare_paired_scores(champion, challenger, config=cfg)

    assert res.mean_diff == 1.0
    assert res.std_diff == 0.0
    assert res.standard_error == 0.0
    assert res.ci_lower == 1.0
    assert res.ci_upper == 1.0
    assert res.p_value == pytest.approx(1.0 / 501.0)
    assert math.isinf(res.cohens_dz) and res.cohens_dz > 0
    assert res.verdict is GateVerdict.SHIP


@pytest.mark.parametrize(
    ("champ", "chal"),
    [
        ([1.0], [2.0]),
        ([1.0, 2.0], [1.0]),
        ([1.0, float("nan")], [1.0, 2.0]),
        ([1.0, 2.0], [1.0, float("inf")]),
    ],
)
def test_validation_errors(champ: list[float], chal: list[float]) -> None:
    with pytest.raises(ValueError):
        compare_paired_scores(champ, chal)


def test_constant_float_array_1ulp_treated_as_zero_variance() -> None:
    import numpy as np

    from apoptosis.stats.bootstrap import (
        bootstrap_confidence_interval,
        compute_paired_bootstrap_stats,
        null_shifted_bootstrap_p_value,
    )
    from apoptosis.stats.descriptive import compute_cohens_dz, compute_paired_differences

    diffs = np.array([0.3, 0.3, 0.3], dtype=np.float64)
    assert math.isinf(compute_cohens_dz(diffs)) and compute_cohens_dz(diffs) > 0
    assert bootstrap_confidence_interval(diffs, n_bootstrap=100) == (0.3, 0.3)
    assert null_shifted_bootstrap_p_value(diffs, n_bootstrap=100) == pytest.approx(1.0 / 101.0)

    stats = compute_paired_bootstrap_stats([0.0, 0.0, 0.0], [0.3, 0.3, 0.3], n_bootstrap=100)
    assert stats.std_diff == 0.0
    assert stats.ci_lower == 0.3
    assert stats.ci_upper == 0.3
    assert math.isinf(stats.cohens_dz)

    with pytest.raises(ValueError, match="At least 2 observations"):
        compute_cohens_dz(np.array([0.3]))

    with pytest.raises(ValueError, match="non-finite"):
        compute_paired_differences([-1e308, -1e308], [1e308, 1e308])


def test_bootstrap_param_validation() -> None:
    import numpy as np

    from apoptosis.stats.bootstrap import (
        bootstrap_confidence_interval,
        compute_paired_bootstrap_stats,
        null_shifted_bootstrap_p_value,
    )

    diffs = np.array([0.1, 0.2, 0.3])
    for bad_alpha in (0.0, 1.0, -0.1, 1.1, float("nan")):
        with pytest.raises(ValueError, match="alpha"):
            bootstrap_confidence_interval(diffs, alpha=bad_alpha)
        with pytest.raises(ValueError, match="alpha"):
            compute_paired_bootstrap_stats([1.0, 2.0, 3.0], [1.1, 2.2, 3.3], alpha=bad_alpha)

    for bad_n in (0, -5):
        with pytest.raises(ValueError, match="n_bootstrap"):
            bootstrap_confidence_interval(diffs, n_bootstrap=bad_n)
        with pytest.raises(ValueError, match="n_bootstrap"):
            null_shifted_bootstrap_p_value(diffs, n_bootstrap=bad_n)
        with pytest.raises(ValueError, match="n_bootstrap"):
            compute_paired_bootstrap_stats([1.0, 2.0, 3.0], [1.1, 2.2, 3.3], n_bootstrap=bad_n)


def test_decision_verdict_messages() -> None:
    from apoptosis.checks.decision import decide_superiority_verdict

    cfg = ComparisonConfig(alpha=0.05)
    v_ns, r_ns = decide_superiority_verdict(
        mean_diff=0.5, p_value=0.01, cohens_dz=0.5, significant=False, cfg=cfg
    )
    assert v_ns is GateVerdict.DO_NOT_SHIP
    assert ">=" not in r_ns
    assert "alpha=0.05" in r_ns

    v_tie, r_tie = decide_superiority_verdict(
        mean_diff=0.0, p_value=0.01, cohens_dz=0.0, significant=True, cfg=cfg
    )
    assert v_tie is GateVerdict.DO_NOT_SHIP
    assert "tied" in r_tie

    v_reg, r_reg = decide_superiority_verdict(
        mean_diff=-0.2, p_value=0.01, cohens_dz=-0.5, significant=True, cfg=cfg
    )
    assert v_reg is GateVerdict.DO_NOT_SHIP
    assert "regressed" in r_reg


def test_human_annotation_missing_one_model_col_raises() -> None:
    with pytest.raises(ValueError, match="challenger_output"):
        compare_with_human_annotations(
            [
                {"champion_output": "a", "human_annotation": "a"},
                {"champion_output": "b", "human_annotation": "b"},
            ]
        )
    with pytest.raises(ValueError, match="champion_output"):
        compare_with_human_annotations(
            [
                {"challenger_output": "a", "human_annotation": "a"},
                {"challenger_output": "b", "human_annotation": "b"},
            ]
        )


def test_small_sample_studentized_bootstrap_calibration() -> None:
    """Studentized bootstrap-t keeps n=10 Type I error <= 0.06 and skewed n=15 coverage >= 0.92."""
    import numpy as np

    from apoptosis.stats.bootstrap import compute_paired_bootstrap_stats

    rng = np.random.default_rng(777)
    trials = 400

    # Null n=10 Type I error
    rejections = 0
    zeros_10 = np.zeros(10)
    for i in range(trials):
        diffs = rng.normal(0.0, 1.0, size=10)
        res = compute_paired_bootstrap_stats(
            zeros_10, diffs, alpha=0.05, n_bootstrap=400, seed=1000 + i
        )
        if res.p_value < 0.05:
            rejections += 1
    assert rejections / trials <= 0.06

    # Skewed n=15 coverage (Exp(1) - 1 has true mean 0)
    covered = 0
    zeros_15 = np.zeros(15)
    for i in range(trials):
        diffs = rng.exponential(1.0, size=15) - 1.0
        res = compute_paired_bootstrap_stats(
            zeros_15, diffs, alpha=0.05, n_bootstrap=400, seed=5000 + i
        )
        if res.ci_lower <= 0.0 <= res.ci_upper:
            covered += 1
    assert covered / trials >= 0.92


def test_default_exact_match_scorer_numeric_and_nan() -> None:
    """Numeric-looking labels (1, 1.0, '1') match; None/NaN return 0.0."""
    from apoptosis.checks.paired import default_exact_match_scorer

    assert default_exact_match_scorer(1, "1") == 1.0
    assert default_exact_match_scorer(1.0, "1") == 1.0
    assert default_exact_match_scorer(1.0, 1) == 1.0
    assert default_exact_match_scorer(" 1 ", 1.0) == 1.0
    assert default_exact_match_scorer(1.5, "1.5") == 1.0
    assert default_exact_match_scorer(None, None) == 0.0
    assert default_exact_match_scorer(float("nan"), float("nan")) == 0.0
    assert default_exact_match_scorer(None, "1") == 0.0


def test_derive_seed_row_order_independent() -> None:
    """Reordering rows does not change derive_seed."""
    import numpy as np

    from apoptosis.utils.seeding import derive_seed

    arr = np.array([0.3, -0.1, 0.5, 0.0, 0.2])
    permuted = np.array([0.5, 0.0, 0.3, 0.2, -0.1])
    assert derive_seed(arr) == derive_seed(permuted)


def test_paired_comparison_series_index_alignment() -> None:
    """pd.Series inputs align by index and reject mismatched index sets."""
    import pandas as pd

    from apoptosis.checks.paired import run_paired_comparison_test

    s1 = pd.Series([0.5, 0.6, 0.7, 0.8], index=["a", "b", "c", "d"])
    s2 = pd.Series([0.9, 0.7, 0.6, 0.8], index=["d", "b", "a", "c"])
    res_series = run_paired_comparison_test(s1, s2, config=ComparisonConfig(seed=42))
    res_arr = run_paired_comparison_test(
        [0.5, 0.6, 0.7, 0.8], [0.6, 0.7, 0.8, 0.9], config=ComparisonConfig(seed=42)
    )
    assert res_series.mean_diff == pytest.approx(res_arr.mean_diff)

    s_mismatch = pd.Series([0.6, 0.7, 0.8, 0.9], index=["a", "b", "c", "e"])
    with pytest.raises(ValueError, match="indices do not match"):
        run_paired_comparison_test(s1, s_mismatch)


def test_paired_row_order_invariance_20_shuffles() -> None:
    """Shuffling paired rows 20 times yields bit-for-bit identical p_value, CIs, and verdict."""
    import numpy as np

    champion = np.array(
        [0.50, 0.62, 0.48, 0.71, 0.55, 0.60, 0.44, 0.68, 0.53, 0.59, 0.65, 0.51],
        dtype=np.float64,
    )
    challenger = np.array(
        [0.58, 0.60, 0.56, 0.70, 0.63, 0.64, 0.49, 0.66, 0.61, 0.62, 0.64, 0.59],
        dtype=np.float64,
    )
    cfg = ComparisonConfig(alpha=0.05, n_bootstrap=1000)
    baseline = compare_paired_scores(champion, challenger, config=cfg)

    rng = np.random.default_rng(2026)
    for _ in range(20):
        perm = rng.permutation(len(champion))
        shuffled = compare_paired_scores(champion[perm], challenger[perm], config=cfg)
        assert shuffled.p_value == baseline.p_value
        assert shuffled.ci_lower == baseline.ci_lower
        assert shuffled.ci_upper == baseline.ci_upper
        assert shuffled.verdict is baseline.verdict
