"""Tests for Step 2 (INCONCLUSIVE, MDE, min_n) and Step 3 (slice non-inferiority & policies)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from apoptosis.checks.non_inferiority import (
    decide_non_inferiority_verdict,
    run_non_inferiority_test,
    run_safeguard_suite,
)
from apoptosis.checks.paired import run_paired_comparison_test
from apoptosis.checks.slices import run_slice_regression_test
from apoptosis.checks.unpaired import run_unpaired_comparison_test
from apoptosis.config import (
    ColumnMapping,
    DataConfig,
    EvaluationConfig,
    SafeguardConfig,
    ThresholdSettings,
)
from apoptosis.evaluation.runner import EvaluationRunner
from apoptosis.loaders import DataSourceConfig
from apoptosis.models import ComparisonConfig, GateVerdict

# ---------------------------------------------------------------------------
# Step 2: MDE reporting & min_n fragility warnings (paired & unpaired)
# ---------------------------------------------------------------------------


def test_paired_comparison_reports_mde_and_small_n_warning() -> None:
    cfg = ComparisonConfig(n_bootstrap=200, seed=42, min_n=30, power=0.80)
    champ = [0.70, 0.72, 0.68, 0.71, 0.69, 0.70, 0.71, 0.69]
    chal = [0.82, 0.84, 0.80, 0.83, 0.81, 0.82, 0.83, 0.81]
    res = run_paired_comparison_test(champ, chal, config=cfg)

    assert res.verdict is GateVerdict.SHIP
    assert res.mde > 0.0
    assert len(res.warnings) == 1
    assert "min_n=30" in res.warnings[0]

    # When min_n=None, no small-n warning is emitted
    cfg_no_min = ComparisonConfig(n_bootstrap=200, seed=42, min_n=None)
    res_no_warn = run_paired_comparison_test(champ, chal, config=cfg_no_min)
    assert res_no_warn.warnings == []
    assert res_no_warn.verdict is GateVerdict.SHIP


def test_unpaired_comparison_reports_mde_and_small_n_warning() -> None:
    cfg = ComparisonConfig(n_bootstrap=200, seed=42, min_n=15)
    champ = [0.50, 0.52, 0.48, 0.51, 0.49]
    chal = [0.70, 0.72, 0.68, 0.71, 0.69, 0.70]
    res = run_unpaired_comparison_test(champ, chal, config=cfg)

    assert res.verdict is GateVerdict.SHIP
    assert res.mde > 0.0
    assert len(res.warnings) == 1
    assert "n=5 < min_n=15" in res.warnings[0]


def test_non_inferiority_suite_precedence_do_not_ship_over_inconclusive() -> None:
    df = pd.DataFrame(
        {
            "champ_pass": [0.90, 0.91, 0.92, 0.90, 0.91, 0.92],
            "chal_pass": [0.91, 0.92, 0.93, 0.91, 0.92, 0.93],
            "champ_inc": [0.80, 0.95, 0.70, 0.92, 0.75, 0.88],
            "chal_inc": [0.78, 0.85, 0.76, 0.84, 0.79, 0.82],
            "champ_fail": [0.90, 0.91, 0.92, 0.90, 0.91, 0.92],
            "chal_fail": [0.70, 0.72, 0.71, 0.69, 0.70, 0.71],
        }
    )
    cfg = ComparisonConfig(n_bootstrap=200, seed=42)

    # Inconclusive + Ship -> INCONCLUSIVE
    inc_report = run_safeguard_suite(
        df,
        [
            SafeguardConfig(name="pass_sg", champion_col="champ_pass", challenger_col="chal_pass"),
            SafeguardConfig(
                name="inc_sg",
                champion_col="champ_inc",
                challenger_col="chal_inc",
                margin=0.05,
            ),
        ],
        config=cfg,
    )
    assert inc_report.verdict is GateVerdict.INCONCLUSIVE
    assert inc_report.inconclusive_safeguards == ["inc_sg"]
    assert inc_report.failed_safeguards == []

    # Fail + Inconclusive -> DO_NOT_SHIP (DO_NOT_SHIP > INCONCLUSIVE)
    fail_report = run_safeguard_suite(
        df,
        [
            SafeguardConfig(
                name="inc_sg",
                champion_col="champ_inc",
                challenger_col="chal_inc",
                margin=0.05,
            ),
            SafeguardConfig(
                name="fail_sg",
                champion_col="champ_fail",
                challenger_col="chal_fail",
                margin=0.05,
            ),
        ],
        config=cfg,
    )
    assert fail_report.verdict is GateVerdict.DO_NOT_SHIP
    assert fail_report.failed_safeguards == ["fail_sg"]
    assert fail_report.inconclusive_safeguards == ["inc_sg"]


def test_non_inferiority_ci_touching_minus_margin_is_inconclusive() -> None:
    # Exact boundary: ci_lower == -margin -> INCONCLUSIVE
    verdict, _ = decide_non_inferiority_verdict(
        ci_lower=-0.05, ci_upper=0.01, margin=0.05, mde=0.03
    )
    assert verdict is GateVerdict.INCONCLUSIVE

    # Also via run_non_inferiority_test when zero-variance diff == -margin
    cfg = ComparisonConfig(n_bootstrap=200, seed=42)
    res = run_non_inferiority_test(
        [0.05, 0.05, 0.05, 0.05],
        [0.00, 0.00, 0.00, 0.00],
        margin=0.05,
        config=cfg,
    )
    assert res.ci_lower == -0.05
    assert res.verdict is GateVerdict.INCONCLUSIVE


# ---------------------------------------------------------------------------
# Step 3: Slice non-inferiority, alpha_eff = alpha / m, small_slice_policy
# ---------------------------------------------------------------------------


def test_slice_well_powered_ship_fixture(well_powered_ship_df: pd.DataFrame) -> None:
    cfg = ComparisonConfig(n_bootstrap=300, seed=42, min_slice_n=10)
    report = run_slice_regression_test(
        well_powered_ship_df["slice"],
        well_powered_ship_df["champion_score"],
        well_powered_ship_df["challenger_score"],
        config=cfg,
        margin=0.05,
    )
    assert report.verdict is GateVerdict.SHIP
    assert report.regressed_slices == []
    assert report.inconclusive_slices == []
    assert len(report.slices) == 3
    # Alpha adjusted for m=3 slices: confidence_level = 1 - 0.05/3
    expected_conf = 1.0 - 0.05 / 3
    for sc in report.slices:
        assert sc.verdict is GateVerdict.SHIP
        assert sc.mde > 0.0
        assert sc.mde <= 0.05
        assert np.isclose(sc.result.confidence_level, expected_conf)


def test_slice_clear_regression_fixture(clear_regression_df: pd.DataFrame) -> None:
    cfg = ComparisonConfig(n_bootstrap=300, seed=42, min_slice_n=10)
    report = run_slice_regression_test(
        clear_regression_df["slice"],
        clear_regression_df["champion_score"],
        clear_regression_df["challenger_score"],
        config=cfg,
        margin=0.05,
    )
    assert report.verdict is GateVerdict.DO_NOT_SHIP
    assert report.regressed_slices == ["enterprise"]
    by_name = {s.slice_name: s for s in report.slices}
    assert by_name["enterprise"].verdict is GateVerdict.DO_NOT_SHIP
    assert by_name["enterprise"].regressed is True


def test_slice_underpowered_inconclusive_fixture(
    underpowered_inconclusive_df: pd.DataFrame,
) -> None:
    cfg = ComparisonConfig(n_bootstrap=300, seed=42, min_slice_n=2)
    report = run_slice_regression_test(
        underpowered_inconclusive_df["slice"],
        underpowered_inconclusive_df["champion_score"],
        underpowered_inconclusive_df["challenger_score"],
        config=cfg,
        margin=0.05,
    )
    assert report.verdict is GateVerdict.INCONCLUSIVE
    assert len(report.inconclusive_slices) >= 1
    inc_slice = next(s for s in report.slices if s.verdict is GateVerdict.INCONCLUSIVE)
    assert "can't rule out drops up to" in inc_slice.note


def test_small_slice_policy_merge_other() -> None:
    rng = np.random.default_rng(77)
    labels = ["big"] * 40 + ["tiny_a"] * 4 + ["tiny_b"] * 4 + ["tiny_c"] * 4
    champ = rng.normal(0.75, 0.03, size=52)
    chal = champ + rng.normal(0.05, 0.02, size=52)

    cfg = ComparisonConfig(
        n_bootstrap=200,
        seed=42,
        min_slice_n=10,
        small_slice_policy="merge_other",
    )
    report = run_slice_regression_test(labels, champ, chal, config=cfg, margin=0.05)
    names = [s.slice_name for s in report.slices]
    assert names == ["big", "__other__"]
    assert report.verdict is GateVerdict.SHIP

    # When even __other__ is < min_slice_n, __other__ becomes inconclusive
    cfg_too_high = ComparisonConfig(
        n_bootstrap=200,
        seed=42,
        min_slice_n=20,
        small_slice_policy="merge_other",
    )
    report_inc = run_slice_regression_test(labels, champ, chal, config=cfg_too_high, margin=0.05)
    assert report_inc.verdict is GateVerdict.INCONCLUSIVE
    assert report_inc.inconclusive_slices == ["__other__"]
    assert report_inc.warnings


def test_evaluation_runner_combines_verdicts_and_propagates_warnings(
    tmp_path: Path,
    underpowered_inconclusive_df: pd.DataFrame,
) -> None:
    # Make overall clearly SHIP while slices are INCONCLUSIVE
    df = pd.concat([underpowered_inconclusive_df] * 2, ignore_index=True)
    # Give a positive shift so overall superiority passes, but keep a tiny slice
    df["challenger_score"] = np.clip(df["champion_score"] + 0.08, 0.0, 1.0)
    df["human_annotation"] = 1.0
    df.loc[0, "slice"] = "singleton_slice"

    csv_path = tmp_path / "eval.csv"
    df.to_csv(csv_path, index=False)

    cfg = EvaluationConfig(
        data=DataConfig(
            source=DataSourceConfig(uri=str(csv_path)),
            columns=ColumnMapping(
                champion_col="champion_score",
                challenger_col="challenger_score",
                human_annotation_cols=["human_annotation"],
                slice_col="slice",
            ),
        ),
        hyperparameters=ThresholdSettings(
            n_bootstrap=200,
            seed=42,
            min_n=50,
            min_slice_n=5,
            small_slice_policy="inconclusive",
            non_inferiority_margin=0.05,
        ),
    )
    report = EvaluationRunner(cfg).run()
    assert report.overall is not None
    assert report.overall.verdict is GateVerdict.SHIP
    assert report.slices is not None
    assert report.slices.verdict is GateVerdict.INCONCLUSIVE
    assert report.verdict is GateVerdict.INCONCLUSIVE
    assert any("min_n=50" in w for w in report.warnings)
    assert any("min_slice_n=5" in w for w in report.warnings)


def test_slice_drop_inside_margin_ships() -> None:
    """A statistically significant -0.02 drop inside margin=0.05 (n=20_000) returns SHIP."""
    from apoptosis.checks.slices import run_slice_regression_test

    rng = np.random.default_rng(42)
    n = 20_000
    champ = rng.normal(0.80, 0.05, size=n)
    chal = champ - 0.02 + rng.normal(0.0, 0.01, size=n)
    labels = ["main"] * n

    report = run_slice_regression_test(
        labels,
        champ,
        chal,
        config=ComparisonConfig(n_bootstrap=300, seed=42),
        margin=0.05,
    )
    assert report.verdict is GateVerdict.SHIP
    assert report.regressed_slices == []


def test_slice_label_type_preservation_and_blank_nan_rejection() -> None:
    """Slices preserve int vs str distinctions and reject None, NaN, and blank labels."""
    import pytest

    from apoptosis.checks.slices import run_slice_regression_test

    labels = [1, 1, 1, "1", "1", "1"]
    champ = [0.5, 0.6, 0.5, 0.5, 0.6, 0.5]
    chal = [0.9, 0.9, 0.9, 0.9, 0.9, 0.9]
    report = run_slice_regression_test(
        labels,
        champ,
        chal,
        config=ComparisonConfig(n_bootstrap=200, seed=42),
        margin=0.05,
    )
    slice_names = {s.slice_name for s in report.slices}
    assert len(slice_names) == 2

    for bad_labels in (
        ["a", "a", None],
        ["a", "a", float("nan")],
        ["a", "a", "   "],
    ):
        with pytest.raises(ValueError, match="Slice labels"):
            run_slice_regression_test(bad_labels, [0.5, 0.6, 0.7], [0.6, 0.7, 0.8])


def test_slice_series_index_alignment() -> None:
    """pd.Series inputs to run_slice_regression_test align by index."""
    from apoptosis.checks.slices import run_slice_regression_test

    idx_a = ["r1", "r2", "r3", "r4"]
    idx_b = ["r4", "r2", "r1", "r3"]
    labels = pd.Series(["s1", "s1", "s2", "s2"], index=idx_a)
    champ = pd.Series([0.5, 0.6, 0.7, 0.8], index=idx_a)
    chal = pd.Series([0.9, 0.7, 0.6, 0.8], index=idx_b)

    rep_aligned = run_slice_regression_test(
        labels, champ, chal, config=ComparisonConfig(n_bootstrap=200, seed=42)
    )
    assert rep_aligned.slices[0].result.n == 2
