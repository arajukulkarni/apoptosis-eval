"""Shared helpers for the statistical (Monte Carlo) test suite.

Every simulation uses a fixed seed, so results are fully deterministic: a test either
always passes or always fails for a given version of the code. Thresholds include a
binomial tolerance of 3 standard errors around the target rate, so they test the
statistical property itself rather than one lucky draw.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable

import numpy as np

from apoptosis import ComparisonConfig, GateVerdict

# Bootstrap resamples used inside the simulations. Lower than the production default
# (2000) to keep the suite fast; the properties tested hold at this resolution too.
SIM_BOOTSTRAP = 500

SIM_CFG = ComparisonConfig(n_bootstrap=SIM_BOOTSTRAP, min_n=None)


def upper_bound(target: float, reps: int, k: float = 3.0) -> float:
    """Highest acceptable observed rate when the true rate is `target` (target + k*SE)."""
    return target + k * math.sqrt(target * (1.0 - target) / reps)


def lower_bound(target: float, reps: int, k: float = 3.0) -> float:
    """Lowest acceptable observed rate when the true rate is `target` (target - k*SE)."""
    return target - k * math.sqrt(target * (1.0 - target) / reps)


def verdict_rates(run_once: Callable[[], GateVerdict], reps: int) -> dict[GateVerdict, float]:
    """Run a simulated release `reps` times and return the share of each verdict."""
    counts = Counter(run_once() for _ in range(reps))
    return {v: counts.get(v, 0) / reps for v in GateVerdict}


def paired_data(
    rng: np.random.Generator, kind: str, n: int, shift: float = 0.0
) -> tuple[np.ndarray, np.ndarray]:
    """Generate correlated champion/challenger scores whose true mean difference is `shift`.

    kinds:
      normal - correlated Gaussian scores
      skewed - lognormal costs with a heavy right tail
      heavy  - Student t (2.5 df): very heavy tails, finite mean
      binary - 0/1 accuracy-style metric (p=0.8)
      rare   - rare-event metric (2% failure rate)
    """
    if kind == "normal":
        a = rng.normal(0.0, 1.0, n)
        b = a * 0.5 + rng.normal(0.0, 1.0, n) * 0.87
    elif kind == "skewed":
        a = rng.lognormal(0.0, 1.2, n)
        b = a * rng.lognormal(0.0, 0.5, n) / math.exp(0.125)
    elif kind == "heavy":
        a = rng.standard_t(2.5, n)
        b = a + rng.standard_t(2.5, n)
    elif kind == "binary":
        a = rng.binomial(1, 0.8, n).astype(float)
        b = np.where(rng.random(n) < 0.3, rng.binomial(1, 0.8, n), a).astype(float)
    elif kind == "rare":
        a = (rng.random(n) < 0.02).astype(float)
        b = (rng.random(n) < 0.02).astype(float)
    else:
        raise ValueError(f"unknown kind {kind!r}")
    return a, b + shift
