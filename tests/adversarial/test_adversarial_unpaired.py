"""Adversarial edge-case tests for Scenario 19 (Unpaired / Shadow Traffic Comparison)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from apoptosis.checks.unpaired import run_unpaired_comparison_test
from apoptosis.config import (
    ColumnMapping,
    DataConfig,
    EvaluationConfig,
    ThresholdSettings,
)
from apoptosis.evaluation.runner import evaluate_from_config
from apoptosis.evaluation.scoring import score_model_column
from apoptosis.loaders import DataSourceConfig
from apoptosis.models import ComparisonConfig, GateVerdict
from apoptosis.stats.unpaired import compute_unpaired_bootstrap_stats

# ---------------------------------------------------------------------------
# 1. Statistical edge cases (stats/unpaired.py)
# ---------------------------------------------------------------------------


class TestUnpairedStatsEdgeCases:
    @pytest.mark.parametrize("bad_n", [0, 1])
    def test_n_lt_2_raises(self, bad_n: int) -> None:
        bad = [0.5] * bad_n
        good = [0.5, 0.6, 0.7]
        with pytest.raises(ValueError, match="At least 2 champion"):
            compute_unpaired_bootstrap_stats(bad, good, n_bootstrap=100)
        with pytest.raises(ValueError, match="At least 2 challenger"):
            compute_unpaired_bootstrap_stats(good, bad, n_bootstrap=100)

    @pytest.mark.parametrize("bad_val", [float("nan"), float("inf"), float("-inf")])
    def test_nan_and_inf_rejected(self, bad_val: float) -> None:
        with pytest.raises(ValueError, match="NaN or Inf"):
            compute_unpaired_bootstrap_stats([0.5, bad_val], [0.6, 0.7], n_bootstrap=100)
        with pytest.raises(ValueError, match="NaN or Inf"):
            compute_unpaired_bootstrap_stats([0.5, 0.6], [0.6, bad_val], n_bootstrap=100)

    @pytest.mark.parametrize("bad_alpha", [0.0, 1.0, -0.1, float("nan")])
    def test_invalid_alpha_raises(self, bad_alpha: float) -> None:
        with pytest.raises(ValueError, match="alpha"):
            compute_unpaired_bootstrap_stats(
                [0.5, 0.6], [0.7, 0.8], alpha=bad_alpha, n_bootstrap=100
            )

    @pytest.mark.parametrize("bad_boot", [0, -5])
    def test_invalid_n_bootstrap_raises(self, bad_boot: int) -> None:
        with pytest.raises(ValueError, match="n_bootstrap"):
            compute_unpaired_bootstrap_stats([0.5, 0.6], [0.7, 0.8], n_bootstrap=bad_boot)

    def test_all_constant_identical_arrays(self) -> None:
        stats = compute_unpaired_bootstrap_stats(
            [0.5, 0.5, 0.5], [0.5, 0.5, 0.5], n_bootstrap=200
        )
        assert stats.standard_error == 0.0
        assert stats.mean_diff == 0.0
        assert stats.cohens_d == 0.0
        assert stats.ci_lower == 0.0
        assert stats.ci_upper == 0.0
        assert stats.p_value == 1.0

    def test_constant_but_different_arrays_zero_pooled_variance(self) -> None:
        stats_pos = compute_unpaired_bootstrap_stats(
            [0.5, 0.5, 0.5, 0.5], [0.8, 0.8, 0.8, 0.8], n_bootstrap=300, seed=7
        )
        assert stats_pos.standard_error == 0.0
        assert stats_pos.mean_diff == pytest.approx(0.3)
        assert stats_pos.cohens_d == math.inf
        assert stats_pos.ci_lower == pytest.approx(0.3)
        assert stats_pos.ci_upper == pytest.approx(0.3)
        assert 0.0 < stats_pos.p_value <= 1.0

        stats_neg = compute_unpaired_bootstrap_stats(
            [0.8, 0.8, 0.8, 0.8], [0.5, 0.5, 0.5, 0.5], n_bootstrap=300, seed=7
        )
        assert stats_neg.mean_diff == pytest.approx(-0.3)
        assert stats_neg.cohens_d == -math.inf

    def test_higher_is_better_false_symmetry(self) -> None:
        champ = [100.0, 105.0, 98.0, 102.0, 101.0]
        chal = [80.0, 82.0, 79.0, 85.0, 81.0]
        s_true = compute_unpaired_bootstrap_stats(
            champ, chal, n_bootstrap=400, higher_is_better=True, seed=None
        )
        s_false = compute_unpaired_bootstrap_stats(
            champ, chal, n_bootstrap=400, higher_is_better=False, seed=None
        )
        assert s_false.mean_diff == pytest.approx(-s_true.mean_diff)
        assert s_false.cohens_d == pytest.approx(-s_true.cohens_d)
        assert s_false.ci_lower == pytest.approx(-s_true.ci_upper)
        assert s_false.ci_upper == pytest.approx(-s_true.ci_lower)
        assert s_false.p_value == pytest.approx(s_true.p_value)
        assert s_false.standard_error == pytest.approx(s_true.standard_error)

    def test_extreme_sample_imbalance_n2_vs_n100(self) -> None:
        rng = np.random.default_rng(123)
        champ = [0.2, 0.25]
        chal = rng.normal(loc=0.8, scale=0.05, size=100)
        stats = compute_unpaired_bootstrap_stats(champ, chal, n_bootstrap=300, seed=42)
        assert stats.n_champion == 2
        assert stats.n_challenger == 100
        assert math.isfinite(stats.standard_error)
        assert math.isfinite(stats.cohens_d)
        assert stats.ci_lower <= stats.mean_diff <= stats.ci_upper
        assert 0.0 < stats.p_value <= 1.0

    def test_seed_none_determinism(self) -> None:
        champ = [0.5, 0.6, 0.55, 0.52]
        chal = [0.7, 0.75, 0.72]
        s1 = compute_unpaired_bootstrap_stats(champ, chal, n_bootstrap=300, seed=None)
        s2 = compute_unpaired_bootstrap_stats(champ, chal, n_bootstrap=300, seed=None)
        assert s1 == s2


# ---------------------------------------------------------------------------
# 2. Checks, scoring(drop_na=True), and runner Scenario 19 integration
# ---------------------------------------------------------------------------


class TestUnpairedChecksAndRunner:
    def test_run_unpaired_comparison_test_verdicts(self) -> None:
        cfg = ComparisonConfig(n_bootstrap=300, seed=11)
        ship_res = run_unpaired_comparison_test(
            [0.40, 0.42, 0.38, 0.41, 0.39],
            [0.85, 0.88, 0.82, 0.86],
            config=cfg,
        )
        assert ship_res.verdict is GateVerdict.SHIP
        assert ship_res.n_champion == 5
        assert ship_res.n_challenger == 4

        reg_res = run_unpaired_comparison_test(
            [0.85, 0.88, 0.82, 0.86],
            [0.40, 0.42, 0.38, 0.41, 0.39],
            config=cfg,
        )
        assert reg_res.verdict is GateVerdict.DO_NOT_SHIP

    def test_score_model_column_drop_na_numeric_and_string(self) -> None:
        df_num = pd.DataFrame({"champ": [0.5, float("nan"), 0.7, None]})
        assert score_model_column(df_num, "champ", None, drop_na=True) == [0.5, 0.7]

        df_str = pd.DataFrame(
            {
                "chal": ["Paris", None, "Berlin", "Madrid"],
                "human": ["Paris", "Rome", None, "Madrid"],
            }
        )
        assert score_model_column(df_str, "chal", "human", drop_na=True) == [1.0, 1.0]

    def test_evaluate_from_config_scenario_19_stacked_shadow_traffic(self, tmp_path: Path) -> None:
        csv_path = tmp_path / "shadow.csv"
        pd.DataFrame(
            {
                "champ": [0.40, 0.42, 0.39, 0.41, None, None, None, None, None],
                "chal": [None, None, None, None, 0.82, 0.85, 0.80, 0.84, 0.83],
            }
        ).to_csv(csv_path, index=False)

        cfg = EvaluationConfig(
            data=DataConfig(
                source=DataSourceConfig(uri=str(csv_path)),
                columns=ColumnMapping(
                    champion_col="champ",
                    challenger_col="chal",
                    human_annotation_cols=["champ"],
                    paired_items=False,
                ),
            ),
            hyperparameters=ThresholdSettings(n_bootstrap=300, seed=5),
        )
        report = evaluate_from_config(cfg)
        assert 19 in report.plan.scenario_ids
        assert report.overall is None
        assert report.unpaired is not None
        assert report.unpaired.n_champion == 4
        assert report.unpaired.n_challenger == 5
        assert report.verdict is GateVerdict.SHIP

    def test_evaluate_from_config_scenario_19_with_slice_col_skips_slices(
        self, tmp_path: Path
    ) -> None:
        csv_path = tmp_path / "shadow_slices.csv"
        pd.DataFrame(
            {
                "champ": [0.40, 0.42, 0.39, 0.41, None, None, None, None],
                "chal": [None, None, None, None, 0.82, 0.85, 0.80, 0.84],
                "slice": ["a", "a", "b", "b", "a", "a", "b", "b"],
            }
        ).to_csv(csv_path, index=False)

        cfg = EvaluationConfig(
            data=DataConfig(
                source=DataSourceConfig(uri=str(csv_path)),
                columns=ColumnMapping(
                    champion_col="champ",
                    challenger_col="chal",
                    human_annotation_cols=["champ"],
                    paired_items=False,
                    slice_col="slice",
                ),
            ),
            hyperparameters=ThresholdSettings(n_bootstrap=200, seed=5),
        )
        report = evaluate_from_config(cfg)
        assert 19 in report.plan.scenario_ids
        assert 16 in report.plan.scenario_ids
        assert report.unpaired is not None
        assert report.slices is None
