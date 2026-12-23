"""Tests for apoptosis.result_explainer."""

from __future__ import annotations

import io
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from apoptosis.capabilities import GraderType, ResolvedPlan, Topology
from apoptosis.checks import (
    NonInferiorityReport,
    SafeguardResult,
    SliceComparison,
    SliceReport,
    UnpairedComparisonResult,
)
from apoptosis.evaluation import EvaluationReport
from apoptosis.models import ComparisonResult, GateVerdict
from apoptosis.result_explainer import (
    LLMConfig,
    build_explanation_prompt,
    chat_completion,
    chat_completion_with_metadata,
    explain_result,
    explain_result_with_model,
)


def _sample_comparison_result(verdict: GateVerdict = GateVerdict.SHIP) -> ComparisonResult:
    return ComparisonResult(
        metric_name="exact_match",
        n=50,
        champion_mean=0.72,
        challenger_mean=0.86,
        mean_diff=0.14 if verdict is GateVerdict.SHIP else -0.10,
        std_diff=0.25,
        standard_error=0.035,
        ci_lower=0.07 if verdict is GateVerdict.SHIP else -0.17,
        ci_upper=0.21 if verdict is GateVerdict.SHIP else -0.03,
        confidence_level=0.95,
        p_value=0.002,
        cohens_dz=0.56 if verdict is GateVerdict.SHIP else -0.40,
        significant=True,
        verdict=verdict,
        reason=(
            "Significant improvement."
            if verdict is GateVerdict.SHIP
            else "Regression detected."
        ),
    )


