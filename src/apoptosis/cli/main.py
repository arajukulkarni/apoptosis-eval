"""Command-line interface for apoptosis release-gating checks."""

from __future__ import annotations

import json
from pathlib import Path

import click
import numpy as np
import pandas as pd  # type: ignore[import-untyped]
import yaml

from apoptosis.checks.paired import run_human_annotation_test as compare_with_human_annotations
from apoptosis.checks.paired import run_paired_comparison_test as compare_paired_scores
from apoptosis.checks.unpaired import UnpairedComparisonResult
from apoptosis.config import EvaluationConfig
from apoptosis.evaluation import EvaluationReport, evaluate_from_config, summarize_plan
from apoptosis.evaluation.scoring import score_model_column, score_pairwise_human
from apoptosis.loaders import load_dataframe
from apoptosis.models import ComparisonConfig, ComparisonResult, GateVerdict
from apoptosis.result_explainer import explain_result_with_model
from apoptosis.stats.power import compute_required_sample_size


def _exit_code_for_verdict(verdict: GateVerdict) -> int:
    """Map GateVerdict to CLI exit code (SHIP=0, DO_NOT_SHIP=1, INCONCLUSIVE=3)."""
    if verdict is GateVerdict.SHIP:
        return 0
    if verdict is GateVerdict.INCONCLUSIVE:
        return 3
    return 1


_CLI_USAGE_ERRORS = (
    ValueError,
    FileNotFoundError,
    ImportError,
    NotImplementedError,
    yaml.YAMLError,
)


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


