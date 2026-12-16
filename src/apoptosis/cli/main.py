"""Command-line interface for apoptosis release-gating checks."""

from __future__ import annotations

from pathlib import Path

import click
import pandas as pd  # type: ignore[import-untyped]

from apoptosis.models import ComparisonConfig, ComparisonResult, GateVerdict
from apoptosis.stats.comparator import compare_paired_scores, compare_with_human_annotations


def _load_dataframe(path: Path) -> pd.DataFrame:
    """Load evaluation records from CSV, JSON, or JSONL."""
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(path)
    if suffix == ".jsonl":
        return pd.read_json(path, lines=True)
    if suffix == ".json":
        return pd.read_json(path)
    raise click.BadParameter(
        f"Unsupported file format '{suffix}'. Expected .csv, .json, or .jsonl.",
        param_hint="'--input'",
    )


def _format_summary(res: ComparisonResult) -> str:
    """Render a concise human-readable report for terminal output."""
    ci_pct = int(round(res.confidence_level * 100))
    lines = [
        f"Verdict:          {res.verdict.value}",
        f"Reason:           {res.reason}",
        f"Metric:           {res.metric_name}",
        f"Samples (n):      {res.n}",
        f"Champion mean:    {res.champion_mean:.6f}",
        f"Challenger mean:  {res.challenger_mean:.6f}",
        f"Mean difference:  {res.mean_diff:+.6f}",
        f"Standard error:   {res.standard_error:.6f}",
        f"{ci_pct}% CI:           [{res.ci_lower:.6f}, {res.ci_upper:.6f}]",
        f"p-value:          {res.p_value:.6f}",
        f"Cohen's dz:       {res.cohens_dz:.6f}",
    ]
    return "\n".join(lines)


@click.group()
def main() -> None:
    """apoptosis: Automated release-gating engine (SHIP vs. DO NOT SHIP)."""


@main.command("compare")
@click.option(
    "--input",
    "-i",
    "input_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Path to CSV, JSON, or JSONL file with model outputs and human annotations.",
)
@click.option(
    "--champion-col",
    default="champion_output",
    show_default=True,
    help="Column containing Champion outputs or numeric scores.",
)
@click.option(
    "--challenger-col",
    default="challenger_output",
    show_default=True,
    help="Column containing Challenger outputs or numeric scores.",
)
@click.option(
    "--annotation-col",
    default="human_annotation",
    show_default=True,
    help="Column containing human ground-truth annotations or pairwise preferences.",
)
@click.option(
    "--mode",
    type=click.Choice(["auto", "scores", "exact-match", "pairwise"], case_sensitive=False),
    default="auto",
    show_default=True,
    help="How to score inputs before running the paired p-value test.",
)
@click.option(
    "--config",
    "-c",
    "config_path",
    default=None,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Path to TOML or JSON shipping config file (e.g., shipping_config.toml).",
)
@click.option("--alpha", default=0.05, show_default=True, type=float, help="Significance level.")
@click.option(
    "--n-bootstrap",
    default=2000,
    show_default=True,
    type=int,
    help="Number of bootstrap resamples.",
)
@click.option(
    "--min-effect-size",
    default=0.0,
    show_default=True,
    type=float,
    help="Minimum Cohen's dz required to SHIP.",
)
@click.option(
    "--min-mean-diff",
    default=0.0,
    show_default=True,
    type=float,
    help="Minimum mean improvement required to SHIP.",
)
@click.option(
    "--lower-is-better",
    is_flag=True,
    default=False,
    help="Treat lower numeric scores (e.g., error or latency) as better.",
)
@click.option("--seed", default=None, type=int, help="Optional explicit RNG seed.")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output result as JSON.")
def compare_cmd(
    input_path: Path,
    champion_col: str,
    challenger_col: str,
    annotation_col: str,
    mode: str,
    config_path: Path | None,
    alpha: float,
    n_bootstrap: int,
    min_effect_size: float,
    min_mean_diff: float,
    lower_is_better: bool,
    seed: int | None,
    as_json: bool,
) -> None:
    """Compare Champion vs. Challenger with human annotations and output Go/No-Go verdict."""
    df = _load_dataframe(input_path)
    base_cfg = ComparisonConfig.from_file(config_path) if config_path else ComparisonConfig()
    ctx = click.get_current_context()

    def _picked(param: str) -> bool:
        return ctx.get_parameter_source(param) is click.core.ParameterSource.COMMANDLINE

    cfg = ComparisonConfig(
        metric_name=base_cfg.metric_name,
        alpha=alpha if _picked("alpha") else base_cfg.alpha,
        n_bootstrap=n_bootstrap if _picked("n_bootstrap") else base_cfg.n_bootstrap,
        min_effect_size=(
            min_effect_size if _picked("min_effect_size") else base_cfg.min_effect_size
        ),
        min_mean_diff=min_mean_diff if _picked("min_mean_diff") else base_cfg.min_mean_diff,
        higher_is_better=(
            (not lower_is_better) if _picked("lower_is_better") else base_cfg.higher_is_better
        ),
        seed=seed if _picked("seed") else base_cfg.seed,
    )

    selected_mode = mode.lower()
    has_outputs = champion_col in df.columns and challenger_col in df.columns
    has_annotation = annotation_col in df.columns

    if selected_mode == "auto":
        if has_outputs and not has_annotation:
            selected_mode = "scores"
        elif has_outputs and has_annotation:
            both_numeric = pd.api.types.is_numeric_dtype(
                df[champion_col]
            ) and pd.api.types.is_numeric_dtype(df[challenger_col])
            selected_mode = "scores" if both_numeric else "exact-match"
        elif has_annotation:
            selected_mode = "pairwise"
        else:
            raise click.ClickException(
                f"Input must contain '{champion_col}' & '{challenger_col}' or '{annotation_col}'."
            )

    try:
        if selected_mode == "scores":
            if not has_outputs:
                raise click.ClickException(
                    f"Missing '{champion_col}' or '{challenger_col}' for scores mode."
                )
            result = compare_paired_scores(
                df[champion_col].to_numpy(),
                df[challenger_col].to_numpy(),
                config=cfg,
            )
        elif selected_mode == "exact-match":
            result = compare_with_human_annotations(
                df,
                champion_col=champion_col,
                challenger_col=challenger_col,
                annotation_col=annotation_col,
                config=cfg,
            )
        else:  # pairwise
            result = compare_with_human_annotations(
                df[[annotation_col]],
                champion_col="__unused_champ__",
                challenger_col="__unused_chal__",
                annotation_col=annotation_col,
                config=cfg,
            )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc

    if as_json:
        click.echo(result.model_dump_json(indent=2))
    else:
        click.echo(_format_summary(result))

    raise SystemExit(0 if result.verdict is GateVerdict.SHIP else 1)
