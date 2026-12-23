"""DataFrame scoring helpers for config-driven evaluation pipelines."""

from __future__ import annotations

import pandas as pd  # type: ignore[import-untyped]

from apoptosis.checks.paired import default_exact_match_scorer, parse_pairwise_preferences


def score_model_column(
    df: pd.DataFrame,
    model_col: str,
    human_col: str | pd.Series | None,
    *,
    drop_na: bool = False,
) -> list[float]:
    """Extract numeric scores directly or score outputs against human_col via exact match."""
    series = df[model_col].dropna() if drop_na else df[model_col]
    if pd.api.types.is_numeric_dtype(series):
        return [float(x) for x in series.tolist()]
    if human_col is None:
        raise ValueError(
            f"Column '{model_col}' is non-numeric and requires a human_annotation column."
        )
    ref_series = df[human_col] if isinstance(human_col, str) else human_col
    if drop_na:
        mask = df[model_col].notna() & ref_series.notna()
        pairs = zip(df.loc[mask, model_col], ref_series.loc[mask], strict=True)
    else:
        pairs = zip(df[model_col], ref_series, strict=True)
    return [default_exact_match_scorer(out, ann) for out, ann in pairs]


def score_pairwise_human(series: pd.Series) -> tuple[list[float], list[float]]:
    """Convert pairwise human preference labels into numeric (champion, challenger) scores."""
    return parse_pairwise_preferences(series)
