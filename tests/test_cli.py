"""Tests for the apoptosis CLI."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from apoptosis.cli import main
from apoptosis.models import ComparisonConfig


def test_cli_compare_csv_exact_match_ships(tmp_path: Path) -> None:
    csv_path = tmp_path / "eval.csv"
    rows = ["champion_output,challenger_output,human_annotation"]
    rows.extend(["no,yes,yes"] * 10)
    rows.extend(["yes,yes,yes", "no,no,no"])
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(main, ["compare", "--input", str(csv_path)])

    assert result.exit_code == 0
    assert "Verdict:          SHIP" in result.output
    assert "Standard error:" in result.output
    assert "p-value:" in result.output


def test_cli_compare_json_scores_regression_exits_one(tmp_path: Path) -> None:
    json_path = tmp_path / "scores.json"
    data = [
        {"champion_output": 60, "challenger_output": 54},
        {"champion_output": 62, "challenger_output": 57},
        {"champion_output": 58, "challenger_output": 52},
        {"champion_output": 61, "challenger_output": 56},
        {"champion_output": 59, "challenger_output": 54},
    ]
    json_path.write_text(json.dumps(data), encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(main, ["compare", "--input", str(json_path), "--json"])

    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["verdict"] == "DO NOT SHIP"
    assert payload["mean_diff"] < 0
    assert "standard_error" in payload
    assert "p_value" in payload


def test_cli_compare_jsonl_pairwise(tmp_path: Path) -> None:
    jsonl_path = tmp_path / "prefs.jsonl"
    lines = ['{"human_annotation": "challenger"}'] * 9 + ['{"human_annotation": "tie"}']
    jsonl_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(main, ["compare", "-i", str(jsonl_path), "--mode", "pairwise"])

    assert result.exit_code == 0
    assert "Verdict:          SHIP" in result.output


def test_cli_compare_unsupported_extension(tmp_path: Path) -> None:
    bad_path = tmp_path / "data.txt"
    bad_path.write_text("hello", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(main, ["compare", "-i", str(bad_path)])

    assert result.exit_code != 0
    assert "Unsupported file format" in result.output


def test_cli_compare_with_shipping_config_and_override(tmp_path: Path) -> None:
    cfg_path = tmp_path / "shipping_config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "alpha": 0.05,
                "n_bootstrap": 500,
                "min_effect_size": 5.0,
                "min_mean_diff": 0.0,
                "higher_is_better": True,
                "seed": 42,
            }
        ),
        encoding="utf-8",
    )
    loaded = ComparisonConfig.from_file(cfg_path)
    assert loaded.min_effect_size == 5.0

    csv_path = tmp_path / "eval.csv"
    rows = (
        ["champion_output,challenger_output,human_annotation"]
        + ["no,yes,yes"] * 10
        + ["yes,yes,yes"] * 2
    )
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    runner = CliRunner()
    # min_effect_size=5.0 from config blocks SHIP
    blocked = runner.invoke(main, ["compare", "-i", str(csv_path), "--config", str(cfg_path)])
    assert blocked.exit_code == 1
    assert "DO NOT SHIP" in blocked.output

    # CLI flag overrides config's min_effect_size
    allowed = runner.invoke(
        main,
        ["compare", "-i", str(csv_path), "--config", str(cfg_path), "--min-effect-size", "0.2"],
    )
    assert allowed.exit_code == 0
    assert "Verdict:          SHIP" in allowed.output


def test_cli_compare_with_yaml_config(tmp_path: Path) -> None:
    yaml_path = tmp_path / "shipping_config.yaml"
    yaml_path.write_text(
        "metric_name: exact_match\nalpha: 0.05\nmin_effect_size: 0.2\n",
        encoding="utf-8",
    )
    csv_path = tmp_path / "eval.csv"
    rows = (
        ["champion_output,challenger_output,human_annotation"]
        + ["no,yes,yes"] * 10
        + ["yes,yes,yes"] * 2
    )
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    runner = CliRunner()
    res = runner.invoke(main, ["compare", "-i", str(csv_path), "--config", str(yaml_path)])
    assert res.exit_code == 0
    assert "Metric:           exact_match" in res.output
    assert "Verdict:          SHIP" in res.output


def test_cli_compare_short_and_long_verbosity_flags(tmp_path: Path) -> None:
    csv_path = tmp_path / "eval.csv"
    rows = ["champion_output,challenger_output,human_annotation"]
    rows.extend(["no,yes,yes"] * 10)
    rows.extend(["yes,yes,yes", "no,no,no"])
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    runner = CliRunner()

    # --short text: single-line verdict + key stats, omits detailed fields
    short_res = runner.invoke(main, ["compare", "-i", str(csv_path), "--short"])
    assert short_res.exit_code == 0
    line = short_res.output.strip()
    assert line.startswith("Verdict: SHIP (mean_diff=+")
    assert "p=" in line
    assert "dz=" in line
    assert "mde=" in line
    assert "Standard error:" not in short_res.output

    # --short --json: compact keys only
    short_json_res = runner.invoke(main, ["compare", "-i", str(csv_path), "--short", "--json"])
    assert short_json_res.exit_code == 0
    short_payload = json.loads(short_json_res.output)
    assert set(short_payload.keys()) == {
        "verdict",
        "metric_name",
        "n",
        "mean_diff",
        "p_value",
        "cohens_dz",
        "mde",
        "reason",
        "warnings",
    }
    assert short_payload["verdict"] == "SHIP"

    # --long text and --long --json match full detailed output
    long_res = runner.invoke(main, ["compare", "-i", str(csv_path), "--long"])
    assert long_res.exit_code == 0
    assert "Verdict:          SHIP" in long_res.output
    assert "Standard error:" in long_res.output
    assert "MDE:" in long_res.output

    long_json_res = runner.invoke(main, ["compare", "-i", str(csv_path), "--long", "--json"])
    assert long_json_res.exit_code == 0
    long_payload = json.loads(long_json_res.output)
    assert "standard_error" in long_payload
    assert "ci_lower" in long_payload

    # --short and --long together raise UsageError
    conflict_res = runner.invoke(main, ["compare", "-i", str(csv_path), "--short", "--long"])
    assert conflict_res.exit_code != 0
    assert "mutually exclusive" in conflict_res.output


def test_cli_compare_explain_text_and_json(tmp_path: Path, monkeypatch) -> None:
    import sys

    cli_main_module = sys.modules["apoptosis.cli.main"]
    csv_path = tmp_path / "eval.csv"
    rows = ["champion_output,challenger_output,human_annotation"]
    rows.extend(["no,yes,yes"] * 10)
    rows.extend(["yes,yes,yes", "no,no,no"])
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    monkeypatch.setattr(
        cli_main_module,
        "explain_result_with_model",
        lambda _res: ("Challenger improved exact_match significantly.", "gpt-4o-mini"),
    )

    runner = CliRunner()
    text_res = runner.invoke(main, ["compare", "-i", str(csv_path), "--explain"])
    assert text_res.exit_code == 0
    assert "Verdict:          SHIP" in text_res.output
    assert (
        "Explanation (gpt-4o-mini):\nChallenger improved exact_match significantly."
        in text_res.output
    )

    json_res = runner.invoke(main, ["compare", "-i", str(csv_path), "--json", "--explain"])
    assert json_res.exit_code == 0
    payload = json.loads(json_res.output)
    assert payload["verdict"] == "SHIP"
    assert payload["explanation"] == "Challenger improved exact_match significantly."
    assert payload["explanation_model"] == "gpt-4o-mini"


def test_cli_evaluate_explain_text_json_and_error(tmp_path: Path, monkeypatch) -> None:
    import sys

    cli_main_module = sys.modules["apoptosis.cli.main"]
    csv_path = tmp_path / "scores.csv"
    rows = ["champion_output,challenger_output"]
    for i in range(10):
        rows.append(f"{60 + (i % 2)},{50 + (i % 2)}")
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    cfg_path = tmp_path / "eval.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "source:",
                f"  uri: {csv_path}",
                "columns:",
                "  champion_col: champion_output",
                "  challenger_col: challenger_output",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        cli_main_module,
        "explain_result_with_model",
        lambda _rep: (
            "Do not ship because challenger regressed.",
            "meta-llama/llama-3.3-70b-instruct:free",
        ),
    )

    runner = CliRunner()
    text_res = runner.invoke(main, ["evaluate", "-c", str(cfg_path), "--explain"])
    assert text_res.exit_code == 1
    assert "Final Verdict: DO NOT SHIP" in text_res.output
    assert (
        "Explanation (meta-llama/llama-3.3-70b-instruct:free):\n"
        "Do not ship because challenger regressed."
        in text_res.output
    )

    json_res = runner.invoke(main, ["evaluate", "-c", str(cfg_path), "--json", "--explain"])
    assert json_res.exit_code == 1
    payload = json.loads(json_res.output)
    assert payload["verdict"] == "DO NOT SHIP"
    assert payload["explanation"] == "Do not ship because challenger regressed."
    assert payload["explanation_model"] == "meta-llama/llama-3.3-70b-instruct:free"

    def _fail(_rep: object) -> tuple[str, str]:
        raise ValueError("Missing required LLM configuration: LLM_API_KEY.")

    monkeypatch.setattr(cli_main_module, "explain_result_with_model", _fail)
    err_res = runner.invoke(main, ["evaluate", "-c", str(cfg_path), "--explain"])
    assert err_res.exit_code != 0
    assert "Missing required LLM configuration" in err_res.output


def test_cli_evaluate_inconclusive_exits_three_with_slice_mde_and_warnings(tmp_path: Path) -> None:
    csv_path = tmp_path / "inconclusive_slices.csv"
    rows = ["champion_output,challenger_output,segment"]
    # Overall clearly SHIPs, while slice_b is noisy/underpowered -> INCONCLUSIVE
    for i in range(20):
        rows.append(f"{0.50 + (i % 2) * 0.02},{0.85 + (i % 2) * 0.03},slice_a")
    for i in range(6):
        rows.append(f"{0.70 + (i % 2) * 0.20},{0.70 + ((i + 1) % 2) * 0.20},slice_b")
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    cfg_path = tmp_path / "eval_inconclusive.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "source:",
                f"  uri: {csv_path}",
                "columns:",
                "  champion_col: champion_output",
                "  challenger_col: challenger_output",
                "  slice_col: segment",
                "  human_annotation_cols: [champion_output]",
                "thresholds:",
                "  alpha: 0.05",
                "  min_n: 30",
                "  non_inferiority_margin: 0.05",
                "  seed: 42",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    runner = CliRunner()
    short_res = runner.invoke(main, ["evaluate", "-c", str(cfg_path), "--short"])
    assert short_res.exit_code == 3
    assert "Verdict:    INCONCLUSIVE" in short_res.output
    assert "slice=slice_b" in short_res.output
    assert "MDE=" in short_res.output
    assert "[INCONCLUSIVE]" in short_res.output
    assert "Warning:" in short_res.output

    long_res = runner.invoke(main, ["evaluate", "-c", str(cfg_path), "--long"])
    assert long_res.exit_code == 3
    assert "Final Verdict: INCONCLUSIVE" in long_res.output
    assert "slice=slice_b" in long_res.output
    assert "MDE=" in long_res.output
    assert "Warning:" in long_res.output

    json_res = runner.invoke(main, ["evaluate", "-c", str(cfg_path), "--short", "--json"])
    assert json_res.exit_code == 3
    payload = json.loads(json_res.output)
    assert payload["verdict"] == "INCONCLUSIVE"
    assert "mde" in payload["primary"]
    assert "slice_details" in payload["slices"]
    assert payload["warnings"]


def test_cli_plan_power_explicit_sd_text_and_json() -> None:
    runner = CliRunner()

    text_res = runner.invoke(
        main,
        ["plan", "--power", "--target-mde", "0.05", "--n-slices", "10", "--sd", "0.45"],
    )
    assert text_res.exit_code == 0
    assert (
        "To detect a drop of 0.0500 across 10 slice(s) at 80% power "
        "(alpha_eff=0.0050, sd=0.4500), you need ~" in text_res.output
    )

    json_res = runner.invoke(
        main,
        ["plan", "--power", "--target-mde", "0.05", "--n-slices", "10", "--sd", "0.45", "--json"],
    )
    assert json_res.exit_code == 0
    payload = json.loads(json_res.output)
    assert payload["target_mde"] == 0.05
    assert payload["n_slices"] == 10
    assert payload["sd"] == 0.45
    assert payload["alpha_effective"] == 0.005
    assert payload["target_power"] == 0.80
    assert payload["required_n_per_slice"] > 0
    assert payload["total_n"] == payload["required_n_per_slice"] * 10


def test_cli_plan_power_with_config_pilot_sd_and_usage_errors(tmp_path: Path) -> None:
    csv_path = tmp_path / "pilot.csv"
    csv_path.write_text(
        "\n".join(
            [
                "champion_output,challenger_output",
                "0.70,0.75",
                "0.60,0.72",
                "0.80,0.78",
                "0.65,0.70",
                "0.75,0.85",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    cfg_path = tmp_path / "pilot.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "source:",
                f"  uri: {csv_path}",
                "columns:",
                "  champion_col: champion_output",
                "  challenger_col: challenger_output",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    runner = CliRunner()
    res = runner.invoke(
        main,
        [
            "plan",
            "--power",
            "--config",
            str(cfg_path),
            "--target-mde",
            "0.05",
            "--n-slices",
            "2",
            "--json",
        ],
    )
    assert res.exit_code == 0
    payload = json.loads(res.output)
    assert payload["sd"] > 0
    assert payload["required_n_per_slice"] >= 2
    assert payload["total_n"] == payload["required_n_per_slice"] * 2

    # Missing both --config and --power -> exit 2
    no_args = runner.invoke(main, ["plan"])
    assert no_args.exit_code == 2

    # --power without --sd or --config -> exit 2
    no_sd = runner.invoke(main, ["plan", "--power"])
    assert no_sd.exit_code == 2


def test_cli_errors_exit_with_code_two_not_one(tmp_path: Path) -> None:
    runner = CliRunner()

    # 1. Unimplemented scenario in `evaluate` -> exit 2
    csv_path = tmp_path / "judge.csv"
    csv_path.write_text(
        "champion_score,challenger_score,judge\n0.6,0.8,1\n0.7,0.85,1\n0.65,0.82,1\n",
        encoding="utf-8",
    )
    judge_cfg = tmp_path / "judge.yaml"
    judge_cfg.write_text(
        "\n".join(
            [
                "data:",
                "  source:",
                f"    uri: {csv_path}",
                "  columns:",
                "    champion_col: champion_score",
                "    challenger_col: challenger_score",
                "    llm_judge_cols: [judge]",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    judge_res = runner.invoke(main, ["evaluate", "-c", str(judge_cfg)])
    assert judge_res.exit_code == 2
    assert "not implemented yet" in judge_res.output

    # 2. Missing data file referenced inside config -> exit 2 in plan & evaluate
    missing_data_cfg = tmp_path / "missing_data.yaml"
    missing_data_cfg.write_text(
        "\n".join(
            [
                "data:",
                "  source:",
                f"    uri: {tmp_path / 'does_not_exist.csv'}",
                "  columns:",
                "    champion_col: champion_score",
                "    challenger_col: challenger_score",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    assert runner.invoke(main, ["evaluate", "-c", str(missing_data_cfg)]).exit_code == 2
    assert runner.invoke(main, ["plan", "-c", str(missing_data_cfg)]).exit_code == 2

    # 3. Missing declared column -> exit 2 in plan, evaluate, and compare
    missing_col_cfg = tmp_path / "missing_col.yaml"
    missing_col_cfg.write_text(
        "\n".join(
            [
                "data:",
                "  source:",
                f"    uri: {csv_path}",
                "  columns:",
                "    champion_col: nonexistent_col",
                "    challenger_col: challenger_score",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    assert runner.invoke(main, ["evaluate", "-c", str(missing_col_cfg)]).exit_code == 2
    assert runner.invoke(main, ["plan", "-c", str(missing_col_cfg)]).exit_code == 2
    assert (
        runner.invoke(
            main,
            ["compare", "-i", str(csv_path), "--champion-col", "nonexistent_col"],
        ).exit_code
        == 2
    )

    # 4. Invalid YAML / Pydantic config -> exit 2 in plan, evaluate, and compare
    invalid_yaml = tmp_path / "invalid.yaml"
    invalid_yaml.write_text("data: [unclosed\n", encoding="utf-8")
    assert runner.invoke(main, ["evaluate", "-c", str(invalid_yaml)]).exit_code == 2
    assert runner.invoke(main, ["plan", "-c", str(invalid_yaml)]).exit_code == 2
    assert (
        runner.invoke(main, ["compare", "-i", str(csv_path), "-c", str(invalid_yaml)]).exit_code
        == 2
    )

    invalid_pydantic = tmp_path / "invalid_schema.yaml"
    invalid_pydantic.write_text("hyperparameters:\n  alpha: 5.0\n", encoding="utf-8")
    assert runner.invoke(main, ["evaluate", "-c", str(invalid_pydantic)]).exit_code == 2
    assert runner.invoke(main, ["plan", "-c", str(invalid_pydantic)]).exit_code == 2
