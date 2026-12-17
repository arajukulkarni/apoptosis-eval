"""Tests for CapabilityProfile -> 20-scenario resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from apoptosis import (
    CapabilityProfile,
    GraderType,
    Topology,
    resolve_capabilities,
)


@pytest.mark.parametrize(
    ("kwargs", "expected_topology", "expected_scenarios"),
    [
        # 1. Single Human + Champion + Challenger
        ({"human_raters": 1}, Topology.TWO_MODEL_PAIRED, [1]),
        # 2. Multiple Humans + Champion + Challenger
        ({"human_raters": 3}, Topology.TWO_MODEL_PAIRED, [2]),
        # 3. Single Human + 1 Model (Cold Start)
        ({"has_champion": False, "human_raters": 1}, Topology.SINGLE_MODEL, [3]),
        # 4. Multiple Humans + 1 Model (Cold Start)
        ({"has_champion": False, "human_raters": 3}, Topology.SINGLE_MODEL, [4]),
        # 5. LLM-as-a-Judge + Champion + Challenger
        (
            {"llm_judges": 1, "has_position_swapped_judge": True},
            Topology.TWO_MODEL_PAIRED,
            [5],
        ),
        # 6. LLM-as-a-Judge + 1 Model (Cold Start)
        ({"has_champion": False, "llm_judges": 1}, Topology.SINGLE_MODEL, [6]),
        # 7. LLM Judge + Single Human + Champion + Challenger
        (
            {"human_raters": 1, "llm_judges": 1, "has_position_swapped_judge": True},
            Topology.TWO_MODEL_PAIRED,
            [7],
        ),
        # 8. LLM Judge + Multiple Humans + Champion + Challenger
        (
            {"human_raters": 3, "llm_judges": 1, "has_position_swapped_judge": True},
            Topology.TWO_MODEL_PAIRED,
            [8],
        ),
        # 9. LLM Judge + Multiple Humans + 1 Model
        (
            {"has_champion": False, "human_raters": 3, "llm_judges": 1},
            Topology.SINGLE_MODEL,
            [9],
        ),
        # 10. Multi-Judge Ensemble (LLM Jury) + Champion + Challenger
        ({"llm_judges": 3}, Topology.TWO_MODEL_PAIRED, [10]),
        # 11. Actual Outcome vs. Forecast
        ({"has_ground_truth_numeric": True}, Topology.TWO_MODEL_PAIRED, [11]),
        # 12. Actual Outcome Subject to Stockout vs. Forecast
        ({"has_censored_outcomes": True}, Topology.TWO_MODEL_PAIRED, [12]),
        # 13. Actual Labels vs. Classification / Ranking
        ({"has_ground_truth_labels": True}, Topology.TWO_MODEL_PAIRED, [13]),
        # 14. Deterministic Rules + 2 Models
        ({"has_deterministic_rules": True}, Topology.TWO_MODEL_PAIRED, [14]),
        # 15, 16, 17. Cross-cutting modifiers combined with Scenario 1
        (
            {
                "human_raters": 1,
                "has_secondary_metrics": True,
                "has_slices": True,
                "has_efficiency_metrics": True,
            },
            Topology.TWO_MODEL_PAIRED,
            [1, 15, 16, 17],
        ),
        # 18. Agentic / Multi-Step Trajectory Eval
        ({"has_agent_trajectory": True}, Topology.TWO_MODEL_PAIRED, [18]),
        # 19. Unpaired / Shadow Traffic Comparison
        ({"paired_items": False, "human_raters": 1}, Topology.TWO_MODEL_UNPAIRED, [19]),
        # 20. Label-Free Distribution Drift Check
        ({}, Topology.LABEL_FREE_DRIFT, [20]),
    ],
)
def test_resolve_all_20_scenarios(
    kwargs: dict[str, object],
    expected_topology: Topology,
    expected_scenarios: list[int],
) -> None:
    profile = CapabilityProfile(**kwargs)  # type: ignore[arg-type]
    plan = resolve_capabilities(profile)
    assert plan.topology is expected_topology
    assert plan.scenario_ids == expected_scenarios
    assert len(plan.enabled_checks) >= 1


def test_llm_judge_without_position_swap_warns() -> None:
    plan = resolve_capabilities(CapabilityProfile(llm_judges=1, has_position_swapped_judge=False))
    assert any("position bias" in w for w in plan.warnings)


def test_single_model_without_graders_warns() -> None:
    plan = resolve_capabilities(CapabilityProfile(has_champion=False))
    assert plan.graders == [GraderType.NONE]
    assert plan.warnings


def test_no_models_raises() -> None:
    with pytest.raises(ValueError, match="At least one model"):
        resolve_capabilities(CapabilityProfile(has_champion=False, has_challenger=False))


def test_load_capability_config_yaml(tmp_path: Path) -> None:
    cfg_path = tmp_path / "capability_config.yaml"
    cfg_path.write_text(
        "has_champion: true\nhas_challenger: true\nhuman_raters: 2\nhas_slices: true\n",
        encoding="utf-8",
    )
    profile = CapabilityProfile.from_file(cfg_path)
    plan = resolve_capabilities(profile)
    assert plan.scenario_ids == [2, 16]
