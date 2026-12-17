"""apoptosis: Automated release-gating engine (SHIP vs. DO NOT SHIP)."""

from apoptosis.capabilities import (
    CapabilityProfile,
    GraderType,
    ResolvedPlan,
    Topology,
    resolve_capabilities,
)
from apoptosis.checks import (
    SliceComparison,
    SliceReport,
    compare_paired_scores,
    compare_with_human_annotations,
    default_exact_match_scorer,
    evaluate_slices,
    run_cold_start_test,
    run_human_annotation_test,
    run_paired_comparison_test,
    run_slice_regression_test,
)
from apoptosis.config import ColumnMapping, DataConfig, EvaluationConfig, ThresholdSettings
from apoptosis.evaluation import EvaluationReport, evaluate_from_config, summarize_plan
from apoptosis.loaders import DataSourceConfig, load_dataframe
from apoptosis.models import ComparisonConfig, ComparisonResult, GateVerdict
from apoptosis.stats import (
    PairedStatsSummary,
    bootstrap_confidence_interval,
    compute_cohens_dz,
    compute_paired_bootstrap_stats,
    compute_paired_differences,
    compute_standard_error,
    holm_bonferroni,
    null_shifted_bootstrap_p_value,
)

__all__ = [
    "CapabilityProfile",
    "ColumnMapping",
    "ComparisonConfig",
    "ComparisonResult",
    "DataConfig",
    "DataSourceConfig",
    "EvaluationConfig",
    "EvaluationReport",
    "GateVerdict",
    "GraderType",
    "PairedStatsSummary",
    "ResolvedPlan",
    "SliceComparison",
    "SliceReport",
    "ThresholdSettings",
    "Topology",
    "bootstrap_confidence_interval",
    "compare_paired_scores",
    "compare_with_human_annotations",
    "compute_cohens_dz",
    "compute_paired_bootstrap_stats",
    "compute_paired_differences",
    "compute_standard_error",
    "default_exact_match_scorer",
    "evaluate_from_config",
    "evaluate_slices",
    "holm_bonferroni",
    "load_dataframe",
    "null_shifted_bootstrap_p_value",
    "resolve_capabilities",
    "run_cold_start_test",
    "run_human_annotation_test",
    "run_paired_comparison_test",
    "run_slice_regression_test",
    "summarize_plan",
]
