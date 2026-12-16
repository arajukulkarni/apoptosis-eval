"""Tests for the apoptosis CLI."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from apoptosis.cli import main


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
