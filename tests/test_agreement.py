"""Unit tests for pure statistical inter-rater agreement calculations."""

from __future__ import annotations

import numpy as np
import pytest

from apoptosis.stats import (
    AgreementSummary,
    InterRaterAnalyzer,
    PairwiseKappa,
    compute_inter_rater_agreement,
)


def test_perfect_agreement_multi_category() -> None:
    ratings = [
        ["pass", "pass", "pass"],
        ["fail", "fail", "fail"],
        ["pass", "pass", "pass"],
        ["fail", "fail", "fail"],
    ]
    summary = compute_inter_rater_agreement(ratings)

    assert isinstance(summary, AgreementSummary)
    assert summary.n_items == 4
    assert summary.n_raters == 3
    assert summary.fleiss_kappa == pytest.approx(1.0)
    assert summary.krippendorff_alpha == pytest.approx(1.0)
    assert len(summary.pairwise_kappas) == 3
    assert all(isinstance(pk, PairwiseKappa) for pk in summary.pairwise_kappas)
    assert all(pk.kappa == pytest.approx(1.0) for pk in summary.pairwise_kappas)
    assert summary.mean_rater_kappas == [pytest.approx(1.0)] * 3
    assert summary.outlier_raters == []
    assert summary.consensus == ["pass", "fail", "pass", "fail"]


def test_perfect_agreement_single_category() -> None:
    ratings = [
        ["yes", "yes", "yes"],
        ["yes", "yes", "yes"],
        ["yes", "yes", "yes"],
    ]
    analyzer = InterRaterAnalyzer(ratings)
    summary = analyzer.run()

    assert analyzer.cohens_kappa(0, 1) == pytest.approx(1.0)
    assert summary.fleiss_kappa == pytest.approx(1.0)
    assert summary.krippendorff_alpha == pytest.approx(1.0)
    assert summary.outlier_raters == []
    assert summary.consensus == ["yes", "yes", "yes"]


def test_partial_agreement_with_outlier_rater() -> None:
    # Raters 0 and 1 agree almost always; Rater 2 disagrees systematically.
    ratings = [
        ["A", "A", "B"],
        ["A", "A", "B"],
        ["B", "B", "A"],
        ["B", "B", "A"],
        ["A", "A", "B"],
        ["B", "A", "B"],
    ]
    summary = compute_inter_rater_agreement(ratings, outlier_drop_threshold=0.15)

    assert summary.n_items == 6
    assert summary.n_raters == 3
    assert summary.outlier_raters == [2]
    assert summary.mean_rater_kappas[2] < 0.0
    assert summary.mean_rater_kappas[0] > summary.mean_rater_kappas[2]
    assert summary.mean_rater_kappas[1] > summary.mean_rater_kappas[2]
    assert summary.fleiss_kappa < 0.5
    assert summary.consensus == ["A", "A", "B", "B", "A", "B"]


def test_numeric_ratings_interval_alpha_and_mean_consensus() -> None:
    ratings = np.array(
        [
            [1.0, 1.2, 1.1],
            [4.0, 4.1, 3.9],
            [2.0, 2.2, 2.1],
            [5.0, 4.8, 5.2],
        ]
    )
    summary = compute_inter_rater_agreement(ratings, is_numeric=True)

    assert summary.n_items == 4
    assert summary.n_raters == 3
    assert summary.krippendorff_alpha > 0.95
    assert summary.consensus == pytest.approx([1.1, 4.0, 2.1, 5.0])


def test_missing_ratings_handled_cleanly() -> None:
    ratings_cat = [
        ["A", "A", None],
        ["B", None, "B"],
        ["A", "A", "A"],
        ["B", "B", None],
    ]
    summary_cat = compute_inter_rater_agreement(ratings_cat)
    assert summary_cat.krippendorff_alpha == pytest.approx(1.0)
    assert summary_cat.fleiss_kappa == pytest.approx(1.0)
    assert summary_cat.consensus == ["A", "B", "A", "B"]

    ratings_num = [
        [2.0, 4.0, None],
        [6.0, float("nan"), 8.0],
        [10.0, 10.0, 10.0],
    ]
    summary_num = compute_inter_rater_agreement(ratings_num, is_numeric=True)
    assert summary_num.consensus == pytest.approx([3.0, 7.0, 10.0])
    assert 0.0 < summary_num.krippendorff_alpha < 1.0


def test_invalid_inputs_raise_value_error() -> None:
    with pytest.raises(ValueError, match="At least 2 items"):
        compute_inter_rater_agreement([["A", "A"]])

    with pytest.raises(ValueError, match="At least 2 raters"):
        compute_inter_rater_agreement([["A"], ["B"]])

    with pytest.raises(ValueError, match="All items must have 2 raters"):
        compute_inter_rater_agreement([["A", "B"], ["A"]])

    with pytest.raises(ValueError, match="2D matrix"):
        compute_inter_rater_agreement(np.array([1.0, 2.0, 3.0]))

    with pytest.raises(ValueError, match="Numeric rating expected"):
        compute_inter_rater_agreement([["bad", "1.0"], ["2.0", "2.0"]], is_numeric=True)

    with pytest.raises(ValueError, match="outlier_drop_threshold"):
        compute_inter_rater_agreement([["A", "A"], ["B", "B"]], outlier_drop_threshold=-0.1)
