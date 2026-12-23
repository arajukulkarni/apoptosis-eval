"""Prompt builder and plain-English explainer for apoptosis evaluation results."""

from __future__ import annotations

from apoptosis.evaluation.runner import EvaluationReport
from apoptosis.models import ComparisonResult, GateVerdict
from apoptosis.result_explainer.client import (
    LLMConfig,
    chat_completion_with_metadata,
)


class ResultExplainer:
    """Prompt builder and plain-English explainer for evaluation results."""

    def __init__(self, config: LLMConfig | None = None) -> None:
        """Initialize the explainer with an optional LLMConfig."""
        self.config = config

    @staticmethod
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
            f"mde: {result.mde:.6f}",
            f"{ci_pct}% CI: [{result.ci_lower:.6f}, {result.ci_upper:.6f}] "
            f"(ci_lower={result.ci_lower:.6f}, ci_upper={result.ci_upper:.6f})",
            f"Significant: {result.significant}",
        ]

    @staticmethod
    def _format_human_panel(report: EvaluationReport) -> list[str]:
        """Format human-panel agreement summary lines when present."""
        if report.human_panel is None:
            return []
        hp = report.human_panel
        lines = [
            "",
            f"Human Panel Verdict: {hp.verdict.value}",
            f"Human Panel Agreement ({hp.primary_agreement_metric}): "
            f"{hp.primary_agreement_score:.4f} (min={hp.min_rater_agreement:.4f})",
        ]
        if hp.outlier_raters:
            lines.append(f"Outlier Raters: {hp.outlier_raters}")
        return lines

    @classmethod
    def _format_primary(cls, report: EvaluationReport) -> list[str]:
        """Format primary paired or unpaired comparison lines when present."""
        if report.overall is None:
            return []
        return [
            "",
            "Primary Metrics:",
            *(f"- {item}" for item in cls._format_comparison_metrics(report.overall)),
        ]

    @staticmethod
    def _format_unpaired(report: EvaluationReport) -> list[str]:
        """Format unpaired Champion vs. Challenger comparison lines when present."""
        if report.unpaired is None:
            return []
        up = report.unpaired
        ci_pct = int(round(up.confidence_level * 100))
        lines = [
            "",
            "Unpaired Metrics:",
            f"- Verdict: {up.verdict.value}",
            f"- Metric: {up.metric_name}",
            f"- Samples (n): champion={up.n_champion}, challenger={up.n_challenger}",
            f"- Champion mean: {up.champion_mean:.6f}",
            f"- Challenger mean: {up.challenger_mean:.6f}",
            f"- mean_diff: {up.mean_diff:+.6f}",
            f"- p_value: {up.p_value:.6f}",
            f"- cohens_d: {up.cohens_d:.6f}",
            f"- mde: {up.mde:.6f}",
            f"- {ci_pct}% CI: [{up.ci_lower:.6f}, {up.ci_upper:.6f}]",
            f"- Significant: {up.significant}",
        ]
        if up.warnings:
            lines.append(f"- Warnings: {up.warnings}")
        return lines

    @staticmethod
    def _format_safeguards(report: EvaluationReport) -> list[str]:
        """Format non-inferiority safeguard lines when present."""
        if report.safeguards is None:
            return []
        lines = [
            "",
            f"Safeguards Verdict: {report.safeguards.verdict.value}",
            f"Failed Safeguards: {report.safeguards.failed_safeguards}",
            f"Inconclusive Safeguards: {report.safeguards.inconclusive_safeguards}",
        ]
        flagged_names = set(report.safeguards.failed_safeguards) | set(
            report.safeguards.inconclusive_safeguards
        )
        flagged_details = [sg for sg in report.safeguards.safeguards if sg.name in flagged_names]
        if flagged_details:
            lines.append("Flagged Safeguard Details:")
            for sg in flagged_details:
                lines.append(
                    f"- {sg.name}: mean_diff={sg.mean_diff:+.4f}, "
                    f"ci_lower={sg.ci_lower:+.4f}, margin={sg.margin:.4f}, "
                    f"mde={sg.mde:.4f}, verdict={sg.verdict.value} ({sg.reason})"
                )
        return lines

    @staticmethod
    def _format_slices(report: EvaluationReport) -> list[str]:
        """Format slice regression and inconclusive slice lines when present."""
        if report.slices is None:
            return []
        lines = [
            "",
            f"Slices Verdict: {report.slices.verdict.value}",
            f"Regressed Slices: {report.slices.regressed_slices}",
            f"Inconclusive Slices: {report.slices.inconclusive_slices}",
        ]
        flagged_details = [
            sc
            for sc in report.slices.slices
            if sc.regressed or sc.verdict is GateVerdict.INCONCLUSIVE
        ]
        if flagged_details:
            lines.append("Flagged Slice Details:")
            for sc in flagged_details:
                note_part = f", note={sc.note}" if sc.note else ""
                lines.append(
                    f"- {sc.slice_name}: mean_diff={sc.result.mean_diff:+.4f}, "
                    f"adjusted_p_value={sc.adjusted_p_value:.4f}, "
                    f"cohens_dz={sc.result.cohens_dz:.4f}, mde={sc.mde:.4f}, "
                    f"verdict={sc.verdict.value}{note_part}"
                )
        return lines

    def build_prompt(self, report: EvaluationReport | ComparisonResult) -> str:
        """Build a structured prompt summarizing an EvaluationReport or ComparisonResult."""
        lines: list[str] = [
            "Explain the following release-gating evaluation result in plain English:",
            "",
            f"Verdict: {report.verdict.value}",
            f"Reason: {report.reason}",
        ]
        if report.verdict is GateVerdict.INCONCLUSIVE:
            lines.append(
                "Note: Verdict is INCONCLUSIVE (not enough data / MDE exceeds margin); "
                "explain what additional sample size or evidence is needed to reach a "
                "definitive verdict."
            )

        if isinstance(report, ComparisonResult):
            lines.append("Scenarios: paired_comparison")
            lines.append("")
            lines.append("Primary Metrics:")
            lines.extend(f"- {item}" for item in self._format_comparison_metrics(report))
            if report.warnings:
                lines.append("")
                lines.append("Warnings:")
                lines.extend(f"- {w}" for w in report.warnings)
            return "\n".join(lines)

        lines.append(f"Topology: {report.plan.topology.value}")
        lines.append(f"Scenarios: {report.plan.scenario_ids}")
        lines.extend(self._format_human_panel(report))
        lines.extend(self._format_primary(report))
        lines.extend(self._format_unpaired(report))
        lines.extend(self._format_safeguards(report))
        lines.extend(self._format_slices(report))

        if report.warnings:
            lines.append("")
            lines.append("Warnings:")
            lines.extend(f"- {w}" for w in report.warnings)

        if report.unsupported_scenarios:
            lines.append("")
            lines.append(f"Unsupported Scenarios: {report.unsupported_scenarios}")

        return "\n".join(lines)

    def explain_with_model(
        self,
        report: EvaluationReport | ComparisonResult,
    ) -> tuple[str, str]:
        """Generate a plain-English explanation and return (explanation, model_used)."""
        prompt = self.build_prompt(report)
        res = chat_completion_with_metadata(prompt, config=self.config)
        return res.content, res.model

    def explain(self, report: EvaluationReport | ComparisonResult) -> str:
        """Generate a plain-English explanation for an EvaluationReport or ComparisonResult."""
        explanation, _ = self.explain_with_model(report)
        return explanation


def build_explanation_prompt(report: EvaluationReport | ComparisonResult) -> str:
    """Build a structured prompt summarizing an EvaluationReport or ComparisonResult."""
    return ResultExplainer().build_prompt(report)


def explain_result_with_model(
    report: EvaluationReport | ComparisonResult,
    *,
    config: LLMConfig | None = None,
) -> tuple[str, str]:
    """Generate a plain-English explanation and return (explanation, model_used)."""
    return ResultExplainer(config=config).explain_with_model(report)


def explain_result(
    report: EvaluationReport | ComparisonResult,
    *,
    config: LLMConfig | None = None,
) -> str:
    """Generate a plain-English explanation for an EvaluationReport or ComparisonResult."""
    return ResultExplainer(config=config).explain(report)
