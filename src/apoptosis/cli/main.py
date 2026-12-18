"""Command-line interface for apoptosis release-gating checks."""

from __future__ import annotations

import json
from pathlib import Path

import click
import pandas as pd  # type: ignore[import-untyped]

from apoptosis.checks.paired import run_human_annotation_test as compare_with_human_annotations
from apoptosis.checks.paired import run_paired_comparison_test as compare_paired_scores
from apoptosis.checks.unpaired import UnpairedComparisonResult
from apoptosis.config import EvaluationConfig
from apoptosis.evaluation import EvaluationReport, evaluate_from_config, summarize_plan
from apoptosis.models import ComparisonConfig, ComparisonResult, GateVerdict
from apoptosis.result_explainer import explain_result_with_model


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


def _format_unpaired_summary(res: UnpairedComparisonResult) -> str:
    """Render a human-readable summary for an unpaired comparison."""
    ci_pct = int(round(res.confidence_level * 100))
    lines = [
        f"Verdict:          {res.verdict.value}",
        f"Reason:           {res.reason}",
        f"Metric:           {res.metric_name}",
        f"Samples (n):      champion={res.n_champion}, challenger={res.n_challenger}",
        f"Champion mean:    {res.champion_mean:.6f}",
        f"Challenger mean:  {res.challenger_mean:.6f}",
        f"Mean difference:  {res.mean_diff:+.6f}",
        f"Standard error:   {res.standard_error:.6f}",
        f"{ci_pct}% CI:           [{res.ci_lower:.6f}, {res.ci_upper:.6f}]",
        f"p-value:          {res.p_value:.6f}",
        f"Cohen's d:        {res.cohens_d:.6f}",
    ]
    return "\n".join(lines)


def _resolve_short_flag(short_output: bool, long_output: bool) -> bool:
    """Validate --short/--long mutual exclusivity and return whether short mode is active."""
    if short_output and long_output:
        raise click.UsageError("--short and --long are mutually exclusive.")
    return short_output


def _maybe_explain(
    report: EvaluationReport | ComparisonResult,
    explain: bool,
) -> tuple[str, str] | None:
    """Return (explanation, model_used) if --explain is enabled, wrapping errors."""
    if not explain:
        return None
    try:
        return explain_result_with_model(report)
    except (ValueError, OSError, RuntimeError) as exc:
        raise click.ClickException(str(exc)) from exc


def _format_compare_short(res: ComparisonResult) -> str:
    """Render a one-line summary for compare --short."""
    return (
        f"Verdict: {res.verdict.value} "
        f"(mean_diff={res.mean_diff:+.4f}, p={res.p_value:.4f}, dz={res.cohens_dz:.4f})"
    )


def _compare_short_dict(res: ComparisonResult) -> dict[str, object]:
    """Build compact JSON payload for compare --short --json."""
    return {
        "verdict": res.verdict.value,
        "metric_name": res.metric_name,
        "n": res.n,
        "mean_diff": res.mean_diff,
        "p_value": res.p_value,
        "cohens_dz": res.cohens_dz,
        "reason": res.reason,
    }


def _format_evaluate_short(report: EvaluationReport) -> str:
    """Render key-result lines for evaluate --short."""
    lines = [
        f"Verdict:    {report.verdict.value}",
        f"Scenarios:  {report.plan.scenario_ids}",
    ]
    if report.human_panel is not None:
        outlier_str = (
            f", outliers={report.human_panel.outlier_raters}"
            if report.human_panel.outlier_raters
            else ""
        )
        lines.append(
            f"Human Panel: {report.human_panel.verdict.value} "
            f"({report.human_panel.primary_agreement_metric}="
            f"{report.human_panel.primary_agreement_score:.4f}{outlier_str})"
        )
    if report.overall is not None:
        lines.append(
            f"Primary:    {report.overall.verdict.value} "
            f"(mean_diff={report.overall.mean_diff:+.4f}, "
            f"p={report.overall.p_value:.4f}, "
            f"dz={report.overall.cohens_dz:.4f})"
        )
    if report.unpaired is not None:
        lines.append(
            f"Unpaired:   {report.unpaired.verdict.value} "
            f"(n={report.unpaired.n_champion}/{report.unpaired.n_challenger}, "
            f"mean_diff={report.unpaired.mean_diff:+.4f}, "
            f"p={report.unpaired.p_value:.4f}, "
            f"d={report.unpaired.cohens_d:.4f})"
        )
    if report.slices is not None:
        lines.append(
            f"Slices:     {report.slices.verdict.value} "
            f"(regressed={report.slices.regressed_slices})"
        )
    if report.safeguards is not None:
        lines.append(
            f"Safeguards: {report.safeguards.verdict.value} "
            f"(failed={report.safeguards.failed_safeguards})"
        )
    return "\n".join(lines)


