"""Unit tests for multi-human panel agreement checks (Scenarios 2 & 4)."""

from __future__ import annotations

import pandas as pd

from apoptosis import (
    GateVerdict,
    HumanPanelReport,
    PairwiseRaterAgreement,
    ThresholdSettings,
    decide_human_panel_verdict,
    run_human_panel_check,
)


def test_reliable_panel_ships_with_consensus() -> None:
    """Reliable categorical panel meets agreement threshold and returns SHIP + consensus."""
    ratings = [
        ["good", "good", "good"],
        ["bad", "bad", "bad"],
        ["good", "good", "bad"],
        ["bad", "bad", "good"],
        ["good", "good", "good"],
        ["bad", "bad", "bad"],
        ["good", "good", "good"],
        ["bad", "bad", "bad"],
    ]

    report = run_human_panel_check(
        ratings,
        rater_names=["alice", "bob", "carol"],
        min_rater_agreement=0.4,
    )

    assert isinstance(report, HumanPanelReport)
    assert report.n_items == 8
    assert report.n_raters == 3
    assert report.rater_names == ["alice", "bob", "carol"]
    assert report.is_numeric is False
    assert report.primary_agreement_metric == "fleiss_kappa"
    assert report.primary_agreement_score == report.fleiss_kappa
    assert report.primary_agreement_score >= 0.4
    assert report.verdict == GateVerdict.SHIP
    assert report.consensus == ["good", "bad", "good", "bad", "good", "bad", "good", "bad"]
    assert len(report.pairwise_kappas) == 3
    assert all(isinstance(p, PairwiseRaterAgreement) for p in report.pairwise_kappas)
    assert set(report.mean_rater_kappas.keys()) == {"alice", "bob", "carol"}


def test_noisy_disagreeing_panel_do_not_ship() -> None:
    """Noisy panel below min_rater_agreement returns DO_NOT_SHIP."""
    ratings = [
        ["A", "B", "C"],
        ["B", "C", "A"],
        ["C", "A", "B"],
        ["A", "C", "B"],
        ["B", "A", "C"],
        ["C", "B", "A"],
    ]

    report = run_human_panel_check(ratings, min_rater_agreement=0.4)

    assert report.primary_agreement_score < 0.4
    assert report.verdict == GateVerdict.DO_NOT_SHIP
    assert "below threshold" in report.reason
    assert "alignment" in report.reason


def test_three_rater_panel_flags_outlier_rater() -> None:
    """3-rater panel with 1 disagreeing rater populates outlier_raters."""
    ratings = [
        ["pass", "pass", "fail"],
        ["pass", "pass", "fail"],
        ["fail", "fail", "pass"],
        ["fail", "fail", "pass"],
        ["pass", "pass", "fail"],
        ["fail", "fail", "pass"],
    ]

    report = run_human_panel_check(
        ratings,
        rater_names=["expert_1", "expert_2", "outlier_3"],
        min_rater_agreement=-1.0,
        outlier_drop_threshold=0.15,
    )

    assert report.outlier_raters == ["outlier_3"]
    assert report.verdict == GateVerdict.SHIP
    assert "outlier_3" in report.reason


def test_numeric_dataframe_auto_detects_krippendorff_alpha() -> None:
    """Numeric DataFrame with is_numeric=None auto-detects numeric and uses krippendorff_alpha."""
    df = pd.DataFrame(
        {
            "ann_1": [1.0, 2.0, 3.0, 4.0, 5.0, 2.0],
            "ann_2": [1.0, 2.0, 3.0, 4.0, 5.0, 2.5],
            "ann_3": [1.5, 2.0, 3.0, 4.0, 4.5, 2.0],
        }
    )

    report = run_human_panel_check(df, is_numeric=None, min_rater_agreement=0.4)

    assert report.is_numeric is True
    assert report.rater_names == ["ann_1", "ann_2", "ann_3"]
    assert report.primary_agreement_metric == "krippendorff_alpha"
    assert report.primary_agreement_score == report.krippendorff_alpha
    assert report.primary_agreement_score >= 0.4
    assert report.verdict == GateVerdict.SHIP


def test_decide_human_panel_verdict_and_threshold_setting() -> None:
    """ThresholdSettings exposes min_rater_agreement and NaN agreement fails the gate."""
    assert ThresholdSettings().min_rater_agreement == 0.4

    verdict, reason = decide_human_panel_verdict(
        agreement_score=float("nan"),
        metric_name="fleiss_kappa",
        min_rater_agreement=0.4,
        outlier_raters=[],
    )
    assert verdict == GateVerdict.DO_NOT_SHIP
    assert "NaN" in reason
