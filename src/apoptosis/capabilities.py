"""User-declared data availability -> automatic scenario & check resolution."""

from __future__ import annotations

from enum import Enum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class Topology(str, Enum):
    """How models are represented in the user's available data."""

    SINGLE_MODEL = "1-model"
    TWO_MODEL_PAIRED = "2-model-paired"
    TWO_MODEL_UNPAIRED = "2-model-unpaired"
    LABEL_FREE_DRIFT = "label-free-drift"


class GraderType(str, Enum):
    """Available evaluation oracles / annotations in the user's data."""

    NONE = "none"
    SINGLE_HUMAN = "single_human"
    MULTI_HUMAN = "multi_human"
    LLM_JUDGE = "llm_judge"
    LLM_JURY = "llm_jury"
    GROUND_TRUTH_NUMERIC = "ground_truth_numeric"
    GROUND_TRUTH_CENSORED = "ground_truth_censored"
    GROUND_TRUTH_LABELS = "ground_truth_labels"
    DETERMINISTIC_RULES = "deterministic_rules"
    AGENT_TRAJECTORY = "agent_trajectory"
    PRECOMPUTED_SCORES = "precomputed_scores"


class CapabilityProfile(BaseModel):
    """Declares what data and annotations the user has available.

    Based on these flags, `resolve_capabilities()` determines which of the 20
    evaluation scenarios, statistical tests, and guardrails to execute.
    """

    model_config = ConfigDict(extra="forbid")

    # Model availability
    has_champion: bool = Field(default=True, description="Production Champion outputs/scores.")
    has_challenger: bool = Field(default=True, description="Candidate Challenger outputs/scores.")
    paired_items: bool = Field(
        default=True,
        description="True if Champion and Challenger are evaluated on the exact same items.",
    )

    # Available annotations / ground truth
    human_raters: int = Field(
        default=0,
        ge=0,
        description="Number of human annotators per item (0=none, 1=single, >=2=panel).",
    )
    llm_judges: int = Field(
        default=0,
        ge=0,
        description="Number of LLM judges per item (0=none, 1=single judge, >=2=jury).",
    )
    has_position_swapped_judge: bool = Field(
        default=False,
        description="True if LLM judge was run in both (A, B) and (B, A) orderings.",
    )
    has_ground_truth_numeric: bool = Field(
        default=False,
        description="True if actual numeric outcomes (e.g. demand, revenue) are available.",
    )
    has_censored_outcomes: bool = Field(
        default=False,
        description="True if numeric outcomes are subject to right-censoring (e.g. stockouts).",
    )
    has_ground_truth_labels: bool = Field(
        default=False,
        description="True if ground-truth classification/ranking labels are available.",
    )
    has_deterministic_rules: bool = Field(
        default=False,
        description="True if programmatic assertions (JSON, SQL, regex, citations) exist.",
    )
    has_agent_trajectory: bool = Field(
        default=False,
        description="True if multi-step tool calls / trajectory logs are available.",
    )
    has_precomputed_scores: bool = Field(
        default=False,
        description="True if numeric model score columns are evaluated directly.",
    )

    # Cross-cutting data dimensions
    has_slices: bool = Field(
        default=False,
        description="True if subgroup/slice column (e.g. sku_id, cohort) is available.",
    )
    has_secondary_metrics: bool = Field(
        default=False,
        description="True if safeguard metrics (e.g. accuracy, safety) accompany primary target.",
    )
    has_efficiency_metrics: bool = Field(
        default=False,
        description="True if latency, tokens, or dollar cost columns are available.",
    )

    @classmethod
    def from_file(cls, path: str | Path) -> CapabilityProfile:
        """Load a user's declared data capabilities from YAML or JSON."""
        file_path = Path(path)
        if file_path.suffix.lower() in {".yaml", ".yml"}:
            data = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
            return cls.model_validate(data)
        return cls.model_validate_json(file_path.read_text(encoding="utf-8"))


class ResolvedPlan(BaseModel):
    """Execution plan derived from a user's CapabilityProfile."""

    topology: Topology
    graders: list[GraderType]
    scenario_ids: list[int]
    enabled_checks: list[str]
    warnings: list[str] = Field(default_factory=list)


