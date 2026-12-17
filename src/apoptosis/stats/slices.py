"""Backward-compatible re-exports; see apoptosis.checks.slices and apoptosis.stats."""

from apoptosis.checks.slices import SliceComparison, SliceReport, evaluate_slices
from apoptosis.stats.multiple_testing import holm_bonferroni

__all__ = [
    "SliceComparison",
    "SliceReport",
    "evaluate_slices",
    "holm_bonferroni",
]
