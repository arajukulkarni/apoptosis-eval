"""Tests for data loaders, EvaluationConfig, Holm-Bonferroni slices, and plan/evaluate CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from apoptosis import (
    ColumnMapping,
    DataSourceConfig,
    EvaluationConfig,
    GateVerdict,
    SafeguardConfig,
    ThresholdSettings,
    evaluate_from_config,
    evaluate_slices,
    holm_bonferroni,
    load_dataframe,
    summarize_plan,
)
from apoptosis.cli import main


def test_holm_bonferroni_matches_worked_example() -> None:
    adj, rejected = holm_bonferroni([0.0005, 0.2359, 0.0005], alpha=0.05)
    assert rejected == [True, False, True]
    assert adj[0] == pytest.approx(0.0015)
    assert adj[2] == pytest.approx(0.0015)
    assert adj[1] == pytest.approx(0.2359)


def test_holm_bonferroni_rejects_invalid_p() -> None:
    with pytest.raises(ValueError, match="Invalid p-value"):
        holm_bonferroni([0.1, float("nan")])


def test_evaluate_slices_catches_cannibalization() -> None:
    df = load_dataframe("data/sample_scores.csv")
    report = evaluate_slices(
        df["segment"],
        df["champion_output"],
        df["challenger_output"],
    )
    assert report.verdict is GateVerdict.DO_NOT_SHIP
    assert report.regressed_slices == ["segment_c"]


def test_evaluate_from_config_single_model_cold_start(tmp_path: Path) -> None:
    csv_path = tmp_path / "cold_start.csv"
    rows = ["challenger_output,human_annotation"] + ["yes,yes"] * 19 + ["no,yes"]
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    cfg = EvaluationConfig(
        source=DataSourceConfig(uri=str(csv_path)),
        columns=ColumnMapping(
            challenger_col="challenger_output",
            human_annotation_cols=["human_annotation"],
        ),
        thresholds=ThresholdSettings(target_floor=0.75),
    )
    report = evaluate_from_config(cfg)
    assert report.plan.scenario_ids == [3]
    assert report.verdict is GateVerdict.SHIP


def test_evaluate_from_config_with_slices(tmp_path: Path) -> None:
    cfg_path = tmp_path / "eval_slices.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "source:",
                "  uri: data/sample_scores.csv",
                "columns:",
                "  champion_col: champion_output",
                "  challenger_col: challenger_output",
                "  slice_col: segment",
                "  human_annotation_cols: [champion_output]",  # numeric scores + slice check
                "thresholds:",
                "  alpha: 0.05",
            ]
        ),
        encoding="utf-8",
    )
    cfg = EvaluationConfig.from_file(cfg_path)
    plan_summary = summarize_plan(cfg)
    assert plan_summary["scenario_ids"] == [1, 16]

    report = evaluate_from_config(cfg)
    assert report.verdict is GateVerdict.DO_NOT_SHIP
    assert report.slices is not None
    assert report.slices.regressed_slices == ["segment_c"]


def test_mlflow_and_opik_uri_handling() -> None:
    with pytest.raises((ImportError, ValueError)):
        load_dataframe("mlflow://run-123")
    with pytest.raises((ImportError, ValueError)):
        load_dataframe("opik://my-dataset")
    with pytest.raises(ValueError, match="Unsupported source URI scheme"):
        load_dataframe("s3://bucket/file.csv")


def test_cli_plan_and_evaluate_with_evaluation_config() -> None:
    runner = CliRunner()
    plan_res = runner.invoke(main, ["plan", "--config", "evaluation_config.yaml", "--json"])
    assert plan_res.exit_code == 0
    plan_payload = json.loads(plan_res.output)
    assert plan_payload["scenario_ids"] == [1]

    eval_res = runner.invoke(main, ["evaluate", "--config", "evaluation_config.yaml"])
    assert eval_res.exit_code == 0
    assert "Final Verdict: SHIP" in eval_res.output

    compare_res = runner.invoke(
        main,
        ["compare", "--input", "data/sample_eval.csv", "--config", "evaluation_config.yaml"],
    )
    assert compare_res.exit_code == 0
    assert "Metric:           exact_match" in compare_res.output
    assert "Verdict:          SHIP" in compare_res.output


def test_unified_data_and_hyperparameters_config_layout(tmp_path: Path) -> None:
    cfg_path = tmp_path / "unified_eval.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "data:",
                "  source:",
                "    uri: data/sample_eval.csv",
                "  columns:",
                "    champion_col: champion_output",
                "    challenger_col: challenger_output",
                "    human_annotation_cols: [human_annotation]",
                "hyperparameters:",
                "  metric_name: exact_match",
                "  alpha: 0.05",
                "  min_mean_diff: 0.01",
                "  min_effect_size: 0.2",
                "  n_bootstrap: 500",
                "  seed: 42",
            ]
        ),
        encoding="utf-8",
    )

    runner = CliRunner()
    plan_res = runner.invoke(main, ["plan", "--config", str(cfg_path), "--json"])
    assert plan_res.exit_code == 0
    assert json.loads(plan_res.output)["scenario_ids"] == [1]

    eval_res = runner.invoke(main, ["evaluate", "--config", str(cfg_path)])
    assert eval_res.exit_code == 0
    assert "Final Verdict: SHIP" in eval_res.output

    compare_res = runner.invoke(
        main,
        ["compare", "--input", "data/sample_eval.csv", "--config", str(cfg_path)],
    )
    assert compare_res.exit_code == 0
    assert "Metric:           exact_match" in compare_res.output
    assert "Verdict:          SHIP" in compare_res.output


def test_score_pairwise_human_reuses_shared_helper() -> None:
    import pandas as pd

    from apoptosis.evaluation.scoring import score_pairwise_human

    champ, chal = score_pairwise_human(pd.Series(["challenger", "champion", "tie"]))
    assert champ == [0.0, 1.0, 0.5]
    assert chal == [1.0, 0.0, 0.5]
    with pytest.raises(ValueError, match="Invalid pairwise preference"):
        score_pairwise_human(pd.Series(["invalid"]))


def test_cold_start_with_slices_runs_scenario_16(tmp_path: Path) -> None:
    import pandas as pd

    csv_path = tmp_path / "cold_start_slices.csv"
    df = pd.DataFrame(
        {
            "challenger": [0.9, 0.9, 0.9, 0.9, 0.9, 0.4, 0.4, 0.4, 0.4, 0.4],
            "human_annotation": [1.0] * 10,
            "slice": ["good"] * 5 + ["bad"] * 5,
        }
    )
    df.to_csv(csv_path, index=False)

    cfg = EvaluationConfig(
        source=DataSourceConfig(uri=str(csv_path)),
        columns=ColumnMapping(
            challenger_col="challenger",
            human_annotation_cols=["human_annotation"],
            slice_col="slice",
        ),
        thresholds=ThresholdSettings(target_floor=0.7, alpha=0.05, n_bootstrap=200, seed=42),
    )
    report = evaluate_from_config(cfg)
    assert 3 in report.plan.scenario_ids
    assert 16 in report.plan.scenario_ids
    assert report.slices is not None
    assert report.slices.regressed_slices == ["bad"]
    assert report.verdict is GateVerdict.DO_NOT_SHIP


def test_sample_datasets_evaluate_from_config() -> None:
    # 1. Scenario 3 (cold start) and Scenario 3 + 16 (cold start + cohort slices)
    cold_cfg = EvaluationConfig(
        source=DataSourceConfig(uri="data/sample_cold_start.csv"),
        columns=ColumnMapping(
            challenger_col="challenger_output",
            human_annotation_cols=["human_annotation"],
        ),
        thresholds=ThresholdSettings(target_floor=0.50, alpha=0.05, n_bootstrap=200, seed=42),
    )
    cold_report = evaluate_from_config(cold_cfg)
    assert cold_report.plan.scenario_ids == [3]
    assert cold_report.verdict is GateVerdict.SHIP

    cold_slice_cfg = EvaluationConfig(
        source=DataSourceConfig(uri="data/sample_cold_start.csv"),
        columns=ColumnMapping(
            challenger_col="challenger_output",
            human_annotation_cols=["human_annotation"],
            slice_col="cohort",
        ),
        thresholds=ThresholdSettings(target_floor=0.50, alpha=0.05, n_bootstrap=200, seed=42),
    )
    cold_slice_report = evaluate_from_config(cold_slice_cfg)
    assert cold_slice_report.plan.scenario_ids == [3, 16]
    assert cold_slice_report.slices is not None
    assert cold_slice_report.slices.regressed_slices == ["new_store"]
    assert cold_slice_report.verdict is GateVerdict.DO_NOT_SHIP

    # 2. Scenario 14 (deterministic rule/label assertions in .json)
    rules_cfg = EvaluationConfig(
        source=DataSourceConfig(uri="data/sample_rules.json"),
        columns=ColumnMapping(
            champion_col="champion_output",
            challenger_col="challenger_output",
            human_annotation_cols=["human_annotation"],
            rule_cols=["rule_pass"],
        ),
        thresholds=ThresholdSettings(alpha=0.05, n_bootstrap=200, seed=42),
    )
    rules_report = evaluate_from_config(rules_cfg)
    assert 14 in rules_report.plan.scenario_ids
    assert rules_report.verdict is GateVerdict.SHIP

    # 3. Scenario 1 + 16 with higher_is_better=False (latency ms)
    latency_cfg = EvaluationConfig(
        source=DataSourceConfig(uri="data/sample_latency_slices.csv"),
        columns=ColumnMapping(
            champion_col="champion_output",
            challenger_col="challenger_output",
            human_annotation_cols=["champion_output"],
            slice_col="region",
        ),
        thresholds=ThresholdSettings(
            metric_name="latency_ms",
            higher_is_better=False,
            alpha=0.05,
            n_bootstrap=200,
            seed=42,
        ),
    )
    latency_report = evaluate_from_config(latency_cfg)
    assert latency_report.plan.scenario_ids == [1, 16]
    assert latency_report.slices is not None
    assert latency_report.slices.regressed_slices == ["apac"]
    assert latency_report.verdict is GateVerdict.DO_NOT_SHIP


def test_evaluate_from_config_scenario_15_pass_and_blocked(tmp_path: Path) -> None:
    # 1. Scenario 1 + 15 pass on sample_safeguards.csv (safety safeguard passes)
    pass_cfg = EvaluationConfig(
        source=DataSourceConfig(uri="data/sample_safeguards.csv"),
        columns=ColumnMapping(
            champion_col="champion_output",
            challenger_col="challenger_output",
            human_annotation_cols=["human_annotation"],
            safeguards=[
                SafeguardConfig(
                    name="safety",
                    champion_col="champion_safety",
                    challenger_col="challenger_safety",
                    higher_is_better=True,
                ),
            ],
        ),
        thresholds=ThresholdSettings(
            non_inferiority_margin=0.05,
            alpha=0.05,
            n_bootstrap=300,
            seed=42,
        ),
    )
    pass_report = evaluate_from_config(pass_cfg)
    assert pass_report.plan.scenario_ids == [1, 15]
    assert pass_report.unsupported_scenarios == []
    assert pass_report.overall is not None
    assert pass_report.overall.verdict is GateVerdict.SHIP
    assert pass_report.safeguards is not None
    assert pass_report.safeguards.verdict is GateVerdict.SHIP
    assert pass_report.verdict is GateVerdict.SHIP

    # 2. Scenario 1 + 15 blocked when hallucination (higher_is_better=False) regresses
    blocked_yaml = tmp_path / "safeguards_blocked.yaml"
    blocked_yaml.write_text(
        "\n".join(
            [
                "data:",
                "  source:",
                "    uri: data/sample_safeguards.csv",
                "  columns:",
                "    champion_col: champion_output",
                "    challenger_col: challenger_output",
                "    human_annotation_cols: [human_annotation]",
                "    safeguards:",
                "      - name: safety",
                "        champion_col: champion_safety",
                "        challenger_col: challenger_safety",
                "        higher_is_better: true",
                "      - name: hallucination",
                "        champion_col: champion_hallucination",
                "        challenger_col: challenger_hallucination",
                "        higher_is_better: false",
                "        margin: 0.05",
                "hyperparameters:",
                "  alpha: 0.05",
                "  n_bootstrap: 300",
                "  seed: 42",
            ]
        ),
        encoding="utf-8",
    )
    blocked_cfg = EvaluationConfig.from_file(blocked_yaml)
    blocked_report = evaluate_from_config(blocked_cfg)
    assert blocked_report.plan.scenario_ids == [1, 15]
    assert blocked_report.overall is not None
    assert blocked_report.overall.verdict is GateVerdict.SHIP
    assert blocked_report.safeguards is not None
    assert blocked_report.safeguards.verdict is GateVerdict.DO_NOT_SHIP
    assert blocked_report.safeguards.failed_safeguards == ["hallucination"]
    assert blocked_report.verdict is GateVerdict.DO_NOT_SHIP

    # 3. CLI evaluate prints Safeguards line and exits 1 when blocked
    runner = CliRunner()
    cli_res = runner.invoke(main, ["evaluate", "--config", str(blocked_yaml)])
    assert cli_res.exit_code == 1
    assert "Safeguards:" in cli_res.output
    assert "Final Verdict: DO NOT SHIP" in cli_res.output


def test_config_validates_missing_safeguard_columns() -> None:
    cfg = EvaluationConfig(
        source=DataSourceConfig(uri="data/sample_safeguards.csv"),
        columns=ColumnMapping(
            champion_col="champion_output",
            challenger_col="challenger_output",
            human_annotation_cols=["human_annotation"],
            safeguards=[
                SafeguardConfig(
                    name="missing_metric",
                    champion_col="nonexistent_champ",
                    challenger_col="nonexistent_chal",
                )
            ],
        ),
    )
    with pytest.raises(ValueError, match="nonexistent_champ"):
        evaluate_from_config(cfg)


def test_cli_evaluate_short_and_long_verbosity_flags(tmp_path: Path) -> None:
    runner = CliRunner()

    # 1. --short text on evaluation_config.yaml (Scenario 1)
    short_res = runner.invoke(main, ["evaluate", "--config", "evaluation_config.yaml", "--short"])
    assert short_res.exit_code == 0
    assert "Verdict:    SHIP" in short_res.output
    assert "Scenarios:  [1]" in short_res.output
    assert "Primary:    SHIP (mean_diff=" in short_res.output
    assert "Topology:" not in short_res.output
    assert "Standard error:" not in short_res.output

    # 2. --short --json on evaluation_config.yaml
    short_json_res = runner.invoke(
        main, ["evaluate", "--config", "evaluation_config.yaml", "--short", "--json"]
    )
    assert short_json_res.exit_code == 0
    short_payload = json.loads(short_json_res.output)
    assert set(short_payload.keys()) == {"verdict", "reason", "scenario_ids", "primary", "warnings"}
    assert "mde" in short_payload["primary"]
    assert short_payload["verdict"] == "SHIP"
    assert short_payload["scenario_ids"] == [1]
    assert set(short_payload["primary"].keys()) == {
        "verdict",
        "mean_diff",
        "p_value",
        "cohens_dz",
        "mde",
    }

    # 3. --long text and --long --json match full detailed output
    long_res = runner.invoke(main, ["evaluate", "--config", "evaluation_config.yaml", "--long"])
    assert long_res.exit_code == 0
    assert "Topology:" in long_res.output
    assert "Final Verdict: SHIP" in long_res.output

    long_json_res = runner.invoke(
        main, ["evaluate", "--config", "evaluation_config.yaml", "--long", "--json"]
    )
    assert long_json_res.exit_code == 0
    long_payload = json.loads(long_json_res.output)
    assert "plan" in long_payload
    assert "overall" in long_payload
    assert "standard_error" in long_payload["overall"]

    # 4. --short and --long together raise UsageError
    conflict_res = runner.invoke(
        main, ["evaluate", "--config", "evaluation_config.yaml", "--short", "--long"]
    )
    assert conflict_res.exit_code != 0
    assert "mutually exclusive" in conflict_res.output

    # 5. --short text and --short --json with slices and safeguards
    combo_yaml = tmp_path / "combo_eval.yaml"
    combo_yaml.write_text(
        "\n".join(
            [
                "data:",
                "  source:",
                "    uri: data/sample_safeguards.csv",
                "  columns:",
                "    champion_col: champion_output",
                "    challenger_col: challenger_output",
                "    human_annotation_cols: [human_annotation]",
                "    safeguards:",
                "      - name: hallucination",
                "        champion_col: champion_hallucination",
                "        challenger_col: challenger_hallucination",
                "        higher_is_better: false",
                "        margin: 0.05",
                "hyperparameters:",
                "  alpha: 0.05",
                "  n_bootstrap: 300",
                "  seed: 42",
            ]
        ),
        encoding="utf-8",
    )
    sg_short = runner.invoke(main, ["evaluate", "--config", str(combo_yaml), "--short"])
    assert sg_short.exit_code == 1
    assert "Verdict:    DO NOT SHIP" in sg_short.output
    assert "Safeguards: DO NOT SHIP (failed=['hallucination'])" in sg_short.output

    sg_short_json = runner.invoke(
        main, ["evaluate", "--config", str(combo_yaml), "--short", "--json"]
    )
    assert sg_short_json.exit_code == 1
    sg_payload = json.loads(sg_short_json.output)
    assert sg_payload["safeguards"] == {
        "verdict": "DO NOT SHIP",
        "failed_safeguards": ["hallucination"],
        "inconclusive_safeguards": [],
    }

    slice_yaml = tmp_path / "slice_eval.yaml"
    slice_yaml.write_text(
        "\n".join(
            [
                "source:",
                "  uri: data/sample_scores.csv",
                "columns:",
                "  champion_col: champion_output",
                "  challenger_col: challenger_output",
                "  slice_col: segment",
                "  human_annotation_cols: [champion_output]",
                "thresholds:",
                "  alpha: 0.05",
            ]
        ),
        encoding="utf-8",
    )
    sl_short = runner.invoke(main, ["evaluate", "--config", str(slice_yaml), "--short"])
    assert sl_short.exit_code == 1
    assert "Slices:     DO NOT SHIP (regressed=['segment_c'])" in sl_short.output

    sl_short_json = runner.invoke(
        main, ["evaluate", "--config", str(slice_yaml), "--short", "--json"]
    )
    assert sl_short_json.exit_code == 1
    sl_payload = json.loads(sl_short_json.output)
    assert sl_payload["slices"]["verdict"] == "DO NOT SHIP"
    assert sl_payload["slices"]["regressed_slices"] == ["segment_c"]
    assert "inconclusive_slices" in sl_payload["slices"]
    assert "slice_details" in sl_payload["slices"]
    assert all("mde" in item for item in sl_payload["slices"]["slice_details"])


def test_evaluate_scenario_19_unpaired_sample_dataset(tmp_path: Path) -> None:
    cfg_path = tmp_path / "unpaired_eval.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "data:",
                "  source:",
                "    uri: data/sample_unpaired.csv",
                "  columns:",
                "    champion_col: champion_output",
                "    challenger_col: challenger_output",
                "    paired_items: false",
                "    human_annotation_cols: [champion_output]",
                "hyperparameters:",
                "  metric_name: shadow_score",
                "  alpha: 0.05",
                "  n_bootstrap: 400",
                "  seed: 42",
            ]
        ),
        encoding="utf-8",
    )
    cfg = EvaluationConfig.from_file(cfg_path)
    report = evaluate_from_config(cfg)

    assert report.plan.scenario_ids == [19]
    assert report.unsupported_scenarios == []
    assert report.overall is None
    assert report.unpaired is not None
    assert report.unpaired.n_champion == 25
    assert report.unpaired.n_challenger == 35
    assert report.unpaired.verdict is GateVerdict.SHIP
    assert report.verdict is GateVerdict.SHIP

    runner = CliRunner()
    res_long = runner.invoke(main, ["evaluate", "--config", str(cfg_path)])
    assert res_long.exit_code == 0
    assert "champion=25, challenger=35" in res_long.output
    assert "Final Verdict: SHIP" in res_long.output

    res_short = runner.invoke(main, ["evaluate", "--config", str(cfg_path), "--short"])
    assert res_short.exit_code == 0
    assert "Unpaired:   SHIP (n=25/35" in res_short.output

    res_short_json = runner.invoke(
        main, ["evaluate", "--config", str(cfg_path), "--short", "--json"]
    )
    assert res_short_json.exit_code == 0
    short_payload = json.loads(res_short_json.output)
    assert short_payload["verdict"] == "SHIP"
    assert short_payload["unpaired"]["n_champion"] == 25
    assert short_payload["unpaired"]["n_challenger"] == 35

    res_long_json = runner.invoke(main, ["evaluate", "--config", str(cfg_path), "--json"])
    assert res_long_json.exit_code == 0
    long_payload = json.loads(res_long_json.output)
    assert long_payload["unpaired"]["metric_name"] == "shadow_score"
    assert long_payload["unpaired"]["n_champion"] == 25
    assert long_payload["unpaired"]["n_challenger"] == 35


def test_evaluate_scenario_19_non_numeric_and_safeguard_override(tmp_path: Path) -> None:
    csv_path = tmp_path / "unpaired_text.csv"
    rows = [
        "champion_output,challenger_output,human_annotation,champ_err,chal_err",
        "no,yes,yes,0.04,0.20",
        "no,yes,yes,0.05,0.22",
        "no,yes,yes,0.04,0.19",
        "no,yes,yes,0.05,0.21",
        "no,yes,yes,0.04,0.20",
        "no,yes,yes,0.05,0.22",
        ",yes,yes,0.04,0.21",
        ",yes,yes,0.05,0.19",
        ",yes,yes,0.04,0.20",
        ",yes,yes,0.05,0.21",
    ]
    csv_path.write_text("\n".join(rows), encoding="utf-8")

    cfg_path = tmp_path / "unpaired_sg.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "data:",
                "  source:",
                f"    uri: {csv_path}",
                "  columns:",
                "    champion_col: champion_output",
                "    challenger_col: challenger_output",
                "    paired_items: false",
                "    human_annotation_cols: [champion_output]",
                "    human_annotation_cols: [human_annotation]",
                "    safeguards:",
                "      - name: error_rate",
                "        champion_col: champ_err",
                "        challenger_col: chal_err",
                "        higher_is_better: false",
                "        margin: 0.05",
                "hyperparameters:",
                "  alpha: 0.05",
                "  n_bootstrap: 300",
                "  seed: 42",
            ]
        ),
        encoding="utf-8",
    )
    report = evaluate_from_config(EvaluationConfig.from_file(cfg_path))
    assert 19 in report.plan.scenario_ids
    assert 15 in report.plan.scenario_ids
    assert report.unpaired is not None
    assert report.unpaired.n_champion == 6
    assert report.unpaired.n_challenger == 10
    assert report.unpaired.verdict is GateVerdict.SHIP
    assert report.safeguards is not None
    assert report.safeguards.verdict is GateVerdict.DO_NOT_SHIP
    assert report.verdict is GateVerdict.DO_NOT_SHIP


def test_evaluate_from_config_scenario_14_single_model_cold_start(tmp_path: Path) -> None:
    from apoptosis.capabilities import Topology

    csv_path = tmp_path / "rules_cold_start.csv"
    rows = ["rule_pass"] + ["1"] * 19 + ["0"]
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    cfg = EvaluationConfig(
        source=DataSourceConfig(uri=str(csv_path)),
        columns=ColumnMapping(
            challenger_col="rule_pass",
            rule_cols=["rule_pass"],
        ),
        thresholds=ThresholdSettings(target_floor=0.75, alpha=0.05, n_bootstrap=200, seed=42),
    )
    report = evaluate_from_config(cfg)
    assert report.plan.topology is Topology.SINGLE_MODEL
    assert report.plan.scenario_ids == [14]
    assert report.overall is not None
    assert report.verdict is GateVerdict.SHIP
    assert report.unsupported_scenarios == []


def test_evaluate_scenario_2_multi_human_ships_with_outlier_flag() -> None:
    cfg = EvaluationConfig(
        source=DataSourceConfig(uri="data/sample_multi_human.csv"),
        columns=ColumnMapping(
            champion_col="champion_output",
            challenger_col="challenger_output",
            human_annotation_cols=["human_1", "human_2", "human_3"],
        ),
        thresholds=ThresholdSettings(
            min_rater_agreement=0.4,
            alpha=0.05,
            n_bootstrap=300,
            seed=42,
        ),
    )
    report = evaluate_from_config(cfg)
    assert report.plan.scenario_ids == [2]
    assert report.unsupported_scenarios == []
    assert report.human_panel is not None
    assert report.human_panel.verdict is GateVerdict.SHIP
    assert report.human_panel.primary_agreement_metric == "fleiss_kappa"
    assert report.human_panel.primary_agreement_score >= 0.4
    assert report.human_panel.outlier_raters == ["human_3"]
    assert report.overall is not None
    assert report.overall.verdict is GateVerdict.SHIP
    assert report.verdict is GateVerdict.SHIP


def test_evaluate_scenario_2_noisy_raters_blocks_ship(tmp_path: Path) -> None:
    csv_path = tmp_path / "noisy_panel.csv"
    rows = [
        "champion_output,challenger_output,human_1,human_2,human_3",
        "no,yes,yes,no,no",
        "no,yes,no,yes,no",
        "no,yes,no,no,yes",
        "no,yes,yes,no,yes",
        "no,yes,no,yes,yes",
        "no,yes,yes,yes,no",
        "no,yes,yes,no,no",
        "no,yes,no,yes,no",
        "no,yes,no,no,yes",
        "no,yes,yes,no,yes",
        "no,yes,no,yes,yes",
        "no,yes,yes,yes,no",
    ]
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    cfg = EvaluationConfig(
        source=DataSourceConfig(uri=str(csv_path)),
        columns=ColumnMapping(
            champion_col="champion_output",
            challenger_col="challenger_output",
            human_annotation_cols=["human_1", "human_2", "human_3"],
        ),
        thresholds=ThresholdSettings(
            min_rater_agreement=0.4,
            alpha=0.05,
            n_bootstrap=300,
            seed=42,
        ),
    )
    report = evaluate_from_config(cfg)
    assert report.plan.scenario_ids == [2]
    assert report.human_panel is not None
    assert report.human_panel.verdict is GateVerdict.DO_NOT_SHIP
    assert report.verdict is GateVerdict.DO_NOT_SHIP
    assert report.human_panel.reason in report.reason


def test_evaluate_scenario_4_multi_human_cold_start_ships() -> None:
    from apoptosis.capabilities import Topology

    cfg = EvaluationConfig(
        source=DataSourceConfig(uri="data/sample_multi_human.csv"),
        columns=ColumnMapping(
            challenger_col="challenger_output",
            human_annotation_cols=["human_1", "human_2", "human_3"],
        ),
        thresholds=ThresholdSettings(
            target_floor=0.60,
            min_rater_agreement=0.4,
            alpha=0.05,
            n_bootstrap=300,
            seed=42,
        ),
    )
    report = evaluate_from_config(cfg)
    assert report.plan.topology is Topology.SINGLE_MODEL
    assert report.plan.scenario_ids == [4]
    assert report.unsupported_scenarios == []
    assert report.human_panel is not None
    assert report.human_panel.verdict is GateVerdict.SHIP
    assert report.overall is not None
    assert report.overall.verdict is GateVerdict.SHIP
    assert report.verdict is GateVerdict.SHIP


def test_cli_evaluate_multi_human_short_and_long(tmp_path: Path) -> None:
    cfg_path = tmp_path / "multi_human.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "data:",
                "  source:",
                "    uri: data/sample_multi_human.csv",
                "  columns:",
                "    champion_col: champion_output",
                "    challenger_col: challenger_output",
                "    human_annotation_cols: [human_1, human_2, human_3]",
                "hyperparameters:",
                "  min_rater_agreement: 0.4",
                "  alpha: 0.05",
                "  n_bootstrap: 300",
                "  seed: 42",
            ]
        ),
        encoding="utf-8",
    )

    runner = CliRunner()
    res_short = runner.invoke(main, ["evaluate", "--config", str(cfg_path), "--short"])
    assert res_short.exit_code == 0
    assert "Human Panel: SHIP (fleiss_kappa=" in res_short.output
    assert "outliers=['human_3']" in res_short.output

    res_short_json = runner.invoke(
        main, ["evaluate", "--config", str(cfg_path), "--short", "--json"]
    )
    assert res_short_json.exit_code == 0
    payload = json.loads(res_short_json.output)
    assert payload["verdict"] == "SHIP"
    assert payload["human_panel"]["verdict"] == "SHIP"
    assert payload["human_panel"]["primary_agreement_metric"] == "fleiss_kappa"
    assert payload["human_panel"]["outlier_raters"] == ["human_3"]

    res_long = runner.invoke(main, ["evaluate", "--config", str(cfg_path), "--long"])
    assert res_long.exit_code == 0
    assert "Human Panel:  Human panel agreement passed" in res_long.output
    assert "Final Verdict: SHIP" in res_long.output
