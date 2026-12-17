"""DataFrame scoring helpers for config-driven evaluation pipelines."""

from __future__ import annotations

import pandas as pd  # type: ignore[import-untyped]

from apoptosis.checks.paired import default_exact_match_scorer, parse_pairwise_preferences


def score_model_column(
    df: pd.DataFrame,
    model_col: str,
    human_col: str | None,
) -> list[float]:
    """Extract numeric scores directly or score outputs against human_col via exact match."""
    if pd.api.types.is_numeric_dtype(df[model_col]):
        return [float(x) for x in df[model_col].tolist()]
    if human_col is None:
        raise ValueError(
            f"Column '{model_col}' is non-numeric and requires a human_annotation column."
        )
    return [
        default_exact_match_scorer(out, ann)
        for out, ann in zip(df[model_col], df[human_col], strict=True)
    ]


def score_pairwise_human(series: pd.Series) -> tuple[list[float], list[float]]:
    """Convert pairwise human preference labels into numeric (champion, challenger) scores."""
    return parse_pairwise_preferences(series)