class ReportFormatter:
    """Formats comparison and evaluation reports for terminal text or JSON output."""

    @staticmethod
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
            f"MDE:              {res.mde:.6f}",
        ]
        for warning in res.warnings:
            lines.append(f"Warning:          {warning}")
        return "\n".join(lines)

    @staticmethod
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
            f"MDE:              {res.mde:.6f}",
        ]
        for warning in res.warnings:
            lines.append(f"Warning:          {warning}")
        return "\n".join(lines)

    @staticmethod
    def _format_compare_short(res: ComparisonResult) -> str:
        """Render a concise summary for compare --short."""
        line = (
            f"Verdict: {res.verdict.value} "
            f"(mean_diff={res.mean_diff:+.4f}, p={res.p_value:.4f}, "
            f"dz={res.cohens_dz:.4f}, mde={res.mde:.4f})"
        )
        if not res.warnings:
            return line
        return "\n".join([line, *(f"Warning: {w}" for w in res.warnings)])

    @staticmethod
    def _compare_short_dict(res: ComparisonResult) -> dict[str, object]:
        """Build compact JSON payload for compare --short --json."""
        payload: dict[str, object] = {
            "verdict": res.verdict.value,
            "metric_name": res.metric_name,
            "n": res.n,
            "mean_diff": res.mean_diff,
            "p_value": res.p_value,
            "cohens_dz": res.cohens_dz,
            "mde": res.mde,
            "reason": res.reason,
        }
        if res.warnings:
            payload["warnings"] = res.warnings
        return payload

    @staticmethod
    def _format_evaluate_short(report: EvaluationReport) -> str:
        """Render key-result lines for evaluate --short."""
        lines = [f"Verdict:    {report.verdict.value}", f"Scenarios:  {report.plan.scenario_ids}"]
        if report.human_panel is not None:
            hp = report.human_panel
            outlier_str = f", outliers={hp.outlier_raters}" if hp.outlier_raters else ""
            lines.append(
                f"Human Panel: {hp.verdict.value} "
                f"({hp.primary_agreement_metric}={hp.primary_agreement_score:.4f}{outlier_str})"
            )
        if report.overall is not None:
            ov = report.overall
            lines.append(
                f"Primary:    {ov.verdict.value} "
                f"(mean_diff={ov.mean_diff:+.4f}, p={ov.p_value:.4f}, "
                f"dz={ov.cohens_dz:.4f}, mde={ov.mde:.4f})"
            )
        if report.unpaired is not None:
            up = report.unpaired
            lines.append(
                f"Unpaired:   {up.verdict.value} "
                f"(n={up.n_champion}/{up.n_challenger}, "
                f"mean_diff={up.mean_diff:+.4f}, p={up.p_value:.4f}, "
                f"d={up.cohens_d:.4f}, mde={up.mde:.4f})"
            )
        if report.slices is not None:
            lines.append(
                f"Slices:     {report.slices.verdict.value} "
                f"(regressed={report.slices.regressed_slices})"
            )
            for s in report.slices.slices:
                note_suffix = f"  <- {s.note}" if s.note else ""
                lines.append(
                    f"  slice={s.slice_name}  n={s.result.n}  "
                    f"mean_diff={s.result.mean_diff:+.4f}  MDE={s.mde:.4f}  "
                    f"[{s.verdict.value}]{note_suffix}"
                )
        if report.safeguards is not None:
            lines.append(
                f"Safeguards: {report.safeguards.verdict.value} "
                f"(failed={report.safeguards.failed_safeguards})"
            )
        for warning in report.warnings:
            lines.append(f"Warning:    {warning}")
        return "\n".join(lines)

    @classmethod
    def _format_evaluate_long(cls, report: EvaluationReport) -> str:
        """Render full multi-section text report for evaluate --long."""
        lines = [
            f"Topology:     {report.plan.topology.value}",
            f"Scenarios:    {report.plan.scenario_ids}",
        ]
        if report.human_panel is not None:
            lines.extend(["---", f"Human Panel:  {report.human_panel.reason}"])
        if report.overall is not None:
            lines.extend(["---", cls._format_summary(report.overall)])
        if report.unpaired is not None:
            lines.extend(["---", cls._format_unpaired_summary(report.unpaired)])
        if report.slices is not None:
            lines.extend(["---", f"Slices:       {report.slices.reason}"])
            for s in report.slices.slices:
                note_suffix = f"  <- {s.note}" if s.note else ""
                lines.append(
                    f"  slice={s.slice_name}  n={s.result.n}  "
                    f"mean_diff={s.result.mean_diff:+.4f}  MDE={s.mde:.4f}  "
                    f"[{s.verdict.value}]{note_suffix}"
                )
        if report.safeguards is not None:
            lines.extend(["---", f"Safeguards:   {report.safeguards.reason}"])
        lines.extend(["---", f"Final Verdict: {report.verdict.value}"])
        for warning in report.warnings:
            lines.append(f"Warning:       {warning}")
        if report.unsupported_scenarios:
            lines.append(f"Pending impl:  scenarios {report.unsupported_scenarios}")
        return "\n".join(lines)

    @staticmethod
    def _evaluate_short_dict(report: EvaluationReport) -> dict[str, object]:
        """Build compact JSON payload for evaluate --short --json."""
        payload: dict[str, object] = {
            "verdict": report.verdict.value,
            "reason": report.reason,
            "scenario_ids": report.plan.scenario_ids,
        }
        if report.human_panel is not None:
            hp = report.human_panel
            panel: dict[str, object] = {
                "verdict": hp.verdict.value,
                "primary_agreement_metric": hp.primary_agreement_metric,
                "primary_agreement_score": hp.primary_agreement_score,
            }
            if hp.outlier_raters:
                panel["outlier_raters"] = hp.outlier_raters
            payload["human_panel"] = panel
        if report.overall is not None:
            ov = report.overall
            payload["primary"] = {
                "verdict": ov.verdict.value,
                "mean_diff": ov.mean_diff,
                "p_value": ov.p_value,
                "cohens_dz": ov.cohens_dz,
                "mde": ov.mde,
            }
        if report.unpaired is not None:
            up = report.unpaired
            payload["unpaired"] = {
                "verdict": up.verdict.value,
                "n_champion": up.n_champion,
                "n_challenger": up.n_challenger,
                "mean_diff": up.mean_diff,
                "p_value": up.p_value,
                "cohens_d": up.cohens_d,
                "mde": up.mde,
            }
        if report.slices is not None:
            payload["slices"] = {
                "verdict": report.slices.verdict.value,
                "regressed_slices": report.slices.regressed_slices,
                "inconclusive_slices": report.slices.inconclusive_slices,
                "slice_details": [
                    {
                        "slice_name": s.slice_name,
                        "n": s.result.n,
                        "mean_diff": s.result.mean_diff,
                        "mde": s.mde,
                        "verdict": s.verdict.value,
                    }
                    for s in report.slices.slices
                ],
            }
        if report.safeguards is not None:
            payload["safeguards"] = {
                "verdict": report.safeguards.verdict.value,
                "failed_safeguards": report.safeguards.failed_safeguards,
                "inconclusive_safeguards": report.safeguards.inconclusive_safeguards,
            }
        if report.warnings:
            payload["warnings"] = report.warnings
        if report.unsupported_scenarios:
            payload["unsupported_scenarios"] = report.unsupported_scenarios
        return payload

    @classmethod
    def emit(
        cls,
        report: EvaluationReport | ComparisonResult,
        *,
        as_json: bool,
        is_short: bool,
        explanation: tuple[str, str] | None,
    ) -> None:
        """Emit formatted JSON or text output (plus optional explanation) to stdout."""
        if as_json:
            if isinstance(report, ComparisonResult):
                payload = (
                    cls._compare_short_dict(report)
                    if is_short
                    else report.model_dump(mode="json")
                )
            else:
                payload = (
                    cls._evaluate_short_dict(report)
                    if is_short
                    else report.model_dump(mode="json")
                )
            if explanation is not None:
                payload["explanation"] = explanation[0]
                payload["explanation_model"] = explanation[1]
            click.echo(json.dumps(payload, indent=2))
            return

        if isinstance(report, ComparisonResult):
            text = (
                cls._format_compare_short(report) if is_short else cls._format_summary(report)
            )
        else:
            text = (
                cls._format_evaluate_short(report)
                if is_short
                else cls._format_evaluate_long(report)
            )
        click.echo(text)
        if explanation is not None:
            click.echo(f"\nExplanation ({explanation[1]}):\n{explanation[0]}")


