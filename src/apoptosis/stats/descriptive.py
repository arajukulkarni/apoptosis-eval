"""Descriptive statistical primitives (array validation, differences, SE, Cohen's dz)."""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np


def to_validated_array(values: Sequence[float] | np.ndarray, name: str) -> np.ndarray:
    """Convert a 1D numeric sequence into a finite float64 numpy array."""
    arr = np.asarray(values, dtype=np.float64)
    if arr.ndim != 1:
        raise ValueError(f"{name} must be 1-dimensional, got shape {arr.shape}.")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} contains NaN or Inf values.")
    return arr


def compute_paired_differences(
    champion_scores: Sequence[float] | np.ndarray,
    challenger_scores: Sequence[float] | np.ndarray,
    *,
    higher_is_better: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Validate paired arrays and return (champion, challenger, directional_differences).

    Positive differences always indicate Challenger improvement over Champion.
    """
    champ = to_validated_array(champion_scores, "champion_scores")
    chal = to_validated_array(challenger_scores, "challenger_scores")

    if champ.shape[0] != chal.shape[0]:
        raise ValueError(
            f"Length mismatch: champion_scores ({champ.shape[0]}) != "
            f"challenger_scores ({chal.shape[0]})."
        )
    if champ.shape[0] < 2:
        raise ValueError(
            f"At least 2 paired observations are required, got n={champ.shape[0]}."
        )

    diff = (chal - champ) if higher_is_better else (champ - chal)
    if not np.all(np.isfinite(diff)):
        raise ValueError("Paired differences contain non-finite values.")
    return champ, chal, diff


def compute_standard_error(values: np.ndarray) -> float:
    """Compute sample standard error (std(ddof=1) / sqrt(n)) for a 1D array."""
    n = int(values.shape[0])
    if n < 2:
        raise ValueError(f"At least 2 observations are required for standard error, got n={n}.")
    std = float(np.std(values, ddof=1))
    return std / math.sqrt(n)


def compute_cohens_dz(differences: np.ndarray) -> float:
    """Compute paired-samples Cohen's dz (mean_diff / std_diff)."""
    n = int(differences.shape[0])
    if n < 2:
        raise ValueError(f"At least 2 observations are required for Cohen's dz, got n={n}.")
    mean_diff = float(np.mean(differences))
    std_diff = float(np.std(differences, ddof=1))
    if std_diff == 0.0 or np.all(differences == differences[0]):
        return 0.0 if mean_diff == 0.0 else math.copysign(math.inf, mean_diff)
    return mean_diff / std_diff
