"""Modular release-gate tests that compose statistical primitives from apoptosis.stats."""

from apoptosis.checks.decision import decide_superiority_verdict
from apoptosis.checks.human_panel import (
    HumanPanelReport,
    PairwiseRaterAgreement,
    decide_human_panel_verdict,
    run_human_panel_check,
)
from apoptosis.checks.non_inferiority import (
    NonInferiorityReport,
    SafeguardResult,
    decide_non_inferiority_verdict,
    run_non_inferiority_test,
    run_safeguard_suite,
)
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
from apoptosis.checks.unpaired import (
    UnpairedComparisonResult,
    run_unpaired_comparison_test,
)

__all__ = [
    "HumanPanelReport",
    "NonInferiorityReport",
    "PairwiseRaterAgreement",
    "SafeguardResult",
    "SliceComparison",
    "SliceReport",
    "UnpairedComparisonResult",
    "compare_paired_scores",
    "compare_with_human_annotations",
    "decide_human_panel_verdict",
    "decide_non_inferiority_verdict",
    "decide_superiority_verdict",
    "default_exact_match_scorer",
    "evaluate_slices",
    "run_cold_start_test",
    "run_human_annotation_test",
    "run_human_panel_check",
    "run_non_inferiority_test",
    "run_paired_comparison_test",
    "run_safeguard_suite",
    "run_slice_regression_test",
    "run_unpaired_comparison_test",
]