def _evaluate_short_dict(report: EvaluationReport) -> dict[str, object]:
    """Build compact JSON payload for evaluate --short --json."""
    payload: dict[str, object] = {
        "verdict": report.verdict.value,
        "reason": report.reason,
        "scenario_ids": report.plan.scenario_ids,
    }
    if report.human_panel is not None:
        panel_payload: dict[str, object] = {
            "verdict": report.human_panel.verdict.value,
            "primary_agreement_metric": report.human_panel.primary_agreement_metric,
            "primary_agreement_score": report.human_panel.primary_agreement_score,
        }
        if report.human_panel.outlier_raters:
            panel_payload["outlier_raters"] = report.human_panel.outlier_raters
        payload["human_panel"] = panel_payload
    if report.overall is not None:
        payload["primary"] = {
            "verdict": report.overall.verdict.value,
            "mean_diff": report.overall.mean_diff,
            "p_value": report.overall.p_value,
            "cohens_dz": report.overall.cohens_dz,
        }
    if report.unpaired is not None:
        payload["unpaired"] = {
            "verdict": report.unpaired.verdict.value,
            "n_champion": report.unpaired.n_champion,
            "n_challenger": report.unpaired.n_challenger,
            "mean_diff": report.unpaired.mean_diff,
            "p_value": report.unpaired.p_value,
            "cohens_d": report.unpaired.cohens_d,
        }
    if report.slices is not None:
        payload["slices"] = {
            "verdict": report.slices.verdict.value,
            "regressed_slices": report.slices.regressed_slices,
        }
    if report.safeguards is not None:
        payload["safeguards"] = {
            "verdict": report.safeguards.verdict.value,
            "failed_safeguards": report.safeguards.failed_safeguards,
        }
    if report.unsupported_scenarios:
        payload["unsupported_scenarios"] = report.unsupported_scenarios
    return payload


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
    help="Path to YAML or JSON config file (e.g., evaluation_config.yaml).",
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
@click.option(
    "--short",
    "short_output",
    is_flag=True,
    default=False,
    help="Output only key results.",
)
@click.option(
    "--long",
    "long_output",
    is_flag=True,
    default=False,
    help="Output full detailed results (default).",
)
@click.option(
    "--explain",
    is_flag=True,
    default=False,
    help="Generate a plain-English LLM explanation of the result.",
)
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
    short_output: bool,
    long_output: bool,
    explain: bool,
) -> None:
    """Compare Champion vs. Challenger with human annotations and output Go/No-Go verdict."""
    is_short = _resolve_short_flag(short_output, long_output)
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

    explanation_result = _maybe_explain(result, explain)

    if as_json:
        payload = _compare_short_dict(result) if is_short else result.model_dump(mode="json")
        if explanation_result is not None:
            explanation_text, explanation_model = explanation_result
            payload["explanation"] = explanation_text
            payload["explanation_model"] = explanation_model
        click.echo(json.dumps(payload, indent=2))
    else:
        click.echo(_format_compare_short(result) if is_short else _format_summary(result))
        if explanation_result is not None:
            explanation_text, explanation_model = explanation_result
            click.echo(f"\nExplanation ({explanation_model}):\n{explanation_text}")

    raise SystemExit(0 if result.verdict is GateVerdict.SHIP else 1)


