"""Adversarial edge-case tests for Scenarios 2 & 4 (Multi-Human IRR, Outliers & Consensus)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from apoptosis.checks.human_panel import run_human_panel_check
from apoptosis.config import (
    ColumnMapping,
    DataConfig,
    EvaluationConfig,
    ThresholdSettings,
)
from apoptosis.evaluation.runner import evaluate_from_config
from apoptosis.evaluation.scoring import score_model_column
from apoptosis.loaders import DataSourceConfig
from apoptosis.models import GateVerdict
from apoptosis.stats.agreement import InterRaterAnalyzer, compute_inter_rater_agreement

# ---------------------------------------------------------------------------
# 1. Pure statistical agreement edge cases (stats/agreement.py)
# ---------------------------------------------------------------------------


class TestAgreementStatsEdgeCases:
    def test_all_same_single_category_ratings(self) -> None:
        ratings = [
            ["yes", "yes", "yes"],
            ["yes", "yes", "yes"],
            ["yes", "yes", "yes"],
            ["yes", "yes", "yes"],
        ]
        summary = compute_inter_rater_agreement(ratings)
        assert summary.fleiss_kappa == 1.0
        assert summary.krippendorff_alpha == 1.0
        assert all(pk.kappa == 1.0 for pk in summary.pairwise_kappas)
        assert summary.outlier_raters == []
        assert summary.consensus == ["yes", "yes", "yes", "yes"]

    def test_all_raters_missing_on_a_row_gives_none_consensus(self) -> None:
        ratings = [
            ["A", "A", "A"],
            [None, float("nan"), None],
            ["B", "B", "A"],
        ]
        summary = compute_inter_rater_agreement(ratings)
        assert summary.consensus == ["A", None, "B"]
        assert summary.fleiss_kappa > 0.0

    def test_all_rows_missing_returns_zero_agreement(self) -> None:
        ratings = [
            [None, None],
            [float("nan"), None],
            [None, float("nan")],
        ]
        summary = compute_inter_rater_agreement(ratings)
        assert summary.fleiss_kappa == 0.0
        assert summary.krippendorff_alpha == 0.0
        assert summary.pairwise_kappas[0].kappa == 0.0
        assert summary.consensus == [None, None, None]

    def test_cohens_kappa_one_rater_zero_variance_other_does_not(self) -> None:
        ratings = [
            ["A", "A"],
            ["A", "A"],
            ["A", "B"],
            ["A", "B"],
        ]
        analyzer = InterRaterAnalyzer(ratings)
        assert analyzer.cohens_kappa(0, 1) == 0.0

    def test_cohens_kappa_both_raters_constant_different_categories(self) -> None:
        ratings = [
            ["A", "B"],
            ["A", "B"],
            ["A", "B"],
        ]
        analyzer = InterRaterAnalyzer(ratings)
        assert analyzer.cohens_kappa(0, 1) == 0.0

    def test_n_raters_equals_2_never_flags_outliers(self) -> None:
        # Complete disagreement between 2 raters -> kappa < 0, but outlier_raters must be []
        ratings = [
            ["A", "B"],
            ["B", "A"],
            ["A", "B"],
            ["B", "A"],
        ]
        summary = compute_inter_rater_agreement(ratings)
        assert summary.n_raters == 2
        assert summary.pairwise_kappas[0].kappa < 0.0
        assert summary.outlier_raters == []

    def test_n_raters_3_flags_adversarial_outlier(self) -> None:
        # Raters 0 and 1 agree; rater 2 is inverted
        ratings = [
            ["A", "A", "B"],
            ["A", "A", "B"],
            ["B", "B", "A"],
            ["B", "B", "A"],
            ["A", "A", "B"],
            ["B", "B", "A"],
        ]
        summary = compute_inter_rater_agreement(ratings)
        assert summary.outlier_raters == [2]

    def test_numeric_krippendorff_interval_constant_values(self) -> None:
        ratings = np.array([[0.5, 0.5, 0.5], [0.5, 0.5, 0.5], [0.5, 0.5, 0.5]])
        summary = compute_inter_rater_agreement(ratings, is_numeric=True)
        assert summary.krippendorff_alpha == 1.0
        assert summary.consensus == [0.5, 0.5, 0.5]

    @pytest.mark.parametrize(
        "bad_ratings",
        [
            [["A", "A"]],  # n_items < 2
            [["A"], ["B"]],  # n_raters < 2
            [["A", "A"], ["B"]],  # ragged
            "not_a_matrix",
        ],
    )
    def test_invalid_ratings_raise(self, bad_ratings: object) -> None:
        with pytest.raises(ValueError):
            compute_inter_rater_agreement(bad_ratings)  # type: ignore[arg-type]

    def test_invalid_threshold_and_non_numeric_raise(self) -> None:
        with pytest.raises(ValueError, match="outlier_drop_threshold"):
            compute_inter_rater_agreement([["A", "A"], ["B", "B"]], outlier_drop_threshold=-0.1)
        with pytest.raises(ValueError, match="Numeric rating expected"):
            compute_inter_rater_agreement([["bad", 1.0], [1.0, 1.0]], is_numeric=True)


# ---------------------------------------------------------------------------
# 2. Human panel check & Scenario 2 / 4 runner integration
# ---------------------------------------------------------------------------


class TestHumanPanelChecksAndRunner:
    def test_boolean_df_uses_fleiss_kappa_numeric_df_uses_alpha(self) -> None:
        df_bool = pd.DataFrame(
            {"r1": [True, False, True, False], "r2": [True, False, True, False]}
        )
        rep_bool = run_human_panel_check(df_bool)
        assert rep_bool.is_numeric is False
        assert rep_bool.primary_agreement_metric == "fleiss_kappa"
        assert rep_bool.primary_agreement_score == 1.0

        df_num = pd.DataFrame(
            {"r1": [1.0, 2.0, 3.0, 4.0], "r2": [1.0, 2.0, 3.0, 4.0]}
        )
        rep_num = run_human_panel_check(df_num)
        assert rep_num.is_numeric is True
        assert rep_num.primary_agreement_metric == "krippendorff_alpha"
        assert rep_num.primary_agreement_score == 1.0

    @pytest.mark.parametrize("bad_min", [-1.1, 1.1, float("nan")])
    def test_invalid_min_rater_agreement_raises(self, bad_min: float) -> None:
        df = pd.DataFrame({"r1": ["A", "B"], "r2": ["A", "B"]})
        with pytest.raises(ValueError, match="min_rater_agreement"):
            run_human_panel_check(df, min_rater_agreement=bad_min)

    def test_scenario_4_single_model_fails_when_panel_agreement_below_threshold(
        self, tmp_path: Path
    ) -> None:
        # Challenger scores 1.0 against consensus, well above target_floor=0.5,
        # but the 3 human raters strongly disagree -> DO NOT SHIP.
        csv_path = tmp_path / "scenario4_low_irr.csv"
        pd.DataFrame(
            {
                "chal": ["A", "B", "A", "B", "A", "B"],
                "r1": ["A", "B", "A", "B", "A", "B"],
                "r2": ["B", "A", "B", "A", "B", "A"],
                "r3": ["A", "B", "B", "A", "B", "A"],
            }
        ).to_csv(csv_path, index=False)

        cfg = EvaluationConfig(
            data=DataConfig(
                source=DataSourceConfig(uri=str(csv_path)),
                columns=ColumnMapping(
                    challenger_col="chal",
                    human_annotation_cols=["r1", "r2", "r3"],
                ),
            ),
            hyperparameters=ThresholdSettings(
                target_floor=0.2,
                min_rater_agreement=0.6,
                n_bootstrap=200,
                seed=11,
            ),
        )
        report = evaluate_from_config(cfg)
        assert 4 in report.plan.scenario_ids
        assert report.human_panel is not None
        assert report.human_panel.verdict is GateVerdict.DO_NOT_SHIP
        assert report.verdict is GateVerdict.DO_NOT_SHIP

    def test_scenario_2_paired_models_with_multi_human_consensus_ships(
        self, tmp_path: Path
    ) -> None:
        csv_path = tmp_path / "scenario2_ok.csv"
        pd.DataFrame(
            {
                "champ": ["wrong", "wrong", "wrong", "wrong", "wrong", "wrong"],
                "chal": ["A", "B", "A", "B", "A", "B"],
                "r1": ["A", "B", "A", "B", "A", "B"],
                "r2": ["A", "B", "A", "B", "A", "B"],
                "r3": ["A", "B", "A", "B", "A", "A"],
            }
        ).to_csv(csv_path, index=False)

        cfg = EvaluationConfig(
            data=DataConfig(
                source=DataSourceConfig(uri=str(csv_path)),
                columns=ColumnMapping(
                    champion_col="champ",
                    challenger_col="chal",
                    human_annotation_cols=["r1", "r2", "r3"],
                ),
            ),
            hyperparameters=ThresholdSettings(
                min_rater_agreement=0.4,
                n_bootstrap=200,
                seed=7,
            ),
        )
        report = evaluate_from_config(cfg)
        assert 2 in report.plan.scenario_ids
        assert report.human_panel is not None
        assert report.human_panel.verdict is GateVerdict.SHIP
        assert report.overall is not None
        assert report.overall.verdict is GateVerdict.SHIP
        assert report.verdict is GateVerdict.SHIP

    def test_score_model_column_with_series_and_drop_na(self) -> None:
        df = pd.DataFrame({"chal": ["A", "B", "C"]})
        consensus = pd.Series(["A", None, "C"], index=df.index)
        assert score_model_column(df, "chal", consensus, drop_na=True) == [1.0, 1.0]
