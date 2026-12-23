"""Config-driven evaluation orchestrator composing checks from apoptosis.checks."""

from __future__ import annotations

from typing import Any

import pandas as pd  # type: ignore[import-untyped]
from pydantic import BaseModel, Field

from apoptosis.capabilities import ResolvedPlan, Topology, resolve_capabilities
from apoptosis.checks.human_panel import HumanPanelReport, run_human_panel_check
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
    human_panel: HumanPanelReport | None = None
    overall: ComparisonResult | None = None
    unpaired: UnpairedComparisonResult | None = None
    slices: SliceReport | None = None
    safeguards: NonInferiorityReport | None = None
    verdict: GateVerdict
    reason: str
    unsupported_scenarios: list[int]
    warnings: list[str] = Field(default_factory=list)


class EvaluationRunner:
    """Config-driven orchestrator that loads data, resolves scenarios, and runs checks."""

    _SUPPORTED_SCENARIOS = frozenset({1, 2, 3, 4, 14, 15, 16, 19})

    def __init__(self, cfg: EvaluationConfig, *, data: Any = None) -> None:
        """Initialize the runner with an EvaluationConfig and optional in-memory DataFrame."""
        self.cfg = cfg
        self.data = data

    @staticmethod
    def _coerce_dataframe(data: Any, cfg: EvaluationConfig) -> pd.DataFrame:
        """Convert a pandas or Spark-like DataFrame into a pandas DataFrame."""
        if isinstance(data, pd.DataFrame):
            return data
        if hasattr(data, "toPandas") and callable(data.toPandas):
            selected = data
            if hasattr(data, "select") and callable(data.select) and hasattr(data, "columns"):
                available = set(data.columns)
                needed = [c for c in cfg.declared_columns() if c in available]
                if needed:
                    selected = data.select(*needed)
            pdf = selected.toPandas()
            if not isinstance(pdf, pd.DataFrame):
                raise TypeError("data.toPandas() must return a pandas.DataFrame.")
            return pdf
        raise TypeError(
            "data must be a pandas.DataFrame or an object with .toPandas() "
            "(such as a PySpark DataFrame)."
        )

    def _load_and_plan(
        self, *, validate_data: bool = True
    ) -> tuple[pd.DataFrame | None, ResolvedPlan]:
        """Load or coerce the dataset (if validate_data) and resolve the capability plan."""
        df: pd.DataFrame | None = None
        if validate_data:
            if self.data is not None:
                df = self._coerce_dataframe(self.data, self.cfg)
            elif self.cfg.source is not None:
                df = load_dataframe(self.cfg.source)
            else:
                raise ValueError(
                    "EvaluationConfig.data.source is required when no data DataFrame is passed."
                )
        profile = self.cfg.to_capability_profile(df)
        plan = resolve_capabilities(profile)
        return df, plan

    def _evaluate_human_panel(
        self,
        df: pd.DataFrame,
        plan: ResolvedPlan,
    ) -> tuple[HumanPanelReport | None, str | pd.Series | None]:
        """Run multi-human panel check if applicable and return (report, human_ref)."""
        cols = self.cfg.columns
        if 2 in plan.scenario_ids or 4 in plan.scenario_ids:
            report = run_human_panel_check(
                df[cols.human_annotation_cols],
                min_rater_agreement=self.cfg.thresholds.min_rater_agreement,
            )
            return report, pd.Series(report.consensus, index=df.index)
        human_ref = cols.human_annotation_cols[0] if cols.human_annotation_cols else None
        return None, human_ref

    def _evaluate_slices(
        self,
        df: pd.DataFrame,
        plan: ResolvedPlan,
        champ_scores: Any,
        chal_scores: Any,
    ) -> SliceReport | None:
        """Run Holm-Bonferroni slice regression check when Scenario 16 is active."""
        slice_col = self.cfg.columns.slice_col
        if 16 in plan.scenario_ids and slice_col:
            return run_slice_regression_test(
                df[slice_col],
                champ_scores,
                chal_scores,
                config=self.cfg.thresholds,
                margin=self.cfg.thresholds.non_inferiority_margin,
            )
        return None

    @staticmethod
    def _identical_scores_warning(
        scores_a: list[float],
        scores_b: list[float] | None = None,
    ) -> list[str]:
        """Warn when all scored values are identical across arrays."""
        unique = set(scores_a) if scores_b is None else (set(scores_a) | set(scores_b))
        if len(unique) <= 1:
            return [
                "All scored values are identical (zero variance); "
                "verify column types and label formatting."
            ]
        return []

    def _evaluate_paired(
        self,
        df: pd.DataFrame,
        plan: ResolvedPlan,
        human_ref: str | pd.Series | None,
    ) -> tuple[ComparisonResult, SliceReport | None]:
        """Evaluate two-model paired comparison and optional slice regressions."""
        cols = self.cfg.columns
        if cols.champion_col and cols.challenger_col:
            champ_scores = score_model_column(df, cols.champion_col, human_ref)
            chal_scores = score_model_column(df, cols.challenger_col, human_ref)
        elif human_ref is not None:
            ref_series = df[human_ref] if isinstance(human_ref, str) else human_ref
            champ_scores, chal_scores = score_pairwise_human(ref_series)
        else:
            raise ValueError("Cannot score paired comparison without model or human columns.")

        overall = run_paired_comparison_test(
            champ_scores, chal_scores, config=self.cfg.thresholds
        )
        overall.warnings.extend(self._identical_scores_warning(champ_scores, chal_scores))
        slices = self._evaluate_slices(df, plan, champ_scores, chal_scores)
        return overall, slices

    def _evaluate_single_model(
        self,
        df: pd.DataFrame,
        plan: ResolvedPlan,
        human_ref: str | pd.Series | None,
    ) -> tuple[ComparisonResult, SliceReport | None]:
        """Evaluate single-model cold-start check against target_floor and optional slices."""
        cols = self.cfg.columns
        model_col = cols.challenger_col or cols.champion_col
        if model_col is None:
            raise ValueError("1-model evaluation requires champion_col or challenger_col.")
        target = self.cfg.thresholds.target_floor
        if target is None:
            raise ValueError(
                "1-model cold-start evaluation requires 'thresholds.target_floor'."
            )

        scores = score_model_column(df, model_col, human_ref)
        overall = run_cold_start_test(scores, target_floor=target, config=self.cfg.thresholds)
        overall.warnings.extend(self._identical_scores_warning(scores))
        slices = self._evaluate_slices(df, plan, [float(target)] * len(scores), scores)
        return overall, slices

    def _evaluate_unpaired(
        self,
        df: pd.DataFrame,
        human_ref: str | pd.Series | None,
    ) -> UnpairedComparisonResult:
        """Evaluate unpaired two-model comparison (Scenario 19)."""
        cols = self.cfg.columns
        if cols.champion_col is None or cols.challenger_col is None:
            raise ValueError(
                "Unpaired comparison (Scenario 19) requires both champion_col and challenger_col."
            )
        champ_scores = score_model_column(df, cols.champion_col, human_ref, drop_na=True)
        chal_scores = score_model_column(df, cols.challenger_col, human_ref, drop_na=True)
        result = run_unpaired_comparison_test(
            champ_scores,
            chal_scores,
            config=self.cfg.thresholds,
        )
        result.warnings.extend(self._identical_scores_warning(champ_scores, chal_scores))
        return result

    def _evaluate_safeguards(
        self,
        df: pd.DataFrame,
        plan: ResolvedPlan,
    ) -> NonInferiorityReport | None:
        """Evaluate non-inferiority safeguards when Scenario 15 is active."""
        safeguards = self.cfg.columns.safeguards
        if 15 in plan.scenario_ids and safeguards:
            return run_safeguard_suite(
                df,
                safeguards,
                default_margin=self.cfg.thresholds.non_inferiority_margin,
                config=self.cfg.thresholds,
            )
        return None

    @staticmethod
    def _combine_verdicts(
        *,
        human_panel: HumanPanelReport | None,
        primary: ComparisonResult | UnpairedComparisonResult,
        slices: SliceReport | None,
        safeguards: NonInferiorityReport | None,
    ) -> tuple[GateVerdict, str]:
        """Combine gate verdicts with strict precedence: DO_NOT_SHIP > INCONCLUSIVE > SHIP."""
        checks = [c for c in (human_panel, primary, slices, safeguards) if c is not None]
        verdicts = [c.verdict for c in checks]
        if GateVerdict.DO_NOT_SHIP in verdicts:
            final_verdict = GateVerdict.DO_NOT_SHIP
        elif GateVerdict.INCONCLUSIVE in verdicts:
            final_verdict = GateVerdict.INCONCLUSIVE
        else:
            final_verdict = GateVerdict.SHIP

        reason_parts: list[str] = []
        if human_panel is not None and human_panel.verdict is not GateVerdict.SHIP:
            reason_parts.append(human_panel.reason)
        reason_parts.append(primary.reason)
        if slices is not None and slices.verdict is not GateVerdict.SHIP:
            reason_parts.append(slices.reason)
        if safeguards is not None and safeguards.verdict is not GateVerdict.SHIP:
            reason_parts.append(safeguards.reason)
        return final_verdict, " ".join(reason_parts)

    def summarize_plan(self, *, validate_data: bool = True) -> dict[str, Any]:
        """Load data (if validate_data=True) and return the offered capabilities & scenarios."""
        df, plan = self._load_and_plan(validate_data=validate_data)
        return {
            "source_uri": self.cfg.source.uri if self.cfg.source is not None else "<in-memory>",
            "rows": len(df) if df is not None else None,
            "topology": plan.topology.value,
            "graders": [g.value for g in plan.graders],
            "scenario_ids": plan.scenario_ids,
            "enabled_checks": plan.enabled_checks,
            "warnings": plan.warnings,
        }

    def run(self) -> EvaluationReport:
        """Load data, resolve capabilities, run all checks, and return an EvaluationReport."""
        df, plan = self._load_and_plan(validate_data=True)
        assert df is not None
        unsupported = [sid for sid in plan.scenario_ids if sid not in self._SUPPORTED_SCENARIOS]
        if unsupported:
            raise NotImplementedError(
                f"Scenario(s) {unsupported} are not implemented yet. "
                "Run 'apoptosis plan' to inspect supported scenarios."
            )
        human_panel_report, human_ref = self._evaluate_human_panel(df, plan)

        overall: ComparisonResult | None = None
        unpaired_report: UnpairedComparisonResult | None = None
        slice_report: SliceReport | None = None

        if plan.topology is Topology.TWO_MODEL_PAIRED and (
            1 in plan.scenario_ids or 2 in plan.scenario_ids or 14 in plan.scenario_ids
        ):
            overall, slice_report = self._evaluate_paired(df, plan, human_ref)
        elif plan.topology is Topology.SINGLE_MODEL and (
            3 in plan.scenario_ids or 4 in plan.scenario_ids or 14 in plan.scenario_ids
        ):
            overall, slice_report = self._evaluate_single_model(df, plan, human_ref)
        elif 19 in plan.scenario_ids:
            unpaired_report = self._evaluate_unpaired(df, human_ref)

        primary = overall or unpaired_report
        if primary is None:
            raise NotImplementedError(
                f"Scenario(s) {unsupported or plan.scenario_ids} are not implemented yet. "
                "Run 'apoptosis plan' to inspect supported scenarios."
            )

        safeguard_report = self._evaluate_safeguards(df, plan)
        final_verdict, reason = self._combine_verdicts(
            human_panel=human_panel_report,
            primary=primary,
            slices=slice_report,
            safeguards=safeguard_report,
        )
        warnings: list[str] = [
            *plan.warnings,
            *primary.warnings,
            *(slice_report.warnings if slice_report is not None else []),
        ]
        return EvaluationReport(
            plan=plan,
            human_panel=human_panel_report,
            overall=overall,
            unpaired=unpaired_report,
            slices=slice_report,
            safeguards=safeguard_report,
            verdict=final_verdict,
            reason=reason,
            unsupported_scenarios=unsupported,
            warnings=warnings,
        )