class CapabilityResolver:
    """Resolves topology, graders, scenario IDs (1-20), and checks from a profile."""

    _PAIRED_GROUND_TRUTH_MAP: tuple[tuple[GraderType, int, str], ...] = (
        (GraderType.GROUND_TRUTH_NUMERIC, 11, "asymmetric_forecast_cost"),
        (GraderType.GROUND_TRUTH_CENSORED, 12, "censored_demand_uncensoring"),
        (GraderType.GROUND_TRUTH_LABELS, 13, "classification_fp_fn_cost_and_calibration"),
        (GraderType.DETERMINISTIC_RULES, 14, "deterministic_rule_assertions"),
        (GraderType.AGENT_TRAJECTORY, 18, "agent_trajectory_and_tool_eval"),
    )

    def __init__(self, profile: CapabilityProfile) -> None:
        """Initialize the resolver with a user-declared CapabilityProfile."""
        self.profile = profile

    def _detect_graders(self) -> list[GraderType]:
        """Detect available evaluation oracles from the capability profile."""
        p = self.profile
        graders: list[GraderType] = []
        if p.human_raters == 1:
            graders.append(GraderType.SINGLE_HUMAN)
        elif p.human_raters >= 2:
            graders.append(GraderType.MULTI_HUMAN)

        if p.llm_judges == 1:
            graders.append(GraderType.LLM_JUDGE)
        elif p.llm_judges >= 2:
            graders.append(GraderType.LLM_JURY)

        if p.has_censored_outcomes:
            graders.append(GraderType.GROUND_TRUTH_CENSORED)
        elif p.has_ground_truth_numeric:
            graders.append(GraderType.GROUND_TRUTH_NUMERIC)

        if p.has_ground_truth_labels:
            graders.append(GraderType.GROUND_TRUTH_LABELS)
        if p.has_deterministic_rules:
            graders.append(GraderType.DETERMINISTIC_RULES)
        if p.has_agent_trajectory:
            graders.append(GraderType.AGENT_TRAJECTORY)
        if p.has_precomputed_scores:
            graders.append(GraderType.PRECOMPUTED_SCORES)

        return graders or [GraderType.NONE]

    def _detect_topology(self, graders: list[GraderType]) -> Topology:
        """Determine the model comparison topology from model and grader flags."""
        if self.profile.has_champion and self.profile.has_challenger:
            if graders == [GraderType.NONE]:
                return Topology.LABEL_FREE_DRIFT
            return (
                Topology.TWO_MODEL_PAIRED
                if self.profile.paired_items
                else Topology.TWO_MODEL_UNPAIRED
            )
        return Topology.SINGLE_MODEL

    def _resolve_paired_human_and_judge(
        self,
        graders: list[GraderType],
        scenarios: list[int],
        checks: list[str],
        warnings: list[str],
    ) -> None:
        """Resolve paired human-rater and LLM-judge scenarios (1, 2, 5, 7, 8, 10)."""
        has_h1 = GraderType.SINGLE_HUMAN in graders
        has_hm = GraderType.MULTI_HUMAN in graders
        has_j1 = GraderType.LLM_JUDGE in graders
        has_jm = GraderType.LLM_JURY in graders
        has_precomputed = GraderType.PRECOMPUTED_SCORES in graders

        if has_h1 and not has_j1 and not has_jm:
            scenarios.append(1)
            checks.append("paired_bootstrap_se_ci_pvalue_dz")
        elif has_precomputed and not has_hm and not has_j1 and not has_jm:
            scenarios.append(1)
            checks.append("paired_bootstrap_se_ci_pvalue_dz")
        if has_hm and not has_j1 and not has_jm:
            scenarios.append(2)
            checks.extend([
                "inter_rater_agreement(cohens_kappa, fleiss_kappa, krippendorff_alpha)",
                "paired_bootstrap_se_ci_pvalue_dz",
            ])
        if has_j1:
            if has_h1:
                scenarios.append(7)
                checks.append("judge_vs_single_human_calibration(cohens_kappa)")
            elif has_hm:
                scenarios.append(8)
                checks.append("judge_vs_human_panel_ceiling")
            else:
                scenarios.append(5)
            checks.append("paired_bootstrap_se_ci_pvalue_dz")
            if self.profile.has_position_swapped_judge:
                checks.append("position_swap_bias_check")
            else:
                warnings.append(
                    "LLM judge without position swapping ((A,B)/(B,A)) "
                    "is vulnerable to position bias."
                )
        if has_jm:
            scenarios.append(10)
            checks.extend(["llm_jury_inter_judge_agreement", "paired_bootstrap_se_ci_pvalue_dz"])

    def _resolve_paired_ground_truth_and_rules(
        self,
        graders: list[GraderType],
        scenarios: list[int],
        checks: list[str],
    ) -> None:
        """Resolve paired ground-truth, deterministic-rule, and trajectory scenarios."""
        for grader, scenario_id, check_name in self._PAIRED_GROUND_TRUTH_MAP:
            if grader in graders:
                scenarios.append(scenario_id)
                checks.extend([check_name, "paired_bootstrap_se_ci_pvalue_dz"])

    def _resolve_paired_scenarios(
        self,
        graders: list[GraderType],
        scenarios: list[int],
        checks: list[str],
        warnings: list[str],
    ) -> None:
        """Resolve all two-model paired scenarios."""
        self._resolve_paired_human_and_judge(graders, scenarios, checks, warnings)
        self._resolve_paired_ground_truth_and_rules(graders, scenarios, checks)

    def _resolve_single_model_scenarios(
        self,
        graders: list[GraderType],
        scenarios: list[int],
        checks: list[str],
        warnings: list[str],
    ) -> None:
        """Resolve single-model evaluation scenarios (3, 4, 6, 9, 14, 18)."""
        if graders == [GraderType.NONE]:
            warnings.append("Single model with no annotations/rules cannot be quality-gated.")
            return

        has_h1 = GraderType.SINGLE_HUMAN in graders
        has_hm = GraderType.MULTI_HUMAN in graders
        has_j1 = GraderType.LLM_JUDGE in graders

        if has_h1 and not has_j1:
            scenarios.append(3)
            checks.append("one_sample_bootstrap_vs_target_floor")
        elif GraderType.PRECOMPUTED_SCORES in graders and not has_hm and not has_j1:
            scenarios.append(3)
            checks.append("one_sample_bootstrap_vs_target_floor")
        if has_hm and not has_j1:
            scenarios.append(4)
            checks.extend([
                "inter_rater_reliability_and_rubric_diagnosis",
                "one_sample_bootstrap_vs_target_floor",
            ])
        if has_j1:
            if has_hm:
                scenarios.append(9)
                checks.extend([
                    "judge_vs_panel_consensus_validation",
                    "one_sample_bootstrap_vs_target_floor",
                ])
            else:
                scenarios.append(6)
                checks.append("rubric_judge_one_sample_vs_target_floor")
        if GraderType.DETERMINISTIC_RULES in graders:
            scenarios.append(14)
            checks.extend(["deterministic_rule_assertions", "one_sample_bootstrap_vs_target_floor"])
        if GraderType.AGENT_TRAJECTORY in graders:
            scenarios.append(18)
            checks.extend([
                "agent_trajectory_and_tool_eval",
                "one_sample_bootstrap_vs_target_floor",
            ])

    def _resolve_cross_cutting_modifiers(
        self,
        scenarios: list[int],
        checks: list[str],
    ) -> None:
        """Append cross-cutting scenarios (15, 16, 17) based on profile flags."""
        p = self.profile
        if p.has_secondary_metrics:
            scenarios.append(15)
            checks.append("non_inferiority_safeguard(-delta)")
        if p.has_slices:
            scenarios.append(16)
            checks.append("slice_subgroup_holm_bonferroni")
        if p.has_efficiency_metrics and p.has_champion and p.has_challenger:
            scenarios.append(17)
            checks.append("pareto_quality_vs_efficiency_sla")

    def resolve(self) -> ResolvedPlan:
        """Resolve topology, graders, scenario IDs (1-20), and checks."""
        if not self.profile.has_champion and not self.profile.has_challenger:
            raise ValueError(
                "At least one model (has_champion or has_challenger) must be available for release "
                "gating; use run_human_panel_check() directly to audit human raters without models."
            )

        graders = self._detect_graders()
        topology = self._detect_topology(graders)
        scenarios: list[int] = []
        checks: list[str] = []
        warnings: list[str] = []

        if topology is Topology.LABEL_FREE_DRIFT:
            scenarios.append(20)
            checks.append("distribution_drift(psi, ks, wasserstein)")
        elif topology is Topology.TWO_MODEL_UNPAIRED:
            scenarios.append(19)
            checks.append("unpaired_stratified_bootstrap")
        elif topology is Topology.TWO_MODEL_PAIRED:
            self._resolve_paired_scenarios(graders, scenarios, checks, warnings)
        elif topology is Topology.SINGLE_MODEL:
            self._resolve_single_model_scenarios(graders, scenarios, checks, warnings)

        self._resolve_cross_cutting_modifiers(scenarios, checks)

        return ResolvedPlan(
            topology=topology,
            graders=graders,
            scenario_ids=sorted(set(scenarios)),
            enabled_checks=list(dict.fromkeys(checks)),
            warnings=warnings,
        )


def resolve_capabilities(profile: CapabilityProfile) -> ResolvedPlan:
    """Resolve topology, graders, scenario IDs (1-20), and checks from available data."""
    return CapabilityResolver(profile).resolve()
