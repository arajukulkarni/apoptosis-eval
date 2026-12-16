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