class CompareCommandRunner:
    """Handles config resolution, mode detection, and scoring for the compare CLI command."""

    def __init__(
        self,
        *,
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
    ) -> None:
        """Store CLI parameters for executing a paired comparison."""
        self.input_path = input_path
        self.champion_col = champion_col
        self.challenger_col = challenger_col
        self.annotation_col = annotation_col
        self.mode = mode
        self.config_path = config_path
        self.alpha = alpha
        self.n_bootstrap = n_bootstrap
        self.min_effect_size = min_effect_size
        self.min_mean_diff = min_mean_diff
        self.lower_is_better = lower_is_better
        self.seed = seed

    def _build_config(self, ctx: click.Context) -> ComparisonConfig:
        """Merge optional config file defaults with explicit CLI flags."""
        try:
            base = (
                ComparisonConfig.from_file(self.config_path)
                if self.config_path
                else ComparisonConfig()
            )
        except _CLI_USAGE_ERRORS as exc:
            raise click.UsageError(str(exc)) from exc

        def is_cli(param: str) -> bool:
            """Return True if param was explicitly passed on the command line."""
            return ctx.get_parameter_source(param) is click.core.ParameterSource.COMMANDLINE

        return ComparisonConfig(
            metric_name=base.metric_name,
            alpha=self.alpha if is_cli("alpha") else base.alpha,
            n_bootstrap=self.n_bootstrap if is_cli("n_bootstrap") else base.n_bootstrap,
            min_effect_size=(
                self.min_effect_size if is_cli("min_effect_size") else base.min_effect_size
            ),
            min_mean_diff=self.min_mean_diff if is_cli("min_mean_diff") else base.min_mean_diff,
            higher_is_better=(
                (not self.lower_is_better) if is_cli("lower_is_better") else base.higher_is_better
            ),
            seed=self.seed if is_cli("seed") else base.seed,
        )

    def _resolve_mode(self, df: pd.DataFrame) -> str:
        """Resolve 'auto' mode into 'scores', 'exact-match', or 'pairwise'."""
        selected = self.mode.lower()
        if selected != "auto":
            return selected

        has_outputs = self.champion_col in df.columns and self.challenger_col in df.columns
        has_annotation = self.annotation_col in df.columns

        if has_outputs and not has_annotation:
            return "scores"
        if has_outputs and has_annotation:
            both_numeric = pd.api.types.is_numeric_dtype(
                df[self.champion_col]
            ) and pd.api.types.is_numeric_dtype(df[self.challenger_col])
            return "scores" if both_numeric else "exact-match"
        if has_annotation:
            return "pairwise"
        raise click.UsageError(
            f"Input must contain '{self.champion_col}' & '{self.challenger_col}' "
            f"or '{self.annotation_col}'."
        )

    def _score_and_compare(
        self,
        df: pd.DataFrame,
        cfg: ComparisonConfig,
        selected_mode: str,
    ) -> ComparisonResult:
        """Run the paired comparison test according to the resolved scoring mode."""
        try:
            if selected_mode == "scores":
                if self.champion_col not in df.columns or self.challenger_col not in df.columns:
                    raise click.UsageError(
                        f"Missing '{self.champion_col}' or '{self.challenger_col}' for scores mode."
                    )
                return compare_paired_scores(
                    df[self.champion_col].to_numpy(),
                    df[self.challenger_col].to_numpy(),
                    config=cfg,
                )
            if selected_mode == "exact-match":
                return compare_with_human_annotations(
                    df,
                    champion_col=self.champion_col,
                    challenger_col=self.challenger_col,
                    annotation_col=self.annotation_col,
                    config=cfg,
                )
            return compare_with_human_annotations(
                df[[self.annotation_col]],
                champion_col="__unused_champ__",
                challenger_col="__unused_chal__",
                annotation_col=self.annotation_col,
                config=cfg,
            )
        except ValueError as exc:
            raise click.UsageError(str(exc)) from exc

    def run(self, ctx: click.Context) -> ComparisonResult:
        """Load data, resolve config/mode, and execute the comparison."""
        try:
            df = _load_dataframe(self.input_path)
        except _CLI_USAGE_ERRORS as exc:
            raise click.UsageError(str(exc)) from exc
        cfg = self._build_config(ctx)
        selected_mode = self._resolve_mode(df)
        return self._score_and_compare(df, cfg, selected_mode)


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


