"""Exactness checks against independent textbook implementations.

Holm-Bonferroni and the agreement statistics are deterministic formulas, so they must
match a from-scratch reference implementation to floating-point precision.
"""

from __future__ import annotations

from itertools import combinations

import numpy as np
import pytest

from apoptosis import holm_bonferroni
from apoptosis.stats.agreement import compute_inter_rater_agreement

pytestmark = pytest.mark.statistical

TOL = 1e-12


def _reference_holm(p: np.ndarray) -> np.ndarray:
    m = len(p)
    order = np.argsort(p, kind="stable")
    adjusted_sorted = np.maximum.accumulate((m - np.arange(m)) * p[order])
    out = np.empty(m)
    out[order] = np.minimum(adjusted_sorted, 1.0)
    return out


def _reference_cohen(a: np.ndarray, b: np.ndarray) -> float:
    cats = np.union1d(a, b)
    po = float(np.mean(a == b))
    pe = float(sum(np.mean(a == c) * np.mean(b == c) for c in cats))
    return (po - pe) / (1.0 - pe)


def _reference_fleiss(ratings: np.ndarray) -> float:
    n_items, n_raters = ratings.shape
    cats = np.unique(ratings)
    counts = np.array([[np.sum(row == c) for c in cats] for row in ratings], dtype=float)
    p_i = (np.sum(counts**2, axis=1) - n_raters) / (n_raters * (n_raters - 1))
    p_bar = float(np.mean(p_i))
    p_j = counts.sum(axis=0) / (n_items * n_raters)
    pe = float(np.sum(p_j**2))
    return (p_bar - pe) / (1.0 - pe)


def _reference_krippendorff_nominal(ratings: np.ndarray) -> float:
    cats = list(np.unique(ratings))
    idx = {c: i for i, c in enumerate(cats)}
    k = len(cats)
    coincidence = np.zeros((k, k))
    for row in ratings:
        m_u = len(row)
        for i, j in ((i, j) for i in range(m_u) for j in range(m_u) if i != j):
            coincidence[idx[row[i]], idx[row[j]]] += 1.0 / (m_u - 1)
    n_c = coincidence.sum(axis=1)
    n = n_c.sum()
    d_o = (n - np.trace(coincidence)) / n
    d_e = (n * n - np.sum(n_c**2)) / (n * (n - 1))
    return float(1.0 - d_o / d_e)


def test_holm_matches_reference() -> None:
    rng = np.random.default_rng(7000)
    for _ in range(300):
        p = rng.uniform(0.0, 1.0, rng.integers(1, 80)) ** 3
        adjusted, rejected = holm_bonferroni(list(p), alpha=0.05)
        ref = _reference_holm(p)
        np.testing.assert_allclose(adjusted, ref, atol=TOL)
        assert rejected == list(ref <= 0.05)


def test_holm_edge_values() -> None:
    adjusted, rejected = holm_bonferroni([0.0, 1.0, 0.0, 1.0], alpha=0.05)
    assert adjusted == [0.0, 1.0, 0.0, 1.0]
    assert rejected == [True, False, True, False]


def test_agreement_statistics_match_reference() -> None:
    rng = np.random.default_rng(7100)
    for _ in range(60):
        truth = rng.integers(0, 3, 80)
        ratings = np.stack(
            [np.where(rng.random(80) < 0.7, truth, rng.integers(0, 3, 80)) for _ in range(3)],
            axis=1,
        )
        summary = compute_inter_rater_agreement(ratings.astype(str).tolist())
        assert abs(summary.fleiss_kappa - _reference_fleiss(ratings)) < TOL
        assert abs(summary.krippendorff_alpha - _reference_krippendorff_nominal(ratings)) < TOL
        pairs = {(int(pk.rater_a), int(pk.rater_b)): pk.kappa for pk in summary.pairwise_kappas}
        for i, j in combinations(range(3), 2):
            ref = _reference_cohen(ratings[:, i], ratings[:, j])
            assert abs(pairs[(i, j)] - ref) < TOL
