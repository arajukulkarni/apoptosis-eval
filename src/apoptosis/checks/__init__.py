"""Modular release-gate tests that compose statistical primitives from apoptosis.stats."""

from apoptosis.checks.decision import decide_superiority_verdict
from apoptosis.checks.paired import (
    compare_paired_scores,
    compare_with_human_annotations,
    default_exact_match_scorer,
    run_cold_start_test,
    run_human_annotation_test,
    run_paired_comparison_test,
)
from apoptosis.checks.slices import (
    SliceComparison,
    SliceReport,
    evaluate_slices,
    run_slice_regression_test,
)

__all__ = [
    "SliceComparison",
    "SliceReport",
    "compare_paired_scores",
    "compare_with_human_annotations",
    "decide_superiority_verdict",
    "default_exact_match_scorer",
    "evaluate_slices",
    "run_cold_start_test",
    "run_human_annotation_test",
    "run_paired_comparison_test",
    "run_slice_regression_test",
]