@click.group()
def main() -> None:
    """apoptosis: Automated release-gating engine (SHIP, DO NOT SHIP, or INCONCLUSIVE)."""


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
    """Compare Champion versus Challenger with human annotations and output Go/No-Go verdict."""
    is_short = _resolve_short_flag(short_output, long_output)
    result = CompareCommandRunner(
        input_path=input_path,
        champion_col=champion_col,
        challenger_col=challenger_col,
        annotation_col=annotation_col,
        mode=mode,
        config_path=config_path,
        alpha=alpha,
        n_bootstrap=n_bootstrap,
        min_effect_size=min_effect_size,
        min_mean_diff=min_mean_diff,
        lower_is_better=lower_is_better,
        seed=seed,
    ).run(click.get_current_context())
    explanation_result = _maybe_explain(result, explain)
    ReportFormatter.emit(
        result, as_json=as_json, is_short=is_short, explanation=explanation_result
    )
    raise SystemExit(_exit_code_for_verdict(result.verdict))


def _estimate_pilot_sd(cfg: EvaluationConfig) -> float:
    """Estimate pilot std_diff (or single-model std) from the dataset configured in cfg."""
    if cfg.source is None:
        raise ValueError("EvaluationConfig.data.source is required for CLI pilot SD estimation.")
    df = load_dataframe(cfg.source)
    cols = cfg.columns
    human_ref = cols.human_annotation_cols[0] if cols.human_annotation_cols else None
    if cols.champion_col and cols.challenger_col:
        champ_scores = np.asarray(
            score_model_column(df, cols.champion_col, human_ref), dtype=np.float64
        )
        chal_scores = np.asarray(
            score_model_column(df, cols.challenger_col, human_ref), dtype=np.float64
        )
        values = chal_scores - champ_scores
    elif cols.challenger_col or cols.champion_col:
        model_col = cols.challenger_col or cols.champion_col
        assert model_col is not None
        values = np.asarray(score_model_column(df, model_col, human_ref), dtype=np.float64)
    elif human_ref is not None:
        champ_list, chal_list = score_pairwise_human(df[human_ref])
        values = np.asarray(chal_list, dtype=np.float64) - np.asarray(
            champ_list, dtype=np.float64
        )
    else:
        raise ValueError(
            "Cannot estimate pilot SD from config: no model or human annotation columns configured."
        )
    if len(values) < 2:
        raise ValueError("Cannot estimate pilot SD from fewer than 2 samples.")
    return float(np.std(values, ddof=1))


