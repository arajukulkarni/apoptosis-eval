"""Pure statistical inter-rater agreement calculations (kappa and Krippendorff's alpha)."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class PairwiseKappa:
    """Pairwise Cohen's kappa between two raters."""

    rater_a: int
    rater_b: int
    kappa: float


@dataclass(frozen=True, slots=True)
class AgreementSummary:
    """Pure statistical summary of inter-rater agreement and outlier detection."""

    n_items: int
    n_raters: int
    fleiss_kappa: float
    krippendorff_alpha: float
    pairwise_kappas: list[PairwiseKappa]
    mean_rater_kappas: list[float]
    outlier_raters: list[int]
    consensus: list[object]


def _is_missing(value: object) -> bool:
    """Return True if a rating value is None or NaN."""
    if value is None:
        return True
    if isinstance(value, (float, np.floating)):
        return math.isnan(float(value))
    return False


class InterRaterAnalyzer:
    """Analyzer for multi-rater agreement, outlier detection, and item consensus."""

    __slots__ = (
        "_validated",
        "is_numeric",
        "outlier_drop_threshold",
        "ratings",
    )

    def __init__(
        self,
        ratings: Sequence[Sequence[object]] | np.ndarray,
        *,
        is_numeric: bool = False,
        outlier_drop_threshold: float = 0.15,
    ) -> None:
        """Initialize the analyzer with a 2D ratings matrix and configuration."""
        self.ratings = ratings
        self.is_numeric = is_numeric
        self.outlier_drop_threshold = outlier_drop_threshold
        self._validated: list[list[object]] | None = None

    def _validate_ratings(self) -> list[list[object]]:
        """Validate 2D ratings (n_items >= 2, n_raters >= 2) and normalize missing values."""
        if self._validated is not None:
            return self._validated

        if self.outlier_drop_threshold < 0.0 or not math.isfinite(self.outlier_drop_threshold):
            msg = (
                "outlier_drop_threshold must be finite and >= 0.0, "
                f"got {self.outlier_drop_threshold}."
            )
            raise ValueError(msg)

        rows: list[list[object]]
        if isinstance(self.ratings, np.ndarray):
            if self.ratings.ndim != 2:
                raise ValueError(f"ratings must be a 2D matrix, got ndim={self.ratings.ndim}.")
            rows = [list(row) for row in self.ratings.tolist()]
        else:
            if isinstance(self.ratings, (str, bytes)):
                raise ValueError("ratings must be a 2D sequence of sequences, not a string.")
            rows = []
            for row in self.ratings:
                if isinstance(row, (str, bytes)):
                    raise ValueError("Each item row in ratings must be a sequence, not a string.")
                rows.append(list(row))

        n_items = len(rows)
        if n_items < 2:
            raise ValueError(f"At least 2 items are required, got n_items={n_items}.")

        n_raters = len(rows[0])
        if n_raters < 2:
            raise ValueError(f"At least 2 raters are required, got n_raters={n_raters}.")

        normalized: list[list[object]] = []
        for idx, row in enumerate(rows):
            if len(row) != n_raters:
                raise ValueError(
                    f"All items must have {n_raters} raters; item {idx} has {len(row)}."
                )
            norm_row: list[object] = []
            for val in row:
                if _is_missing(val):
                    norm_row.append(None)
                elif self.is_numeric:
                    try:
                        num = float(val)  # type: ignore[arg-type]
                    except (TypeError, ValueError) as exc:
                        raise ValueError(
                            f"Numeric rating expected at item {idx}, got {val!r}."
                        ) from exc
                    if not math.isfinite(num):
                        raise ValueError(
                            f"Numeric ratings must be finite, got {val!r} at item {idx}."
                        )
                    norm_row.append(num)
                else:
                    norm_row.append(val)
            normalized.append(norm_row)

        self._validated = normalized
        return normalized

    def cohens_kappa(self, rater_a: int, rater_b: int) -> float:
        """Compute pairwise Cohen's kappa between two raters, ignoring pairs with None."""
        rows = self._validate_ratings()
        n_raters = len(rows[0])
        if not (0 <= rater_a < n_raters) or not (0 <= rater_b < n_raters):
            raise ValueError(
                f"Rater indices ({rater_a}, {rater_b}) out of range for {n_raters} raters."
            )

        pairs = [
            (row[rater_a], row[rater_b])
            for row in rows
            if row[rater_a] is not None and row[rater_b] is not None
        ]
        n = len(pairs)
        if n == 0:
            return 0.0

        counts_a = Counter(a for a, _ in pairs)
        counts_b = Counter(b for _, b in pairs)
        categories = set(counts_a.keys()) | set(counts_b.keys())

        if len(categories) == 1:
            return 1.0

        p_o = sum(1 for a, b in pairs if a == b) / n
        p_e = sum((counts_a[c] / n) * (counts_b[c] / n) for c in categories)

        if p_e >= 1.0:
            return 1.0 if math.isclose(p_o, 1.0, abs_tol=1e-12) else 0.0

        return (p_o - p_e) / (1.0 - p_e)

    def fleiss_kappa(self) -> float:
        """Compute Fleiss' kappa across all raters for categorical/discrete ratings."""
        rows = self._validate_ratings()

        item_counts: list[tuple[int, Counter[object]]] = []
        total_counts: Counter[object] = Counter()
        total_ratings = 0

        for row in rows:
            valid = [v for v in row if v is not None]
            n_i = len(valid)
            if n_i < 2:
                continue
            counts = Counter(valid)
            item_counts.append((n_i, counts))
            total_counts.update(counts)
            total_ratings += n_i

        if not item_counts or total_ratings == 0:
            return 0.0

        if len(total_counts) == 1:
            return 1.0

        p_bar = sum(
            (sum(c * (c - 1) for c in counts.values())) / (n_i * (n_i - 1))
            for n_i, counts in item_counts
        ) / len(item_counts)

        p_e = sum((count / total_ratings) ** 2 for count in total_counts.values())

        if p_e >= 1.0:
            return 1.0 if math.isclose(p_bar, 1.0, abs_tol=1e-12) else 0.0

        return (p_bar - p_e) / (1.0 - p_e)

    def krippendorff_alpha(self) -> float:
        """Compute Krippendorff's alpha (interval if is_numeric=True, nominal otherwise)."""
        rows = self._validate_ratings()
        units = [[v for v in row if v is not None] for row in rows]
        units = [u for u in units if len(u) >= 2]

        if not units:
            return 0.0

        all_values = [v for u in units for v in u]
        n = len(all_values)
        if n < 2:
            return 0.0

        if self.is_numeric:
            return self._krippendorff_interval(units, all_values, n)
        return self._krippendorff_nominal(units, all_values, n)

    @staticmethod
    def _krippendorff_nominal(
        units: list[list[object]],
        all_values: list[object],
        n: int,
    ) -> float:
        """Compute Krippendorff's alpha using the nominal disagreement metric."""
        d_o_num = 0.0
        for u in units:
            m_u = len(u)
            counts_u = Counter(u)
            disagreements_u = m_u * m_u - sum(c * c for c in counts_u.values())
            d_o_num += disagreements_u / (m_u - 1)
        d_o = d_o_num / n

        total_counts = Counter(all_values)
        d_e = (n * n - sum(c * c for c in total_counts.values())) / (n * (n - 1))

        if d_e == 0.0:
            return 1.0 if d_o == 0.0 else 0.0
        return 1.0 - (d_o / d_e)

    @staticmethod
    def _krippendorff_interval(
        units: list[list[object]],
        all_values: list[object],
        n: int,
    ) -> float:
        """Compute Krippendorff's alpha using the interval squared-difference metric."""
        d_o_num = 0.0
        for u in units:
            m_u = len(u)
            vals = [float(v) for v in u]  # type: ignore[arg-type]
            mean_u = math.fsum(vals) / m_u
            ss_u = math.fsum((v - mean_u) ** 2 for v in vals)
            d_o_num += (2.0 * m_u * ss_u) / (m_u - 1)
        d_o = d_o_num / n

        num_all = [float(v) for v in all_values]  # type: ignore[arg-type]
        mean_all = math.fsum(num_all) / n
        ss_all = math.fsum((v - mean_all) ** 2 for v in num_all)
        d_e = (2.0 * ss_all) / (n - 1)

        if d_e == 0.0:
            return 1.0 if d_o == 0.0 else 0.0
        return 1.0 - (d_o / d_e)

    def _detect_outliers(
        self, pairwise_kappas: list[PairwiseKappa]
    ) -> tuple[list[float], list[int]]:
        """Compute each rater's mean pairwise kappa and flag outlier raters."""
        rows = self._validate_ratings()
        n_raters = len(rows[0])

        rater_kappas: list[list[float]] = [[] for _ in range(n_raters)]
        for pk in pairwise_kappas:
            rater_kappas[pk.rater_a].append(pk.kappa)
            rater_kappas[pk.rater_b].append(pk.kappa)

        mean_rater_kappas = [
            sum(ks) / len(ks) if ks else 0.0 for ks in rater_kappas
        ]

        outliers: list[int] = []
        if n_raters >= 3:
            for r in range(n_raters):
                others = [mean_rater_kappas[j] for j in range(n_raters) if j != r]
                others_mean = sum(others) / len(others)
                rater_mean = mean_rater_kappas[r]
                if (others_mean - rater_mean) >= self.outlier_drop_threshold or (
                    rater_mean < 0.0 and others_mean > 0.0
                ):
                    outliers.append(r)

        return mean_rater_kappas, outliers

    def _compute_consensus(self) -> list[object]:
        """Compute majority vote per item for categorical ratings or mean for numeric ratings."""
        rows = self._validate_ratings()
        consensus: list[object] = []

        for row in rows:
            valid = [v for v in row if v is not None]
            if not valid:
                consensus.append(None)
            elif self.is_numeric:
                num_vals = [float(v) for v in valid]  # type: ignore[arg-type]
                consensus.append(math.fsum(num_vals) / len(num_vals))
            else:
                # Counter preserves insertion order in Python 3.7+, giving deterministic tie-breaks.
                winner = Counter(valid).most_common(1)[0][0]
                consensus.append(winner)

        return consensus

    def run(self) -> AgreementSummary:
        """Run all inter-rater agreement calculations and return an AgreementSummary."""
        rows = self._validate_ratings()
        n_items = len(rows)
        n_raters = len(rows[0])

        pairwise_kappas = [
            PairwiseKappa(
                rater_a=a,
                rater_b=b,
                kappa=self.cohens_kappa(a, b),
            )
            for a in range(n_raters)
            for b in range(a + 1, n_raters)
        ]

        fleiss = self.fleiss_kappa()
        alpha = self.krippendorff_alpha()
        mean_rater_kappas, outlier_raters = self._detect_outliers(pairwise_kappas)
        consensus = self._compute_consensus()

        return AgreementSummary(
            n_items=n_items,
            n_raters=n_raters,
            fleiss_kappa=fleiss,
            krippendorff_alpha=alpha,
            pairwise_kappas=pairwise_kappas,
            mean_rater_kappas=mean_rater_kappas,
            outlier_raters=outlier_raters,
            consensus=consensus,
        )


def compute_inter_rater_agreement(
    ratings: Sequence[Sequence[object]] | np.ndarray,
    *,
    is_numeric: bool = False,
    outlier_drop_threshold: float = 0.15,
) -> AgreementSummary:
    """Compute inter-rater agreement metrics, outlier raters, and item consensus."""
    return InterRaterAnalyzer(
        ratings,
        is_numeric=is_numeric,
        outlier_drop_threshold=outlier_drop_threshold,
    ).run()