def evaluate(cfg: EvaluationConfig, data: Any = None) -> EvaluationReport:
    """Run configured release-gate checks on an in-memory DataFrame or cfg.source.

    Supports both ``pandas.DataFrame`` and Spark DataFrames (projecting only
    declared columns before calling ``.toPandas()``). Falls back to loading
    ``cfg.source`` when ``data`` is ``None``.
    """
    return EvaluationRunner(cfg, data=data).run()


def evaluate_from_config(cfg: EvaluationConfig, *, data: Any = None) -> EvaluationReport:
    """Load data from cfg.source (or use data), resolve capabilities, and run configured tests.

    Multi-human configurations require at least one model: Scenario 2 gates 2 models
    (Champion + Challenger) with 2+ human raters, while Scenario 4 gates 1 model
    (no Champion needed) against ``thresholds.target_floor`` with 2+ human raters.
    For 0-model human-only audits without release gating, call
    ``apoptosis.checks.human_panel.run_human_panel_check()`` directly.
    """
    return EvaluationRunner(cfg, data=data).run()


def summarize_plan(cfg: EvaluationConfig, *, validate_data: bool = True) -> dict[str, Any]:
    """Load data (if validate_data=True) and return the offered capabilities & scenarios."""
    return EvaluationRunner(cfg).summarize_plan(validate_data=validate_data)
