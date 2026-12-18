"""Config-driven evaluation orchestrator composing checks from apoptosis.checks."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from apoptosis.capabilities import ResolvedPlan, Topology, resolve_capabilities
from apoptosis.checks.non_inferiority import NonInferiorityReport, run_safeguard_suite
from apoptosis.checks.paired import run_cold_start_test, run_paired_comparison_test
from apoptosis.checks.slices import SliceReport, run_slice_regression_test
from apoptosis.checks.unpaired import UnpairedComparisonResult, run_unpaired_comparison_test
from apoptosis.config import EvaluationConfig
from apoptosis.evaluation.scoring import score_model_column, score_pairwise_human
from apoptosis.loaders import load_dataframe
from apoptosis.models import ComparisonResult, GateVerdict


class EvaluationReport(BaseModel):
    """Result of running all configured checks for an EvaluationConfig."""

    plan: ResolvedPlan
    overall: ComparisonResult | None = None
    unpaired: UnpairedComparisonResult | None = None
    slices: SliceReport | None = None
    safeguards: NonInferiorityReport | None = None
    verdict: GateVerdict
    reason: str
    unsupported_scenarios: list[int]


def evaluate_from_config(cfg: EvaluationConfig) -> EvaluationReport:
    """Load data from cfg.source, resolve capabilities, and run configured tests."""
    df = load_dataframe(cfg.source)
    profile = cfg.to_capability_profile(df)
    plan = resolve_capabilities(profile)
    cols = cfg.columns

    overall: ComparisonResult | None = None
    unpaired_report: UnpairedComparisonResult | None = None
    slice_report: SliceReport | None = None
    safeguard_report: NonInferiorityReport | None = None
    supported_now = {1, 3, 14, 15, 16, 19}
    unsupported = [sid for sid in plan.scenario_ids if sid not in supported_now]

    human_col = cols.human_annotation_cols[0] if cols.human_annotation_cols else None

    if plan.topology is Topology.TWO_MODEL_PAIRED and (
        1 in plan.scenario_ids or 14 in plan.scenario_ids
    ):
        if cols.champion_col and cols.challenger_col:
            champ_scores = score_model_column(df, cols.champion_col, human_col)
            chal_scores = score_model_column(df, cols.challenger_col, human_col)
        elif human_col is not None:
            champ_scores, chal_scores = score_pairwise_human(df[human_col])
        else:
            raise ValueError("Cannot score paired comparison without model or human columns.")

        overall = run_paired_comparison_test(champ_scores, chal_scores, config=cfg.thresholds)
        if 16 in plan.scenario_ids and cols.slice_col:
            slice_report = run_slice_regression_test(
                df[cols.slice_col],
                champ_scores,
                chal_scores,
                config=cfg.thresholds,
            )

    elif plan.topology is Topology.SINGLE_MODEL and (
        3 in plan.scenario_ids or 14 in plan.scenario_ids
    ):
        model_col = cols.challenger_col or cols.champion_col
        if model_col is None:
            raise ValueError("1-model evaluation requires champion_col or challenger_col.")
        target = cfg.thresholds.target_floor
        if target is None:
            raise ValueError(
                "1-model cold-start evaluation requires 'thresholds.target_floor'."
            )
        scores = score_model_column(df, model_col, human_col)
        overall = run_cold_start_test(scores, target_floor=target, config=cfg.thresholds)
        if 16 in plan.scenario_ids and cols.slice_col:
            slice_report = run_slice_regression_test(
                df[cols.slice_col],
                [float(target)] * len(scores),
                scores,
                config=cfg.thresholds,
            )

    elif 19 in plan.scenario_ids:
        if cols.champion_col is None or cols.challenger_col is None:
            raise ValueError(
                "Unpaired comparison (Scenario 19) requires both champion_col and challenger_col."
            )
        champ_scores = score_model_column(df, cols.champion_col, human_col, drop_na=True)
        chal_scores = score_model_column(df, cols.challenger_col, human_col, drop_na=True)
        unpaired_report = run_unpaired_comparison_test(
            champ_scores,
            chal_scores,
            config=cfg.thresholds,
        )

    primary = overall or unpaired_report
    if primary is None:
        return EvaluationReport(
            plan=plan,
            verdict=GateVerdict.DO_NOT_SHIP,
            reason=(
                "No executable evaluator implemented yet for resolved scenarios: "
                f"{plan.scenario_ids}."
            ),
            unsupported_scenarios=unsupported,
        )

    if 15 in plan.scenario_ids and cols.safeguards:
        safeguard_report = run_safeguard_suite(
            df,
            cols.safeguards,
            default_margin=cfg.thresholds.non_inferiority_margin,
            config=cfg.thresholds,
        )

    final_verdict = primary.verdict
    reason_parts: list[str] = [primary.reason]
    if slice_report is not None and slice_report.verdict is GateVerdict.DO_NOT_SHIP:
        final_verdict = GateVerdict.DO_NOT_SHIP
        reason_parts.append(slice_report.reason)
    if safeguard_report is not None and safeguard_report.verdict is GateVerdict.DO_NOT_SHIP:
        final_verdict = GateVerdict.DO_NOT_SHIP
        reason_parts.append(safeguard_report.reason)

    return EvaluationReport(
        plan=plan,
        overall=overall,
        unpaired=unpaired_report,
        slices=slice_report,
        safeguards=safeguard_report,
        verdict=final_verdict,
        reason=" ".join(reason_parts),
        unsupported_scenarios=unsupported,
    )


def summarize_plan(cfg: EvaluationConfig, *, validate_data: bool = True) -> dict[str, Any]:
    """Load data (if validate_data=True) and return the offered capabilities & scenarios."""
    df = load_dataframe(cfg.source) if validate_data else None
    profile = cfg.to_capability_profile(df)
    plan = resolve_capabilities(profile)
    return {
        "source_uri": cfg.source.uri,
        "rows": len(df) if df is not None else None,
        "topology": plan.topology.value,
        "graders": [g.value for g in plan.graders],
        "scenario_ids": plan.scenario_ids,
        "enabled_checks": plan.enabled_checks,
        "warnings": plan.warnings,
    }
