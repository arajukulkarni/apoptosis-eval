"""End-to-end CLI contract: CI pipelines rely on these exit codes.

0 = SHIP, 1 = DO NOT SHIP, 2 = usage/config error or unsupported scenario, 3 = INCONCLUSIVE.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from click.testing import CliRunner

from apoptosis.cli import main

pytestmark = pytest.mark.statistical


def _write_scores(path: Path, *, n_per_slice: int, shift: float, drop_last: float = 0.0) -> None:
    rng = np.random.default_rng(9000)
    slices = ["s1", "s2", "s3", "s4"]
    seg = np.repeat(slices, n_per_slice)
    champ = rng.normal(0.7, 0.15, seg.size)
    chal = champ + rng.normal(shift, 0.1, seg.size)
    chal[seg == "s4"] -= drop_last
    pd.DataFrame(
        {"segment": seg, "champion_score": champ, "challenger_score": chal, "judge": 1}
    ).to_csv(path, index=False)


def _write_config(path: Path, data: Path, extra_columns: str = "", extra_hp: str = "") -> None:
    path.write_text(
        "data:\n"
        f"  source: {{uri: {data}}}\n"
        "  columns:\n"
        "    champion_col: champion_score\n"
        "    challenger_col: challenger_score\n"
        "    slice_col: segment\n"
        "    paired_items: true\n"
        f"{extra_columns}"
        "hyperparameters:\n"
        "  n_bootstrap: 500\n"
        f"{extra_hp}",
        encoding="utf-8",
    )


def _exit_code(config: Path) -> int:
    return CliRunner().invoke(main, ["evaluate", "--config", str(config), "--short"]).exit_code


def test_clear_improvement_exits_0(tmp_path: Path) -> None:
    data, cfg = tmp_path / "d.csv", tmp_path / "c.yaml"
    _write_scores(data, n_per_slice=10_000, shift=0.02)
    _write_config(cfg, data)
    assert _exit_code(cfg) == 0


def test_slice_regression_exits_1(tmp_path: Path) -> None:
    data, cfg = tmp_path / "d.csv", tmp_path / "c.yaml"
    _write_scores(data, n_per_slice=1_000, shift=0.0, drop_last=0.2)
    _write_config(cfg, data)
    assert _exit_code(cfg) == 1


def test_underpowered_slices_exit_3(tmp_path: Path) -> None:
    """Overall improvement, but slices too small to rule out a drop of the margin."""
    data, cfg = tmp_path / "d.csv", tmp_path / "c.yaml"
    _write_scores(data, n_per_slice=40, shift=0.1)
    _write_config(cfg, data, extra_hp="  non_inferiority_margin: 0.01\n")
    assert _exit_code(cfg) == 3


def test_missing_column_exits_2(tmp_path: Path) -> None:
    data, cfg = tmp_path / "d.csv", tmp_path / "c.yaml"
    _write_scores(data, n_per_slice=100, shift=0.0)
    _write_config(cfg, data)
    cfg.write_text(cfg.read_text().replace("champion_score", "champion_SCORE"))
    assert _exit_code(cfg) == 2


def test_missing_data_file_exits_2(tmp_path: Path) -> None:
    cfg = tmp_path / "c.yaml"
    _write_config(cfg, tmp_path / "does_not_exist.csv")
    assert _exit_code(cfg) == 2


def test_config_typo_exits_2(tmp_path: Path) -> None:
    data, cfg = tmp_path / "d.csv", tmp_path / "c.yaml"
    _write_scores(data, n_per_slice=100, shift=0.0)
    _write_config(cfg, data, extra_hp="  alpah: 0.01\n")
    assert _exit_code(cfg) == 2


def test_unsupported_scenario_exits_2(tmp_path: Path) -> None:
    data, cfg = tmp_path / "d.csv", tmp_path / "c.yaml"
    _write_scores(data, n_per_slice=100, shift=0.0)
    _write_config(cfg, data, extra_columns="    llm_judge_cols: [judge]\n")
    assert _exit_code(cfg) == 2
