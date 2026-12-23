"""Deterministic hashing and seeding utilities."""

from __future__ import annotations

import hashlib

import numpy as np


def derive_seed(values: np.ndarray) -> int:
    """Derive a deterministic 64-bit integer seed from a numeric array payload."""
    arr = np.ascontiguousarray(np.sort(np.asarray(values, dtype=np.float64)))
    digest = hashlib.sha256(arr.tobytes()).digest()
    return int.from_bytes(digest[:8], byteorder="little", signed=False)
