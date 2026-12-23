"""Adversarial edge-case tests for Scenario 15 (Non-Inferiority Safeguard -Delta)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from apoptosis.checks.non_inferiority import (
    decide_non_inferiority_verdict,
    run_non_inferiority_test,
    run_safeguard_suite,
)
from apoptosis.config import (
    ColumnMapping,
    DataConfig,
    EvaluationConfig,
    SafeguardConfig,
    ThresholdSettings,
)
from apoptosis.evaluation.runner import evaluate_from_config
from apoptosis.loaders import DataSourceConfig
from apoptosis.models import ComparisonConfig, GateVerdict

# ---------------------------------------------------------------------------
# 1. Decision rule boundary tests (margin == 0, strict >, margin < 0)
# ---------------------------------------------------------------------------


class TestNonInferiorityDecisionBoundaries:
    def test_margin_zero_strict_inequality(self) -> None:
        verdict_pos, _ = decide_non_inferiority_verdict(
            ci_lower=1e-6, ci_upper=0.1, margin=0.0
        )
        assert verdict_pos is GateVerdict.SHIP

        verdict_zero, _ = decide_non_inferiority_verdict(
            ci_lower=0.0, ci_upper=0.1, margin=0.0
        )
        assert verdict_zero is GateVerdict.INCONCLUSIVE

        verdict_neg_straddle, _ = decide_non_inferiority_verdict(
            ci_lower=-1e-6, ci_upper=0.1, margin=0.0
        )
        assert verdict_neg_straddle is GateVerdict.INCONCLUSIVE

        verdict_neg, _ = decide_non_inferiority_verdict(
            ci_lower=-0.1, ci_upper=-1e-6, margin=0.0
        )
        assert verdict_neg is GateVerdict.DO_NOT_SHIP

    def test_ci_lower_exactly_minus_margin_is_inconclusive(self) -> None:
        verdict_eq, _ = decide_non_inferiority_verdict(
            ci_lower=-0.05, ci_upper=0.02, margin=0.05
        )
        assert verdict_eq is GateVerdict.INCONCLUSIVE

        verdict_above, _ = decide_non_inferiority_verdict(
            ci_lower=-0.0499, ci_upper=0.02, margin=0.05
        )
        assert verdict_above is GateVerdict.SHIP

    @pytest.mark.parametrize("bad_margin", [-1e-9, -0.05, -1.0])
    def test_negative_margin_raises(self, bad_margin: float) -> None:
        with pytest.raises(ValueError, match=">= 0.0"):
            decide_non_inferiority_verdict(ci_lower=0.0, ci_upper=0.1, margin=bad_margin)


# ---------------------------------------------------------------------------
# 2. Statistical non-inferiority test (zero variance, higher_is_better=False)
# ---------------------------------------------------------------------------


class TestRunNonInferiorityTestEdgeCases:
    def test_negative_margin_raises(self) -> None:
        with pytest.raises(ValueError, match=">= 0.0"):
            run_non_inferiority_test([0.5, 0.6], [0.5, 0.6], margin=-0.01)

    def test_zero_variance_cases(self) -> None:
        cfg = ComparisonConfig(n_bootstrap=200, seed=1)

        # Identical scores with positive margin -> passes
        res_same = run_non_inferiority_test(
            [0.8, 0.8, 0.8, 0.8], [0.8, 0.8, 0.8, 0.8], margin=0.05, config=cfg
        )
        assert res_same.std_diff == 0.0
        assert res_same.ci_lower == 0.0
        assert res_same.verdict is GateVerdict.SHIP

        # Identical scores with margin == 0.0 -> CI=[0.0, 0.0] touches -0.0 -> INCONCLUSIVE
        res_same_zero_margin = run_non_inferiority_test(
            [0.8, 0.8, 0.8, 0.8], [0.8, 0.8, 0.8, 0.8], margin=0.0, config=cfg
        )
        assert res_same_zero_margin.verdict is GateVerdict.INCONCLUSIVE

        # Constant regression equal to -margin -> fails (strict >)
        res_exact_bound = run_non_inferiority_test(
            [0.8, 0.8, 0.8, 0.8], [0.75, 0.75, 0.75, 0.75], margin=0.05, config=cfg
        )
        assert res_exact_bound.ci_lower == pytest.approx(-0.05)
        assert res_exact_bound.verdict is GateVerdict.DO_NOT_SHIP

        # Constant regression strictly within -margin -> passes
        res_within = run_non_inferiority_test(
            [0.8, 0.8, 0.8, 0.8], [0.76, 0.76, 0.76, 0.76], margin=0.05, config=cfg
        )
        assert res_within.ci_lower == pytest.approx(-0.04)
        assert res_within.verdict is GateVerdict.SHIP

    def test_higher_is_better_false_for_error_rates(self) -> None:
        cfg = ComparisonConfig(n_bootstrap=300, seed=42)
        champ_err = [0.10, 0.12, 0.08, 0.11, 0.09]

        # Challenger has lower error rate -> should SHIP
        chal_better = [0.05, 0.06, 0.04, 0.05, 0.04]
        res_ok = run_non_inferiority_test(
            champ_err,
            chal_better,
            name="hallucination",
            margin=0.02,
            higher_is_better=False,
            config=cfg,
        )
        assert res_ok.mean_diff > 0.0
        assert res_ok.verdict is GateVerdict.SHIP

        # Challenger has much higher error rate -> should DO_NOT_SHIP
        chal_worse = [0.25, 0.28, 0.22, 0.26, 0.24]
        res_fail = run_non_inferiority_test(
            champ_err,
            chal_worse,
            name="hallucination",
            margin=0.02,
            higher_is_better=False,
            config=cfg,
        )
        assert res_fail.mean_diff < 0.0
        assert res_fail.verdict is GateVerdict.DO_NOT_SHIP


# ---------------------------------------------------------------------------
# 3. Safeguard suite & config-driven Scenario 15 orchestration
# ---------------------------------------------------------------------------


class TestSafeguardSuiteAndRunner:
    def test_empty_safeguards_or_negative_default_margin_raises(self) -> None:
        df = pd.DataFrame({"c": [1.0, 1.0], "ch": [1.0, 1.0]})
        with pytest.raises(ValueError, match="At least one safeguard"):
            run_safeguard_suite(df, [])
        with pytest.raises(ValueError, match="default_margin"):
            run_safeguard_suite(
                df,
                [SafeguardConfig(name="s1", champion_col="c", challenger_col="ch")],
                default_margin=-0.1,
            )

    def test_mixed_safeguards_override_margin_and_fail_overall(self, tmp_path: Path) -> None:
        csv_path = tmp_path / "paired_safeguards.csv"
        pd.DataFrame(
            {
                "champ_primary": [0.50, 0.52, 0.48, 0.51, 0.49, 0.50],
                "chal_primary": [0.80, 0.82, 0.78, 0.81, 0.79, 0.80],
                "champ_safety": [0.95, 0.96, 0.94, 0.95, 0.96, 0.94],
                "chal_safety": [0.94, 0.95, 0.93, 0.94, 0.95, 0.93],
                "champ_err": [0.02, 0.03, 0.02, 0.01, 0.02, 0.02],
                "chal_err": [0.20, 0.22, 0.19, 0.21, 0.20, 0.21],
            }
        ).to_csv(csv_path, index=False)

        cfg = EvaluationConfig(
            data=DataConfig(
                source=DataSourceConfig(uri=str(csv_path)),
                columns=ColumnMapping(
                    champion_col="champ_primary",
                    challenger_col="chal_primary",
                    human_annotation_cols=["champ_primary"],
                    safeguards=[
                        SafeguardConfig(
                            name="safety",
                            champion_col="champ_safety",
                            challenger_col="chal_safety",
                            higher_is_better=True,
                            margin=None,  # falls back to default 0.05
                        ),
                        SafeguardConfig(
                            name="error_rate",
                            champion_col="champ_err",
                            challenger_col="chal_err",
                            higher_is_better=False,
                            margin=0.02,
                        ),
                    ],
                ),
            ),
            hyperparameters=ThresholdSettings(non_inferiority_margin=0.05, n_bootstrap=300, seed=7),
        )
        report = evaluate_from_config(cfg)
        assert report.overall is not None
        assert report.overall.verdict is GateVerdict.SHIP
        assert report.safeguards is not None
        assert report.safeguards.failed_safeguards == ["error_rate"]
        assert report.safeguards.verdict is GateVerdict.DO_NOT_SHIP
        assert report.verdict is GateVerdict.DO_NOT_SHIP

    def test_missing_safeguard_column_raises(self, tmp_path: Path) -> None:
        csv_path = tmp_path / "missing_sg.csv"
        pd.DataFrame({"champ": [0.5, 0.6], "chal": [0.7, 0.8]}).to_csv(csv_path, index=False)

        cfg = EvaluationConfig(
            data=DataConfig(
                source=DataSourceConfig(uri=str(csv_path)),
                columns=ColumnMapping(
                    champion_col="champ",
                    challenger_col="chal",
                    safeguards=[
                        SafeguardConfig(
                            name="safety",
                            champion_col="missing_champ_sg",
                            challenger_col="missing_chal_sg",
                        )
                    ],
                ),
            )
        )
        with pytest.raises(ValueError, match="Declared columns not found in dataset"):
            evaluate_from_config(cfg)

    def test_secondary_metric_cols_without_safeguards_leaves_safeguards_none(
        self, tmp_path: Path
    ) -> None:
        csv_path = tmp_path / "secondary_only.csv"
        pd.DataFrame(
            {
                "champ": [0.5, 0.52, 0.48, 0.51],
                "chal": [0.8, 0.82, 0.78, 0.81],
                "tox": [0.01, 0.02, 0.01, 0.02],
            }
        ).to_csv(csv_path, index=False)

        cfg = EvaluationConfig(
            data=DataConfig(
                source=DataSourceConfig(uri=str(csv_path)),
                columns=ColumnMapping(
                    champion_col="champ",
                    challenger_col="chal",
                    secondary_metric_cols=["tox"],
                ),
            ),
            hyperparameters=ThresholdSettings(n_bootstrap=200, seed=3),
        )
        report = evaluate_from_config(cfg)
        assert 15 in report.plan.scenario_ids
        assert report.safeguards is None

    def test_safeguards_on_scenario_3_cold_start_downgrades_verdict(self, tmp_path: Path) -> None:
        csv_path = tmp_path / "cold_start_sg.csv"
        pd.DataFrame(
            {
                "chal": [0.90, 0.92, 0.91, 0.93, 0.90],
                "human": [1.0] * 5,
                "sg_base": [0.95, 0.95, 0.95, 0.95, 0.95],
                "sg_chal": [0.70, 0.71, 0.69, 0.70, 0.70],
            }
        ).to_csv(csv_path, index=False)

        cfg = EvaluationConfig(
            data=DataConfig(
                source=DataSourceConfig(uri=str(csv_path)),
                columns=ColumnMapping(
                    challenger_col="chal",
                    human_annotation_cols=["human"],
                    safeguards=[
                        SafeguardConfig(
                            name="safety",
                            champion_col="sg_base",
                            challenger_col="sg_chal",
                            margin=0.05,
                        )
                    ],
                ),
            ),
            hyperparameters=ThresholdSettings(target_floor=0.75, n_bootstrap=200, seed=5),
        )
        report = evaluate_from_config(cfg)
        assert 3 in report.plan.scenario_ids
        assert 15 in report.plan.scenario_ids
        assert report.overall is not None
        assert report.overall.verdict is GateVerdict.SHIP
        assert report.safeguards is not None
        assert report.safeguards.verdict is GateVerdict.DO_NOT_SHIP
        assert report.verdict is GateVerdict.DO_NOT_SHIP