@main.command("plan")
@click.option(
    "--config",
    "-c",
    "config_path",
    required=False,
    default=None,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Path to EvaluationConfig YAML/JSON file (e.g., evaluation_config.yaml).",
)
@click.option(
    "--no-validate-data",
    is_flag=True,
    default=False,
    help="Resolve capabilities from config without loading the data source.",
)
@click.option(
    "--power",
    is_flag=True,
    default=False,
    help="Run statistical power / sample-size planning instead of capability resolution.",
)
@click.option(
    "--target-mde",
    type=float,
    default=0.05,
    show_default=True,
    help="Target Minimum Detectable Effect (MDE) for --power.",
)
@click.option(
    "--n-slices",
    type=int,
    default=1,
    show_default=True,
    help="Number of simultaneous tests / slices for Holm-Bonferroni correction.",
)
@click.option(
    "--sd",
    type=float,
    default=None,
    help="Expected std_diff (or pilot SD). If omitted with --config, estimated from data.",
)
@click.option(
    "--alpha",
    type=float,
    default=0.05,
    show_default=True,
    help="Significance level alpha for --power.",
)
@click.option(
    "--target-power",
    type=float,
    default=0.80,
    show_default=True,
    help="Target statistical power for --power.",
)
@click.option("--json", "as_json", is_flag=True, default=False, help="Output plan as JSON.")
def plan_cmd(
    config_path: Path | None,
    no_validate_data: bool,
    power: bool,
    target_mde: float,
    n_slices: int,
    sd: float | None,
    alpha: float,
    target_power: float,
    as_json: bool,
) -> None:
    """Inspect a YAML config + data source or compute required sample size with --power."""
    if not power and config_path is None:
        raise click.UsageError("Either --config or --power must be provided.")

    if power:
        resolved_sd = sd
        if resolved_sd is None:
            if config_path is None:
                raise click.UsageError("Either --sd or --config is required when using --power.")
            try:
                cfg = EvaluationConfig.from_file(config_path)
                resolved_sd = _estimate_pilot_sd(cfg)
            except _CLI_USAGE_ERRORS as exc:
                raise click.UsageError(str(exc)) from exc

        try:
            required_n_per_slice = compute_required_sample_size(
                target_mde,
                resolved_sd,
                alpha=alpha,
                power=target_power,
                n_tests=n_slices,
            )
        except ValueError as exc:
            raise click.UsageError(str(exc)) from exc

        alpha_effective = alpha / n_slices
        total_n = required_n_per_slice * n_slices

        if as_json:
            payload = {
                "target_mde": target_mde,
                "n_slices": n_slices,
                "sd": resolved_sd,
                "alpha": alpha,
                "alpha_effective": alpha_effective,
                "target_power": target_power,
                "required_n_per_slice": required_n_per_slice,
                "total_n": total_n,
            }
            click.echo(json.dumps(payload, indent=2))
            return

        power_pct = int(round(target_power * 100))
        click.echo(
            f"To detect a drop of {target_mde:.4f} across {n_slices} slice(s) "
            f"at {power_pct}% power (alpha_eff={alpha_effective:.4f}, sd={resolved_sd:.4f}), "
            f"you need ~{required_n_per_slice} items per slice (~{total_n} total)."
        )
        return

    assert config_path is not None
    try:
        cfg = EvaluationConfig.from_file(config_path)
        summary = summarize_plan(cfg, validate_data=not no_validate_data)
    except _CLI_USAGE_ERRORS as exc:
        raise click.UsageError(str(exc)) from exc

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
    try:
        cfg = EvaluationConfig.from_file(config_path)
        report = evaluate_from_config(cfg)
    except _CLI_USAGE_ERRORS as exc:
        raise click.UsageError(str(exc)) from exc

    explanation_result = _maybe_explain(report, explain)
    ReportFormatter.emit(
        report, as_json=as_json, is_short=is_short, explanation=explanation_result
    )
    raise SystemExit(_exit_code_for_verdict(report.verdict))
