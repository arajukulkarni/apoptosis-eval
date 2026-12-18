"""Shared deterministic fixtures for SHIP, DO NOT SHIP, and INCONCLUSIVE test cases."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest


@pytest.fixture()
def well_powered_ship_df() -> pd.DataFrame:
    """Deterministic well-powered dataset (n=80 per slice) that yields SHIP."""
    rng = np.random.default_rng(101)
    slices = ["retail", "enterprise", "smb"]
    rows: list[dict[str, object]] = []
    for sl in slices:
        champ = rng.normal(loc=0.75, scale=0.04, size=80)
        chal = champ + rng.normal(loc=0.06, scale=0.02, size=80)
        for c_val, ch_val in zip(champ, chal, strict=True):
            rows.append(
                {
                    "slice": sl,
                    "champion_score": float(np.clip(c_val, 0.0, 1.0)),
                    "challenger_score": float(np.clip(ch_val, 0.0, 1.0)),
                }
            )
    return pd.DataFrame(rows)


@pytest.fixture()
def clear_regression_df() -> pd.DataFrame:
    """Deterministic dataset where one slice clearly regresses -> DO NOT SHIP."""
    rng = np.random.default_rng(202)
    rows: list[dict[str, object]] = []
    for sl, delta in [("retail", 0.05), ("enterprise", -0.20), ("smb", 0.04)]:
        champ = rng.normal(loc=0.80, scale=0.03, size=80)
        chal = champ + rng.normal(loc=delta, scale=0.02, size=80)
        for c_val, ch_val in zip(champ, chal, strict=True):
            rows.append(
                {
                    "slice": sl,
                    "champion_score": float(np.clip(c_val, 0.0, 1.0)),
                    "challenger_score": float(np.clip(ch_val, 0.0, 1.0)),
                }
            )
    return pd.DataFrame(rows)


@pytest.fixture()
def underpowered_inconclusive_df() -> pd.DataFrame:
    """Deterministic underpowered / straddling-CI slice dataset -> INCONCLUSIVE."""
    rng = np.random.default_rng(303)
    rows: list[dict[str, object]] = []
    # Overall slightly positive, but noisy small slices (n=6) whose CIs straddle -margin
    for sl in ["retail", "enterprise", "smb"]:
        champ = rng.normal(loc=0.70, scale=0.12, size=6)
        chal = champ + rng.normal(loc=0.01, scale=0.10, size=6)
        for c_val, ch_val in zip(champ, chal, strict=True):
            rows.append(
                {
                    "slice": sl,
                    "champion_score": float(np.clip(c_val, 0.0, 1.0)),
                    "challenger_score": float(np.clip(ch_val, 0.0, 1.0)),
                }
            )
    return pd.DataFrame(rows)
