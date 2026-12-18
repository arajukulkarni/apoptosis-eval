"""Prompt builder and plain-English explainer for apoptosis evaluation results."""

from __future__ import annotations

from apoptosis.evaluation.runner import EvaluationReport
from apoptosis.models import ComparisonResult
from apoptosis.result_explainer.client import (
    LLMConfig,
    chat_completion_with_metadata,
)


def _format_comparison_metrics(result: ComparisonResult) -> list[str]:
    """Format primary ComparisonResult metrics into structured prompt lines."""
    ci_pct = int(round(result.confidence_level * 100))
    return [
        f"Metric: {result.metric_name}",
        f"Samples (n): {result.n}",
        f"Champion mean: {result.champion_mean:.6f}",
        f"Challenger mean: {result.challenger_mean:.6f}",
        f"mean_diff: {result.mean_diff:+.6f}",
        f"p_value: {result.p_value:.6f}",
        f"cohens_dz: {result.cohens_dz:.6f}",
        f"{ci_pct}% CI: [{result.ci_lower:.6f}, {result.ci_upper:.6f}] "
        f"(ci_lower={result.ci_lower:.6f}, ci_upper={result.ci_upper:.6f})",
        f"Significant: {result.significant}",
    ]


def build_explanation_prompt(report: EvaluationReport | ComparisonResult) -> str:
    """Build a structured prompt summarizing an EvaluationReport or ComparisonResult."""
    lines: list[str] = [
        "Explain the following release-gating evaluation result in plain English:",
        "",
        f"Verdict: {report.verdict.value}",
        f"Reason: {report.reason}",
    ]

    if isinstance(report, ComparisonResult):
        lines.append("Scenarios: paired_comparison")
        lines.append("")
        lines.append("Primary Metrics:")
        lines.extend(f"- {item}" for item in _format_comparison_metrics(report))
        return "\n".join(lines)

    lines.append(f"Topology: {report.plan.topology.value}")
    lines.append(f"Scenarios: {report.plan.scenario_ids}")

    if report.overall is not None:
        lines.append("")
        lines.append("Primary Metrics:")
        lines.extend(f"- {item}" for item in _format_comparison_metrics(report.overall))

    if report.safeguards is not None:
        lines.append("")
        lines.append(f"Safeguards Verdict: {report.safeguards.verdict.value}")
        lines.append(f"Failed Safeguards: {report.safeguards.failed_safeguards}")
        failed_details = [
            sg
            for sg in report.safeguards.safeguards
            if sg.name in report.safeguards.failed_safeguards
        ]
        if failed_details:
            lines.append("Failed Safeguard Details:")
            for sg in failed_details:
                lines.append(
                    f"- {sg.name}: mean_diff={sg.mean_diff:+.4f}, "
                    f"ci_lower={sg.ci_lower:+.4f}, margin={sg.margin:.4f} ({sg.reason})"
                )

    if report.slices is not None:
        lines.append("")
        lines.append(f"Slices Verdict: {report.slices.verdict.value}")
        lines.append(f"Regressed Slices: {report.slices.regressed_slices}")
        regressed_details = [sc for sc in report.slices.slices if sc.regressed]
        if regressed_details:
            lines.append("Regressed Slice Details:")
            for sc in regressed_details:
                lines.append(
                    f"- {sc.slice_name}: mean_diff={sc.result.mean_diff:+.4f}, "
                    f"adjusted_p_value={sc.adjusted_p_value:.4f}, "
                    f"cohens_dz={sc.result.cohens_dz:.4f}"
                )

    if report.unsupported_scenarios:
        lines.append("")
        lines.append(f"Unsupported Scenarios: {report.unsupported_scenarios}")

    return "\n".join(lines)


def explain_result_with_model(
    report: EvaluationReport | ComparisonResult,
    *,
    config: LLMConfig | None = None,
) -> tuple[str, str]:
    """Generate a plain-English explanation and return (explanation, model_used)."""
    prompt = build_explanation_prompt(report)
    res = chat_completion_with_metadata(prompt, config=config)
    return res.content, res.model


def explain_result(
    report: EvaluationReport | ComparisonResult,
    *,
    config: LLMConfig | None = None,
) -> str:
    """Generate a plain-English explanation for an EvaluationReport or ComparisonResult."""
    explanation, _ = explain_result_with_model(report, config=config)
    return explanation
