"""Adversarial edge-case tests for Power/MDE, 3-way Non-Inferiority, small_slice_policy, and CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from click.testing import CliRunner

from apoptosis.checks.non_inferiority import decide_non_inferiority_verdict
from apoptosis.checks.slices import SliceReport, run_slice_regression_test
from apoptosis.cli.main import _exit_code_for_verdict, main
from apoptosis.evaluation.runner import EvaluationRunner
from apoptosis.models import ComparisonConfig, ComparisonResult, GateVerdict
from apoptosis.stats.power import (
    PowerAnalyzer,
    compute_mde,
    compute_mde_from_se,
    compute_power,
    compute_required_sample_size,
)

# ---------------------------------------------------------------------------
# 1. PowerAnalyzer & pure stats/power.py edge cases
# ---------------------------------------------------------------------------


class TestPowerAnalyzerEdgeCases:
    def test_zero_variance_power_mde_and_required_n(self) -> None:
        assert compute_mde_from_se(0.0) == 0.0
        assert compute_mde(10, 0.0) == 0.0
        assert compute_required_sample_size(0.05, 0.0) == 2
        assert compute_power(10, 0.0, 0.05) == 1.0
        assert compute_power(10, 0.0, 0.0, alpha=0.05, n_tests=2) == pytest.approx(0.025)

    @pytest.mark.parametrize("bad_mde", [0.0, -0.05, float("nan"), float("inf")])
    def test_invalid_target_mde_raises(self, bad_mde: float) -> None:
        with pytest.raises(ValueError, match="target_mde"):
            compute_required_sample_size(bad_mde, 0.2)

    @pytest.mark.parametrize("bad_sd", [-0.1, float("nan"), float("inf")])
    def test_invalid_std_diff_raises(self, bad_sd: float) -> None:
        with pytest.raises(ValueError, match="std_diff"):
            compute_mde(10, bad_sd)
        with pytest.raises(ValueError, match="std_diff"):
            compute_required_sample_size(0.05, bad_sd)

    @pytest.mark.parametrize("bad_n", [0, 1, True, False])
    def test_invalid_n_raises(self, bad_n: int) -> None:
        with pytest.raises(ValueError, match="Sample size n"):
            compute_mde(bad_n, 0.2)

    @pytest.mark.parametrize("bad_alpha", [0.0, 1.0, -0.1, float("nan")])
    def test_invalid_alpha_raises(self, bad_alpha: float) -> None:
        with pytest.raises(ValueError, match="alpha"):
            compute_mde(10, 0.2, alpha=bad_alpha)

    @pytest.mark.parametrize("bad_power", [0.0, 1.0, 1.2, float("nan")])
    def test_invalid_power_raises(self, bad_power: float) -> None:
        with pytest.raises(ValueError, match="power"):
            compute_mde(10, 0.2, power=bad_power)

    def test_summarize_with_and_without_target_mde(self) -> None:
        s_no_target = PowerAnalyzer.summarize(50, 0.3)
        assert s_no_target.achieved_power is None
        assert s_no_target.required_n is None

        s_with_target = PowerAnalyzer.summarize(50, 0.3, target_mde=0.1, n_tests=4)
        assert s_with_target.alpha_effective == pytest.approx(0.05 / 4)
        assert s_with_target.achieved_power is not None
        assert s_with_target.required_n is not None and s_with_target.required_n >= 2


# ---------------------------------------------------------------------------
# 2. 3-way Non-Inferiority decision boundaries
# ---------------------------------------------------------------------------


class TestNonInferiorityThreeWayEdgeCases:
    def test_exact_boundary_ci_lower_and_ci_upper_equal_minus_margin(self) -> None:
        verdict, _ = decide_non_inferiority_verdict(
            ci_lower=-0.05, ci_upper=-0.05, margin=0.05, mde=0.0
        )
        assert verdict is GateVerdict.INCONCLUSIVE

    def test_margin_zero_with_positive_std_diff_and_mde(self) -> None:
        v_ship, _ = decide_non_inferiority_verdict(
            ci_lower=0.01, ci_upper=0.10, margin=0.0, mde=0.08
        )
        assert v_ship is GateVerdict.SHIP

        v_inc, _ = decide_non_inferiority_verdict(
            ci_lower=-0.02, ci_upper=0.05, margin=0.0, mde=0.08
        )
        assert v_inc is GateVerdict.INCONCLUSIVE

        v_fail, _ = decide_non_inferiority_verdict(
            ci_lower=-0.10, ci_upper=-0.01, margin=0.0, mde=0.08
        )
        assert v_fail is GateVerdict.DO_NOT_SHIP

    def test_high_mde_forces_inconclusive_even_when_ci_lower_above_threshold(self) -> None:
        verdict, _ = decide_non_inferiority_verdict(
            ci_lower=-0.02, ci_upper=0.12, margin=0.05, mde=0.09
        )
        assert verdict is GateVerdict.INCONCLUSIVE


# ---------------------------------------------------------------------------
# 3. SliceRegressionChecker small_slice_policy & 3-way non-inferiority
# ---------------------------------------------------------------------------


class TestSlicesSmallSlicePolicyAndNonInferiority:
    def test_merge_other_when_pooled_other_still_below_min_slice_n(self) -> None:
        # min_slice_n=5, valid has 5 items, two small slices have 2 each -> __other__ has 4 < 5
        labels = ["valid"] * 5 + ["s1", "s1", "s2", "s2"]
        champ = [0.8] * 9
        chal = [0.85] * 9
        cfg = ComparisonConfig(
            n_bootstrap=200, seed=1, min_slice_n=5, small_slice_policy="merge_other"
        )
        report = run_slice_regression_test(labels, champ, chal, config=cfg, margin=0.05)
        assert report.inconclusive_slices == ["__other__"]
        assert report.verdict is GateVerdict.INCONCLUSIVE

    def test_merge_other_with_literal_other_slice_name(self) -> None:
        labels = ["__other__"] * 5 + ["s1", "s1", "s2", "s2", "s3"]
        champ = [0.8] * 10
        chal = [0.85] * 10
        cfg = ComparisonConfig(
            n_bootstrap=200, seed=1, min_slice_n=5, small_slice_policy="merge_other"
        )
        report = run_slice_regression_test(labels, champ, chal, config=cfg, margin=0.05)
        assert [s.slice_name for s in report.slices].count("__other__") == 2

    def test_warn_skip_when_all_slices_below_min_slice_n_raises(self) -> None:
        labels = ["s1", "s1", "s2", "s2"]
        champ = [0.8] * 4
        chal = [0.85] * 4
        cfg = ComparisonConfig(
            n_bootstrap=200, seed=1, min_slice_n=5, small_slice_policy="warn_skip"
        )
        with pytest.raises(ValueError, match="at least 5 paired observations"):
            run_slice_regression_test(labels, champ, chal, config=cfg, margin=0.05)

    def test_warn_skip_with_valid_slice_ships_and_records_skipped(self) -> None:
        labels = ["valid"] * 6 + ["tiny", "tiny"]
        champ = [0.8] * 8
        chal = [0.85] * 8
        cfg = ComparisonConfig(
            n_bootstrap=200, seed=1, min_slice_n=5, small_slice_policy="warn_skip"
        )
        report = run_slice_regression_test(labels, champ, chal, config=cfg, margin=0.05)
        assert report.verdict is GateVerdict.SHIP
        assert report.skipped_slices == ["tiny"]
        assert len(report.warnings) == 1

    def test_noisy_slice_with_large_mde_is_inconclusive(self) -> None:
        labels = ["noisy"] * 5
        champ = [0.5, 0.9, 0.2, 0.8, 0.4]
        chal = [0.6, 0.7, 0.5, 0.6, 0.7]
        cfg = ComparisonConfig(n_bootstrap=200, seed=3, min_slice_n=5)
        report = run_slice_regression_test(labels, champ, chal, config=cfg, margin=0.05)
        assert report.verdict is GateVerdict.INCONCLUSIVE
        assert report.inconclusive_slices == ["noisy"]


# ---------------------------------------------------------------------------
# 4. Verdict precedence & CLI plan --power / exit codes
# ---------------------------------------------------------------------------


def _dummy_comparison(verdict: GateVerdict) -> ComparisonResult:
    return ComparisonResult(
        n=10,
        champion_mean=0.5,
        challenger_mean=0.6,
        mean_diff=0.1,
        std_diff=0.1,
        standard_error=0.03,
        ci_lower=0.04,
        ci_upper=0.16,
        confidence_level=0.95,
        p_value=0.01,
        cohens_dz=1.0,
        significant=True,
        verdict=verdict,
        reason=f"primary={verdict.value}",
    )


def _dummy_slice_report(verdict: GateVerdict) -> SliceReport:
    return SliceReport(
        slices=[],
        regressed_slices=["s1"] if verdict is GateVerdict.DO_NOT_SHIP else [],
        inconclusive_slices=["s2"] if verdict is GateVerdict.INCONCLUSIVE else [],
        verdict=verdict,
        reason=f"slices={verdict.value}",
    )


class TestRunnerPrecedenceAndCliPower:
    def test_exit_codes_for_verdicts(self) -> None:
        assert _exit_code_for_verdict(GateVerdict.SHIP) == 0
        assert _exit_code_for_verdict(GateVerdict.INCONCLUSIVE) == 3
        assert _exit_code_for_verdict(GateVerdict.DO_NOT_SHIP) == 1

    def test_verdict_precedence_do_not_ship_gt_inconclusive_gt_ship(self) -> None:
        v_dns, _ = EvaluationRunner._combine_verdicts(
            human_panel=None,
            primary=_dummy_comparison(GateVerdict.INCONCLUSIVE),
            slices=_dummy_slice_report(GateVerdict.DO_NOT_SHIP),
            safeguards=None,
        )
        assert v_dns is GateVerdict.DO_NOT_SHIP

        v_inc, _ = EvaluationRunner._combine_verdicts(
            human_panel=None,
            primary=_dummy_comparison(GateVerdict.SHIP),
            slices=_dummy_slice_report(GateVerdict.INCONCLUSIVE),
            safeguards=None,
        )
        assert v_inc is GateVerdict.INCONCLUSIVE

        v_ship, _ = EvaluationRunner._combine_verdicts(
            human_panel=None,
            primary=_dummy_comparison(GateVerdict.SHIP),
            slices=_dummy_slice_report(GateVerdict.SHIP),
            safeguards=None,
        )
        assert v_ship is GateVerdict.SHIP

    def test_cli_plan_power_zero_sd_and_bad_mde(self) -> None:
        runner = CliRunner()
        res_ok = runner.invoke(
            main,
            ["plan", "--power", "--sd", "0.0", "--target-mde", "0.05", "--n-slices", "3", "--json"],
        )
        assert res_ok.exit_code == 0
        payload = json.loads(res_ok.output)
        assert payload["required_n_per_slice"] == 2
        assert payload["total_n"] == 6

        res_bad = runner.invoke(
            main,
            ["plan", "--power", "--sd", "0.2", "--target-mde", "0.0"],
        )
        assert res_bad.exit_code != 0

    def test_cli_plan_power_estimates_pilot_sd_from_config(self, tmp_path: Path) -> None:
        csv_path = tmp_path / "pilot.csv"
        pd.DataFrame(
            {"champ": [0.5, 0.6, 0.55, 0.52], "chal": [0.6, 0.65, 0.62, 0.58]}
        ).to_csv(csv_path, index=False)
        cfg_path = tmp_path / "eval.yaml"
        cfg_path.write_text(
            "data:\n"
            "  source:\n"
            f"    uri: {csv_path}\n"
            "  columns:\n"
            "    champion_col: champ\n"
            "    challenger_col: chal\n",
            encoding="utf-8",
        )
        runner = CliRunner()
        res = runner.invoke(main, ["plan", "--power", "-c", str(cfg_path), "--json"])
        assert res.exit_code == 0
        payload = json.loads(res.output)
        assert payload["sd"] > 0.0
        assert payload["required_n_per_slice"] >= 2
