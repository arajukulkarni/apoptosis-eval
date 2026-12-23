"""Tests for Scenario 15 multi-dimensional non-inferiority checks."""

from __future__ import annotations

import pandas as pd
import pytest

from apoptosis import (
    ComparisonConfig,
    GateVerdict,
    SafeguardConfig,
    decide_non_inferiority_verdict,
    run_non_inferiority_test,
    run_safeguard_suite,
)


def test_decide_non_inferiority_verdict_boundaries() -> None:
    verdict, _ = decide_non_inferiority_verdict(
        ci_lower=-0.049, ci_upper=0.05, margin=0.05, mde=0.04
    )
    assert verdict is GateVerdict.SHIP

    # CI just touches -margin -> INCONCLUSIVE
    verdict_eq, _ = decide_non_inferiority_verdict(
        ci_lower=-0.05, ci_upper=0.02, margin=0.05, mde=0.04
    )
    assert verdict_eq is GateVerdict.INCONCLUSIVE

    # CI straddles -margin -> INCONCLUSIVE
    verdict_straddle, _ = decide_non_inferiority_verdict(
        ci_lower=-0.06, ci_upper=0.01, margin=0.05, mde=0.04
    )
    assert verdict_straddle is GateVerdict.INCONCLUSIVE

    # CI upper < -margin -> DO_NOT_SHIP
    verdict_lt, _ = decide_non_inferiority_verdict(
        ci_lower=-0.09, ci_upper=-0.051, margin=0.05, mde=0.04
    )
    assert verdict_lt is GateVerdict.DO_NOT_SHIP

    # CI lower > -margin but mde > margin -> INCONCLUSIVE
    verdict_underpowered, _ = decide_non_inferiority_verdict(
        ci_lower=-0.02, ci_upper=0.04, margin=0.05, mde=0.08
    )
    assert verdict_underpowered is GateVerdict.INCONCLUSIVE

    with pytest.raises(ValueError, match="margin must be >= 0.0"):
        decide_non_inferiority_verdict(ci_lower=0.0, ci_upper=0.1, margin=-0.01)


def test_run_non_inferiority_test_higher_is_better_pass_and_fail() -> None:
    cfg = ComparisonConfig(alpha=0.05, n_bootstrap=300, seed=42)
    champ = [0.90, 0.91, 0.89, 0.92, 0.90, 0.91, 0.90, 0.92]
    chal_pass = [0.90, 0.92, 0.90, 0.93, 0.91, 0.92, 0.91, 0.93]
    chal_fail = [0.75, 0.78, 0.74, 0.77, 0.76, 0.75, 0.76, 0.77]

    res_pass = run_non_inferiority_test(
        champ,
        chal_pass,
        name="safety",
        margin=0.05,
        higher_is_better=True,
        config=cfg,
    )
    assert res_pass.verdict is GateVerdict.SHIP
    assert res_pass.ci_lower > -0.05

    res_fail = run_non_inferiority_test(
        champ,
        chal_fail,
        name="safety",
        margin=0.05,
        higher_is_better=True,
        config=cfg,
    )
    assert res_fail.verdict is GateVerdict.DO_NOT_SHIP
    assert res_fail.ci_lower <= -0.05


def test_run_non_inferiority_test_lower_is_better() -> None:
    cfg = ComparisonConfig(alpha=0.05, n_bootstrap=300, seed=42)
    champ = [0.05, 0.06, 0.04, 0.05, 0.06, 0.05, 0.04, 0.05]
    chal_pass = [0.05, 0.05, 0.05, 0.04, 0.05, 0.05, 0.04, 0.05]
    chal_fail = [0.20, 0.22, 0.19, 0.21, 0.23, 0.20, 0.19, 0.21]

    res_pass = run_non_inferiority_test(
        champ,
        chal_pass,
        name="hallucination",
        margin=0.05,
        higher_is_better=False,
        config=cfg,
    )
    assert res_pass.verdict is GateVerdict.SHIP

    res_fail = run_non_inferiority_test(
        champ,
        chal_fail,
        name="hallucination",
        margin=0.05,
        higher_is_better=False,
        config=cfg,
    )
    assert res_fail.verdict is GateVerdict.DO_NOT_SHIP
    assert res_fail.mean_diff < 0.0


def test_run_safeguard_suite_aggregates_failures() -> None:
    df = pd.DataFrame(
        {
            "champ_a": [0.90, 0.91, 0.92, 0.90, 0.91, 0.92],
            "chal_a": [0.91, 0.92, 0.92, 0.91, 0.92, 0.93],
            "champ_b": [0.04, 0.05, 0.04, 0.05, 0.04, 0.05],
            "chal_b": [0.18, 0.20, 0.19, 0.21, 0.18, 0.20],
        }
    )
    cfg = ComparisonConfig(alpha=0.05, n_bootstrap=300, seed=42)

    pass_report = run_safeguard_suite(
        df,
        [SafeguardConfig(name="safety", champion_col="champ_a", challenger_col="chal_a")],
        default_margin=0.05,
        config=cfg,
    )
    assert pass_report.verdict is GateVerdict.SHIP
    assert pass_report.failed_safeguards == []

    fail_report = run_safeguard_suite(
        df,
        [
            SafeguardConfig(name="safety", champion_col="champ_a", challenger_col="chal_a"),
            SafeguardConfig(
                name="hallucination",
                champion_col="champ_b",
                challenger_col="chal_b",
                higher_is_better=False,
                margin=0.03,
            ),
        ],
        default_margin=0.05,
        config=cfg,
    )
    assert fail_report.verdict is GateVerdict.DO_NOT_SHIP
    assert fail_report.failed_safeguards == ["hallucination"]
    assert fail_report.safeguards[1].margin == 0.03