def test_llm_config_from_env_parses_dotenv_and_env_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)

    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "\n".join(
            [
                "# Comment line",
                "",
                'LLM_API_KEY="file-key-123"',
                "LLM_BASE_URL='https://example.test/v1/'",
                "export LLM_MODEL=gpt-4o-mini",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    cfg = LLMConfig.from_env(dotenv)
    assert cfg.api_key == "file-key-123"
    assert cfg.base_url == "https://example.test/v1/"
    assert cfg.model == "gpt-4o-mini"
    assert cfg.timeout_seconds == 30.0

    # os.environ overrides .env
    monkeypatch.setenv("LLM_MODEL", "override-model")
    cfg2 = LLMConfig.from_env(dotenv)
    assert cfg2.model == "override-model"


def test_llm_config_from_env_missing_keys_raises(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)

    dotenv = tmp_path / ".env"
    dotenv.write_text("LLM_API_KEY=only-key\n", encoding="utf-8")

    with pytest.raises(ValueError, match="LLM_BASE_URL.*LLM_MODEL"):
        LLMConfig.from_env(dotenv)


def test_build_explanation_prompt_comparison_result() -> None:
    result = _sample_comparison_result(GateVerdict.SHIP)
    prompt = build_explanation_prompt(result)

    assert "Verdict: SHIP" in prompt
    assert "Scenarios: paired_comparison" in prompt
    assert "mean_diff: +0.140000" in prompt
    assert "p_value: 0.002000" in prompt
    assert "cohens_dz: 0.560000" in prompt
    assert "ci_lower=0.070000" in prompt
    assert "ci_upper=0.210000" in prompt


def test_build_explanation_prompt_evaluation_report_with_safeguards_and_slices() -> None:
    overall = _sample_comparison_result(GateVerdict.SHIP)
    slice_res = _sample_comparison_result(GateVerdict.DO_NOT_SHIP)
    report = EvaluationReport(
        plan=ResolvedPlan(
            topology=Topology.TWO_MODEL_PAIRED,
            graders=[GraderType.SINGLE_HUMAN],
            scenario_ids=[1, 15, 16],
            enabled_checks=["paired_bootstrap_test"],
        ),
        overall=overall,
        slices=SliceReport(
            slices=[
                SliceComparison(
                    slice_name="emea",
                    result=slice_res,
                    adjusted_p_value=0.012,
                    regressed=True,
                )
            ],
            regressed_slices=["emea"],
            verdict=GateVerdict.DO_NOT_SHIP,
            reason="Regressed slices: ['emea'].",
        ),
        safeguards=NonInferiorityReport(
            safeguards=[
                SafeguardResult(
                    name="latency_ms",
                    margin=5.0,
                    higher_is_better=False,
                    n=50,
                    champion_mean=100.0,
                    challenger_mean=112.0,
                    mean_diff=-12.0,
                    std_diff=8.0,
                    standard_error=1.1,
                    ci_lower=-14.2,
                    ci_upper=-9.8,
                    confidence_level=0.95,
                    verdict=GateVerdict.DO_NOT_SHIP,
                    reason="Non-inferiority failed (CI lower=-14.2000 <= -5.0000).",
                )
            ],
            failed_safeguards=["latency_ms"],
            verdict=GateVerdict.DO_NOT_SHIP,
            reason="Failed safeguards: ['latency_ms'].",
        ),
        verdict=GateVerdict.DO_NOT_SHIP,
        reason="Regressed slices and failed safeguards.",
        unsupported_scenarios=[],
    )

    prompt = build_explanation_prompt(report)
    assert "Verdict: DO NOT SHIP" in prompt
    assert "Scenarios: [1, 15, 16]" in prompt
    assert "mean_diff: +0.140000" in prompt
    assert "Failed Safeguards: ['latency_ms']" in prompt
    assert "latency_ms: mean_diff=-12.0000, ci_lower=-14.2000, margin=5.0000" in prompt
    assert "Regressed Slices: ['emea']" in prompt
    assert "emea: mean_diff=-0.1000, adjusted_p_value=0.0120" in prompt


def test_build_explanation_prompt_inconclusive_with_mde_warnings_and_unpaired() -> None:
    overall = _sample_comparison_result(GateVerdict.SHIP).model_copy(
        update={"mde": 0.12, "warnings": ["Sample size n=12 < min_n=30"]}
    )
    slice_res = _sample_comparison_result(GateVerdict.INCONCLUSIVE).model_copy(
        update={"mde": 0.25, "mean_diff": 0.01}
    )
    report = EvaluationReport(
        plan=ResolvedPlan(
            topology=Topology.TWO_MODEL_UNPAIRED,
            graders=[GraderType.SINGLE_HUMAN],
            scenario_ids=[15, 16, 19],
            enabled_checks=["unpaired_bootstrap_test"],
        ),
        overall=overall,
        unpaired=UnpairedComparisonResult(
            metric_name="exact_match",
            n_champion=20,
            n_challenger=20,
            champion_mean=0.70,
            challenger_mean=0.74,
            mean_diff=0.04,
            standard_error=0.05,
            ci_lower=-0.06,
            ci_upper=0.14,
            confidence_level=0.95,
            p_value=0.42,
            cohens_d=0.18,
            significant=False,
            verdict=GateVerdict.DO_NOT_SHIP,
            reason="Not significant.",
            mde=0.15,
            warnings=["Unpaired n=20 < min_n=30"],
        ),
        slices=SliceReport(
            slices=[
                SliceComparison(
                    slice_name="emea",
                    result=slice_res,
                    adjusted_p_value=0.40,
                    regressed=False,
                    mde=0.25,
                    verdict=GateVerdict.INCONCLUSIVE,
                    note="mde=0.2500 > margin=0.0500",
                )
            ],
            regressed_slices=[],
            inconclusive_slices=["emea"],
            verdict=GateVerdict.INCONCLUSIVE,
            reason="Inconclusive slices: ['emea'].",
        ),
        safeguards=NonInferiorityReport(
            safeguards=[
                SafeguardResult(
                    name="latency_ms",
                    margin=5.0,
                    higher_is_better=False,
                    n=12,
                    champion_mean=100.0,
                    challenger_mean=101.0,
                    mean_diff=-1.0,
                    std_diff=6.0,
                    standard_error=1.7,
                    ci_lower=-4.5,
                    ci_upper=2.5,
                    confidence_level=0.95,
                    mde=6.2,
                    verdict=GateVerdict.INCONCLUSIVE,
                    reason="Not enough data to certify non-inferiority.",
                )
            ],
            failed_safeguards=[],
            inconclusive_safeguards=["latency_ms"],
            verdict=GateVerdict.INCONCLUSIVE,
            reason="Inconclusive safeguards: ['latency_ms'].",
        ),
        verdict=GateVerdict.INCONCLUSIVE,
        reason="Insufficient power to certify non-inferiority.",
        unsupported_scenarios=[],
        warnings=["Sample size n=12 < min_n=30"],
    )

    prompt = build_explanation_prompt(report)
    assert "Verdict: INCONCLUSIVE" in prompt
    assert "not enough data / MDE exceeds margin" in prompt
    assert "mde: 0.120000" in prompt
    assert "Unpaired Metrics:" in prompt
    assert "mde: 0.150000" in prompt
    assert "Inconclusive Safeguards: ['latency_ms']" in prompt
    assert "Inconclusive Slices: ['emea']" in prompt
    assert "Sample size n=12 < min_n=30" in prompt


def test_explain_result_calls_urlopen_with_expected_request() -> None:
    cfg = LLMConfig(
        api_key="secret-token",
        base_url="https://api.example.com/v1/",
        model="gpt-4o-mini",
        timeout_seconds=12.5,
    )
    api_response = json.dumps(
        {"choices": [{"message": {"content": "Ship it: challenger improved exact_match."}}]}
    ).encode("utf-8")

    mock_resp = MagicMock()
    mock_resp.__enter__.return_value = io.BytesIO(api_response)
    mock_resp.__exit__.return_value = False

    with patch("urllib.request.urlopen", return_value=mock_resp) as mock_urlopen:
        explanation = explain_result(_sample_comparison_result(), config=cfg)

    assert explanation == "Ship it: challenger improved exact_match."
    assert mock_urlopen.call_count == 1
    req, kwargs = mock_urlopen.call_args.args[0], mock_urlopen.call_args.kwargs
    assert req.full_url == "https://api.example.com/v1/chat/completions"
    assert req.get_header("Authorization") == "Bearer secret-token"
    assert kwargs["timeout"] == 12.5
    sent_body = json.loads(req.data.decode("utf-8"))
    assert sent_body["model"] == "gpt-4o-mini"
    assert sent_body["messages"][1]["role"] == "user"
    assert "Verdict: SHIP" in sent_body["messages"][1]["content"]


def test_explain_result_with_model_reads_response_model_and_falls_back() -> None:
    cfg = LLMConfig(
        api_key="secret-token",
        base_url="https://openrouter.ai/api/v1",
        model="openrouter/free",
    )
    api_response = json.dumps(
        {
            "model": "meta-llama/llama-3.3-70b-instruct:free",
            "choices": [{"message": {"content": "Routed explanation."}}],
        }
    ).encode("utf-8")

    mock_resp = MagicMock()
    mock_resp.__enter__.return_value = io.BytesIO(api_response)
    mock_resp.__exit__.return_value = False

    with patch("urllib.request.urlopen", return_value=mock_resp):
        text, model_used = explain_result_with_model(_sample_comparison_result(), config=cfg)

    assert text == "Routed explanation."
    assert model_used == "meta-llama/llama-3.3-70b-instruct:free"

    # Falls back to cfg.model if response omits "model"
    fallback_response = json.dumps(
        {"choices": [{"message": {"content": "Fallback model."}}]}
    ).encode("utf-8")
    mock_resp2 = MagicMock()
    mock_resp2.__enter__.return_value = io.BytesIO(fallback_response)
    mock_resp2.__exit__.return_value = False

    with patch("urllib.request.urlopen", return_value=mock_resp2):
        meta_res = chat_completion_with_metadata("hi", config=cfg)

    assert meta_res.content == "Fallback model."
    assert meta_res.model == "openrouter/free"


def test_chat_completion_missing_choices_raises_runtime_error() -> None:
    cfg = LLMConfig(api_key="k", base_url="https://api.example.com/v1", model="m")
    mock_resp = MagicMock()
    mock_resp.__enter__.return_value = io.BytesIO(b'{"choices": []}')
    mock_resp.__exit__.return_value = False

    with (
        patch("urllib.request.urlopen", return_value=mock_resp),
        pytest.raises(RuntimeError, match="Unexpected LLM API response format"),
    ):
        chat_completion("hello", config=cfg)
