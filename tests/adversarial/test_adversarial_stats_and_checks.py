"""Adversarial edge-case tests for apoptosis stats, checks, and evaluation layers."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from apoptosis.checks.paired import (
    run_cold_start_test,
    run_human_annotation_test,
    run_paired_comparison_test,
)
from apoptosis.checks.slices import evaluate_slices, run_slice_regression_test
from apoptosis.config import ColumnMapping, EvaluationConfig, ThresholdSettings
from apoptosis.evaluation.runner import evaluate_from_config
from apoptosis.loaders import DataSourceConfig
from apoptosis.models import ComparisonConfig, GateVerdict
from apoptosis.stats.bootstrap import (
    bootstrap_confidence_interval,
    compute_paired_bootstrap_stats,
    null_shifted_bootstrap_p_value,
)
from apoptosis.stats.descriptive import (
    compute_cohens_dz,
    compute_paired_differences,
    compute_standard_error,
)
from apoptosis.stats.multiple_testing import holm_bonferroni

# ---------------------------------------------------------------------------
# 1. Zero-variance (std_diff == 0.0) edge cases
# ---------------------------------------------------------------------------


class TestZeroVarianceEdgeCases:
    def test_cohens_dz_zero_std_cases(self) -> None:
        assert compute_cohens_dz(np.array([0.0, 0.0, 0.0])) == 0.0
        assert compute_cohens_dz(np.array([0.25, 0.25, 0.25])) == math.inf
        assert compute_cohens_dz(np.array([-0.25, -0.25, -0.25])) == -math.inf

    def test_cohens_dz_1ulp_constant_float_and_n_lt_2(self) -> None:
        # [0.3, 0.3, 0.3] can have 1-ULP non-zero std in float64; must still be treated as zero-var.
        assert compute_cohens_dz(np.array([0.3, 0.3, 0.3])) == math.inf
        stats = compute_paired_bootstrap_stats([0.0, 0.0, 0.0], [0.3, 0.3, 0.3], n_bootstrap=200)
        assert stats.std_diff == 0.0
        assert stats.cohens_dz == math.inf

        with pytest.raises(ValueError, match="At least 2"):
            compute_cohens_dz(np.array([0.5]))
        with pytest.raises(ValueError, match="At least 2"):
            compute_cohens_dz(np.array([], dtype=np.float64))

    def test_bootstrap_ci_and_p_value_zero_std(self) -> None:
        zeros = np.array([0.0, 0.0, 0.0, 0.0])
        assert bootstrap_confidence_interval(zeros, n_bootstrap=200) == (0.0, 0.0)
        assert null_shifted_bootstrap_p_value(zeros, n_bootstrap=200) == 1.0

        pos = np.array([0.5, 0.5, 0.5, 0.5])
        assert bootstrap_confidence_interval(pos, n_bootstrap=200) == (0.5, 0.5)
        assert null_shifted_bootstrap_p_value(pos, n_bootstrap=200) == pytest.approx(1.0 / 201.0)

        neg = np.array([-0.5, -0.5, -0.5, -0.5])
        assert bootstrap_confidence_interval(neg, n_bootstrap=200) == (-0.5, -0.5)
        assert null_shifted_bootstrap_p_value(neg, n_bootstrap=200) == pytest.approx(1.0 / 201.0)

    @pytest.mark.parametrize(
        ("champ", "chal", "expected_dz", "expected_p", "expected_verdict"),
        [
            ([1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0], 0.0, 1.0, GateVerdict.DO_NOT_SHIP),
            ([1.0, 1.0, 1.0, 1.0], [1.5, 1.5, 1.5, 1.5], math.inf, 1.0 / 201.0, GateVerdict.SHIP),
            (
                [1.5, 1.5, 1.5, 1.5],
                [1.0, 1.0, 1.0, 1.0],
                -math.inf,
                1.0 / 201.0,
                GateVerdict.DO_NOT_SHIP,
            ),
        ],
    )
    def test_paired_comparison_zero_std_verdicts(
        self,
        champ: list[float],
        chal: list[float],
        expected_dz: float,
        expected_p: float,
        expected_verdict: GateVerdict,
    ) -> None:
        cfg = ComparisonConfig(n_bootstrap=200, alpha=0.05)
        res = run_paired_comparison_test(champ, chal, config=cfg)
        assert res.std_diff == 0.0
        assert res.standard_error == 0.0
        assert res.ci_lower == res.mean_diff
        assert res.ci_upper == res.mean_diff
        assert res.cohens_dz == expected_dz
        assert res.p_value == pytest.approx(expected_p)
        assert res.verdict is expected_verdict

    def test_cold_start_constant_scores_at_and_around_floor(self) -> None:
        cfg = ComparisonConfig(n_bootstrap=200, alpha=0.05)
        at_floor = run_cold_start_test([0.8, 0.8, 0.8, 0.8], target_floor=0.8, config=cfg)
        assert at_floor.verdict is GateVerdict.DO_NOT_SHIP
        assert at_floor.p_value == 1.0

        above_floor = run_cold_start_test([0.9, 0.9, 0.9, 0.9], target_floor=0.8, config=cfg)
        assert above_floor.verdict is GateVerdict.SHIP

        below_floor = run_cold_start_test([0.7, 0.7, 0.7, 0.7], target_floor=0.8, config=cfg)
        assert below_floor.verdict is GateVerdict.DO_NOT_SHIP


# ---------------------------------------------------------------------------
# 2. Holm-Bonferroni edge cases
# ---------------------------------------------------------------------------


class TestHolmBonferroniEdgeCases:
    def test_empty_input(self) -> None:
        adj, rej = holm_bonferroni([])
        assert adj == []
        assert rej == []

    def test_boundary_zeros_and_ones(self) -> None:
        adj, rej = holm_bonferroni([0.0, 1.0, 0.0, 1.0], alpha=0.05)
        assert adj == [0.0, 1.0, 0.0, 1.0]
        assert rej == [True, False, True, False]

        adj_all_one, rej_all_one = holm_bonferroni([1.0, 1.0, 1.0], alpha=0.05)
        assert adj_all_one == [1.0, 1.0, 1.0]
        assert rej_all_one == [False, False, False]

    def test_unsorted_inputs_preserve_order(self) -> None:
        p_vals = [0.04, 0.001, 0.50, 0.01]
        adj, rej = holm_bonferroni(p_vals, alpha=0.05)
        # Sorted order: 0.001 (k=1, thr=0.0125 -> True, adj=0.004)
        #               0.01  (k=2, thr=0.01667 -> True, adj=0.03)
        #               0.04  (k=3, thr=0.025 -> False, adj=0.08)
        #               0.50  (k=4, thr=0.05 -> False, adj=0.50)
        assert rej == [False, True, False, True]
        assert adj == pytest.approx([0.08, 0.004, 0.50, 0.03])

    def test_120_slices_with_mixed_extremes(self) -> None:
        p_vals = [1.0] * 100 + [0.0] * 10 + [0.0001, 0.001, 0.02, 0.05] + [0.5] * 6
        assert len(p_vals) == 120
        adj, rej = holm_bonferroni(p_vals, alpha=0.05)
        assert len(adj) == 120
        assert len(rej) == 120
        # All p=0.0 should be rejected with adj=0.0
        for i in range(100, 110):
            assert adj[i] == 0.0
            assert rej[i] is True
        # p=0.0001 at k=11 -> m - k + 1 = 110 -> thr = 0.05/110 = 0.0004545 -> rejected
        assert rej[110] is True
        assert adj[110] == pytest.approx(110 * 0.0001)
        # p=0.001 at k=12 -> m - k + 1 = 109 -> thr = 0.05/109 = 0.0004587 -> not rejected
        assert rej[111] is False
        # All p=1.0 should not be rejected and have adj=1.0
        for i in range(100):
            assert adj[i] == 1.0
            assert rej[i] is False

    @pytest.mark.parametrize(
        "bad_p",
        [-1e-9, -0.5, 1.00001, 2.0, float("nan"), float("inf"), float("-inf")],
    )
    def test_invalid_p_values_raise(self, bad_p: float) -> None:
        with pytest.raises(ValueError, match="Invalid p-value"):
            holm_bonferroni([0.01, bad_p, 0.5])


# ---------------------------------------------------------------------------
# 3. Slice regression tests (single-item slices, higher_is_better=False)
# ---------------------------------------------------------------------------


class TestSliceRegressionEdgeCases:
    def test_single_item_slices_policy_inconclusive_and_warn_skip(self) -> None:
        labels = ["singleton_a", "valid", "valid", "valid", "singleton_b"]
        champ = [0.5, 0.8, 0.9, 0.85, 0.5]
        chal = [0.1, 0.82, 0.92, 0.87, 0.1]

        # Default policy="inconclusive": small slices are NOT silently dropped
        cfg_inc = ComparisonConfig(n_bootstrap=200, seed=7)
        report_inc = evaluate_slices(labels, champ, chal, config=cfg_inc)
        assert [s.slice_name for s in report_inc.slices] == ["valid"]
        assert report_inc.inconclusive_slices == ["singleton_a", "singleton_b"]
        assert report_inc.verdict is GateVerdict.INCONCLUSIVE

        # Policy="warn_skip": small slices are skipped with visible warning
        cfg_skip = ComparisonConfig(n_bootstrap=200, seed=7, small_slice_policy="warn_skip")
        report_skip = evaluate_slices(labels, champ, chal, config=cfg_skip)
        assert [s.slice_name for s in report_skip.slices] == ["valid"]
        assert report_skip.skipped_slices == ["singleton_a", "singleton_b"]
        assert report_skip.warnings
        assert report_skip.verdict is GateVerdict.SHIP

    def test_all_single_item_slices_behavior(self) -> None:
        labels = ["s1", "s2", "s3"]
        champ = [0.5, 0.6, 0.7]
        chal = [0.4, 0.5, 0.6]
        # Default policy="inconclusive" returns INCONCLUSIVE
        report = run_slice_regression_test(labels, champ, chal)
        assert report.verdict is GateVerdict.INCONCLUSIVE
        assert report.inconclusive_slices == ["s1", "s2", "s3"]

        # Policy="warn_skip" raises when no slices meet min_slice_n
        cfg_skip = ComparisonConfig(small_slice_policy="warn_skip")
        with pytest.raises(ValueError, match="at least 2 paired observations"):
            run_slice_regression_test(labels, champ, chal, config=cfg_skip)

    def test_higher_is_better_false_detects_latency_regression(self) -> None:
        # Lower latency is better: Challenger is much slower in slice_b -> regression!
        labels = ["slice_a"] * 6 + ["slice_b"] * 6
        champ = [100.0] * 6 + [100.0, 102.0, 98.0, 101.0, 99.0, 100.0]
        chal = [90.0, 92.0, 88.0, 91.0, 89.0, 90.0] + [200.0, 205.0, 198.0, 202.0, 199.0, 201.0]
        cfg = ComparisonConfig(n_bootstrap=300, higher_is_better=False, seed=123)

        report = run_slice_regression_test(labels, champ, chal, config=cfg)
        assert report.verdict is GateVerdict.DO_NOT_SHIP
        assert report.regressed_slices == ["slice_b"]
        by_name = {s.slice_name: s for s in report.slices}
        assert by_name["slice_a"].regressed is False
        assert by_name["slice_a"].result.mean_diff > 0.0
        assert by_name["slice_b"].regressed is True
        assert by_name["slice_b"].result.mean_diff < 0.0

    def test_higher_is_better_false_ships_when_all_slices_improve(self) -> None:
        labels = ["slice_a"] * 5 + ["slice_b"] * 5
        champ = [100.0, 101.0, 99.0, 102.0, 98.0] * 2
        chal = [80.0, 81.0, 79.0, 82.0, 78.0] * 2
        cfg = ComparisonConfig(n_bootstrap=300, higher_is_better=False, seed=123)

        report = run_slice_regression_test(labels, champ, chal, config=cfg)
        assert report.verdict is GateVerdict.SHIP
        assert report.regressed_slices == []

    def test_slice_length_mismatch_raises(self) -> None:
        with pytest.raises(ValueError, match="equal length"):
            run_slice_regression_test(["a", "b"], [1.0, 2.0, 3.0], [1.0, 2.0])


# ---------------------------------------------------------------------------
# 4. Bootstrap determinism, n=2 boundary, and array validation
# ---------------------------------------------------------------------------


class TestBootstrapDeterminismAndBoundaries:
    def test_seed_none_is_deterministic_for_same_data(self) -> None:
        champ = [0.60, 0.72, 0.65, 0.80, 0.55, 0.77]
        chal = [0.68, 0.75, 0.64, 0.85, 0.62, 0.81]
        s1 = compute_paired_bootstrap_stats(champ, chal, n_bootstrap=500, seed=None)
        s2 = compute_paired_bootstrap_stats(champ, chal, n_bootstrap=500, seed=None)
        assert s1 == s2

    def test_explicit_seed_determinism_and_variation(self) -> None:
        champ = [0.60, 0.72, 0.65, 0.80, 0.55, 0.77]
        chal = [0.68, 0.75, 0.64, 0.85, 0.62, 0.81]
        s_a1 = compute_paired_bootstrap_stats(champ, chal, n_bootstrap=500, seed=42)
        s_a2 = compute_paired_bootstrap_stats(champ, chal, n_bootstrap=500, seed=42)
        s_b = compute_paired_bootstrap_stats(champ, chal, n_bootstrap=500, seed=99)
        assert s_a1 == s_a2
        assert (s_a1.ci_lower, s_a1.ci_upper) != (s_b.ci_lower, s_b.ci_upper)

    def test_n_equals_2_minimum_boundary(self) -> None:
        stats = compute_paired_bootstrap_stats([0.4, 0.6], [0.5, 0.8], n_bootstrap=200, seed=1)
        assert stats.n == 2
        assert stats.mean_diff == pytest.approx(0.15)
        assert math.isfinite(stats.p_value)
        assert math.isfinite(stats.cohens_dz)

    @pytest.mark.parametrize("n", [0, 1])
    def test_below_minimum_n_raises(self, n: int) -> None:
        arr = [0.5] * n
        with pytest.raises(ValueError, match="At least 2"):
            compute_paired_bootstrap_stats(arr, arr, n_bootstrap=200)
        with pytest.raises(ValueError, match="At least 2"):
            compute_standard_error(np.asarray(arr, dtype=np.float64))

    @pytest.mark.parametrize("bad_val", [float("nan"), float("inf"), float("-inf")])
    def test_nan_and_inf_rejected(self, bad_val: float) -> None:
        with pytest.raises(ValueError, match="NaN or Inf"):
            compute_paired_differences([0.5, bad_val], [0.6, 0.7])
        with pytest.raises(ValueError, match="NaN or Inf"):
            compute_paired_differences([0.5, 0.6], [0.6, bad_val])

    @pytest.mark.parametrize("bad_alpha", [0.0, 1.0, -0.1, 1.5])
    def test_invalid_alpha_rejected(self, bad_alpha: float) -> None:
        diffs = np.array([0.1, 0.2, 0.3])
        with pytest.raises(ValueError, match="alpha"):
            bootstrap_confidence_interval(diffs, alpha=bad_alpha, n_bootstrap=100)

    @pytest.mark.parametrize("bad_n_boot", [0, -5])
    def test_invalid_n_bootstrap_rejected(self, bad_n_boot: int) -> None:
        diffs = np.array([0.1, 0.2, 0.3])
        with pytest.raises(ValueError, match="n_bootstrap"):
            bootstrap_confidence_interval(diffs, n_bootstrap=bad_n_boot)
        with pytest.raises(ValueError, match="n_bootstrap"):
            null_shifted_bootstrap_p_value(diffs, n_bootstrap=bad_n_boot)


# ---------------------------------------------------------------------------
# 5. Config-driven evaluation & human annotation edge cases
# ---------------------------------------------------------------------------


class TestEvaluationConfigEdgeCases:
    def test_missing_declared_column_raises(self, tmp_path: Path) -> None:
        csv_path = tmp_path / "data.csv"
        pd.DataFrame({"champ": [0.5, 0.6], "chal": [0.7, 0.8]}).to_csv(csv_path, index=False)

        cfg = EvaluationConfig(
            source=DataSourceConfig(uri=str(csv_path)),
            columns=ColumnMapping(
                champion_col="champ",
                challenger_col="chal",
                slice_col="nonexistent_slice",
            ),
        )
        with pytest.raises(ValueError, match="Declared columns not found in dataset"):
            evaluate_from_config(cfg)

    def test_scenario_3_missing_target_floor_raises(self, tmp_path: Path) -> None:
        csv_path = tmp_path / "cold_start.csv"
        pd.DataFrame(
            {"chal": [0.85, 0.90, 0.88, 0.92], "human": [0.85, 0.90, 0.88, 0.92]}
        ).to_csv(csv_path, index=False)

        cfg = EvaluationConfig(
            source=DataSourceConfig(uri=str(csv_path)),
            columns=ColumnMapping(challenger_col="chal", human_annotation_cols=["human"]),
            thresholds=ThresholdSettings(target_floor=None, n_bootstrap=200),
        )
        with pytest.raises(ValueError, match="requires 'thresholds.target_floor'"):
            evaluate_from_config(cfg)

    def test_scenario_3_with_target_floor_succeeds(self, tmp_path: Path) -> None:
        csv_path = tmp_path / "cold_start_ok.csv"
        pd.DataFrame(
            {
                "chal": [0.85, 0.90, 0.88, 0.92, 0.89],
                "human": [0.85, 0.90, 0.88, 0.92, 0.89],
            }
        ).to_csv(csv_path, index=False)

        cfg = EvaluationConfig(
            source=DataSourceConfig(uri=str(csv_path)),
            columns=ColumnMapping(challenger_col="chal", human_annotation_cols=["human"]),
            thresholds=ThresholdSettings(target_floor=0.70, n_bootstrap=200, seed=11),
        )
        report = evaluate_from_config(cfg)
        assert report.overall is not None
        assert report.verdict is GateVerdict.SHIP

    def test_scenario_3_with_scenario_16_slices_detects_slice_regression(
        self, tmp_path: Path
    ) -> None:
        csv_path = tmp_path / "cold_start_slices.csv"
        pd.DataFrame(
            {
                "chal": [0.95, 0.96, 0.94, 0.95, 0.97, 0.30, 0.32, 0.28, 0.31, 0.29],
                "human": [1.0] * 10,
                "slice": ["good"] * 5 + ["bad"] * 5,
            }
        ).to_csv(csv_path, index=False)

        cfg = EvaluationConfig(
            source=DataSourceConfig(uri=str(csv_path)),
            columns=ColumnMapping(
                challenger_col="chal",
                human_annotation_cols=["human"],
                slice_col="slice",
            ),
            thresholds=ThresholdSettings(target_floor=0.55, n_bootstrap=300, seed=19),
        )
        report = evaluate_from_config(cfg)
        assert 3 in report.plan.scenario_ids
        assert 16 in report.plan.scenario_ids
        assert report.slices is not None
        assert report.slices.regressed_slices == ["bad"]
        assert report.verdict is GateVerdict.DO_NOT_SHIP

    def test_human_annotation_partial_model_col_raises_naming_missing_col(self) -> None:
        df_missing_chal = pd.DataFrame(
            {
                "champion_output": ["Paris", "Berlin"],
                "human_annotation": ["Paris", "Berlin"],
            }
        )
        with pytest.raises(ValueError, match="challenger_output"):
            run_human_annotation_test(df_missing_chal)

        df_missing_champ = pd.DataFrame(
            {
                "challenger_output": ["Paris", "Berlin"],
                "human_annotation": ["Paris", "Berlin"],
            }
        )
        with pytest.raises(ValueError, match="champion_output"):
            run_human_annotation_test(df_missing_champ)