@main.command("plan")
@click.option(
    "--config",
    "-c",
    "config_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Path to EvaluationConfig YAML/JSON file (e.g., evaluation_config.yaml).",
)
@click.option(
    "--no-validate-data",
    is_flag=True,
    default=False,
    help="Resolve capabilities from config without loading the data source.",
)
@click.option("--json", "as_json", is_flag=True, default=False, help="Output plan as JSON.")
def plan_cmd(config_path: Path, no_validate_data: bool, as_json: bool) -> None:
    """Inspect a YAML config + data source and offer the possible evaluation capabilities."""
    cfg = EvaluationConfig.from_file(config_path)
    try:
        summary = summarize_plan(cfg, validate_data=not no_validate_data)
    except (ValueError, FileNotFoundError, ImportError) as exc:
        raise click.ClickException(str(exc)) from exc

    if as_json:
        click.echo(json.dumps(summary, indent=2))
        return

    click.echo(f"Source:       {summary['source_uri']}")
    if summary["rows"] is not None:
        click.echo(f"Rows:         {summary['rows']}")
    click.echo(f"Topology:     {summary['topology']}")
    click.echo(f"Graders:      {', '.join(summary['graders'])}")
    click.echo(f"Scenarios:    {summary['scenario_ids']}")
    click.echo("Checks:")
    for chk in summary["enabled_checks"]:
        click.echo(f"  - {chk}")
    for warn in summary["warnings"]:
        click.echo(f"Warning:      {warn}")


@main.command("evaluate")
@click.option(
    "--config",
    "-c",
    "config_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Path to EvaluationConfig YAML/JSON file (e.g., evaluation_config.yaml).",
)
@click.option("--json", "as_json", is_flag=True, default=False, help="Output report as JSON.")
@click.option(
    "--short",
    "short_output",
    is_flag=True,
    default=False,
    help="Output only key results.",
)
@click.option(
    "--long",
    "long_output",
    is_flag=True,
    default=False,
    help="Output full detailed results (default).",
)
@click.option(
    "--explain",
    is_flag=True,
    default=False,
    help="Generate a plain-English LLM explanation of the result.",
)
def evaluate_cmd(
    config_path: Path,
    as_json: bool,
    short_output: bool,
    long_output: bool,
    explain: bool,
) -> None:
    """Load data from config (file/mlflow/opik), run offered checks, and output verdict."""
    is_short = _resolve_short_flag(short_output, long_output)
    cfg = EvaluationConfig.from_file(config_path)
    try:
        report = evaluate_from_config(cfg)
    except (ValueError, FileNotFoundError, ImportError) as exc:
        raise click.ClickException(str(exc)) from exc

    explanation_result = _maybe_explain(report, explain)

    if as_json:
        payload = _evaluate_short_dict(report) if is_short else report.model_dump(mode="json")
        if explanation_result is not None:
            explanation_text, explanation_model = explanation_result
            payload["explanation"] = explanation_text
            payload["explanation_model"] = explanation_model
        click.echo(json.dumps(payload, indent=2))
    elif is_short:
        click.echo(_format_evaluate_short(report))
        if explanation_result is not None:
            explanation_text, explanation_model = explanation_result
            click.echo(f"\nExplanation ({explanation_model}):\n{explanation_text}")
    else:
        click.echo(f"Topology:     {report.plan.topology.value}")
        click.echo(f"Scenarios:    {report.plan.scenario_ids}")
        if report.human_panel is not None:
            click.echo("---")
            click.echo(f"Human Panel:  {report.human_panel.reason}")
        if report.overall is not None:
            click.echo("---")
            click.echo(_format_summary(report.overall))
        if report.unpaired is not None:
            click.echo("---")
            click.echo(_format_unpaired_summary(report.unpaired))
        if report.slices is not None:
            click.echo("---")
            click.echo(f"Slices:       {report.slices.reason}")
        if report.safeguards is not None:
            click.echo("---")
            click.echo(f"Safeguards:   {report.safeguards.reason}")
        click.echo("---")
        click.echo(f"Final Verdict: {report.verdict.value}")
        if report.unsupported_scenarios:
            click.echo(f"Pending impl:  scenarios {report.unsupported_scenarios}")
        if explanation_result is not None:
            explanation_text, explanation_model = explanation_result
            click.echo(f"\nExplanation ({explanation_model}):\n{explanation_text}")

    raise SystemExit(0 if report.verdict is GateVerdict.SHIP else 1)
