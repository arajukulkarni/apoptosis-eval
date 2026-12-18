"""Minimal OpenAI-compatible HTTP client and .env config loader using stdlib only."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from pydantic import BaseModel

DEFAULT_SYSTEM_PROMPT = (
    "You are an ML/AI release-gating assistant. Explain the statistical evaluation "
    "result clearly and concisely in plain English for an engineering team, highlighting "
    "the SHIP / DO NOT SHIP verdict, key metrics, and any failed safeguards or regressed slices."
)


def _parse_dotenv(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE pairs from a .env file without external dependencies."""
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        if key:
            values[key] = value
    return values


class LLMConfig(BaseModel):
    """Configuration for an OpenAI-compatible chat completions endpoint."""

    api_key: str
    base_url: str
    model: str
    timeout_seconds: float = 30.0

    @classmethod
    def from_env(cls, env_path: str | Path | None = ".env") -> LLMConfig:
        """Load LLM config from os.environ, falling back to a .env file."""
        dotenv_values: dict[str, str] = {}
        if env_path is not None:
            path = Path(env_path)
            if path.is_file():
                dotenv_values = _parse_dotenv(path)

        def _get(key: str) -> str | None:
            val = os.environ.get(key)
            if val:
                return val
            fallback = dotenv_values.get(key)
            return fallback if fallback else None

        api_key = _get("LLM_API_KEY")
        base_url = _get("LLM_BASE_URL")
        model = _get("LLM_MODEL")

        missing = [
            name
            for name, val in (
                ("LLM_API_KEY", api_key),
                ("LLM_BASE_URL", base_url),
                ("LLM_MODEL", model),
            )
            if not val
        ]
        if missing:
            raise ValueError(
                "Missing required LLM configuration: "
                f"{', '.join(missing)}. Set them in the environment or .env file."
            )

        assert api_key is not None and base_url is not None and model is not None
        return cls(api_key=api_key, base_url=base_url, model=model)


class ChatCompletionResult(BaseModel):
    """Response content and resolved model identifier from a chat completion call."""

    content: str
    model: str


def chat_completion_with_metadata(
    prompt: str,
    *,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    config: LLMConfig | None = None,
) -> ChatCompletionResult:
    """Call /chat/completions and return both assistant text and resolved model name."""
    cfg = config if config is not None else LLMConfig.from_env()
    url = f"{cfg.base_url.rstrip('/')}/chat/completions"

    messages: list[dict[str, str]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    payload = json.dumps({"model": cfg.model, "messages": messages}).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg.api_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=cfg.timeout_seconds) as response:
            raw_body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace") if exc.fp else str(exc)
        raise RuntimeError(f"LLM API request failed with HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise OSError(f"LLM API connection failed: {exc.reason}") from exc

    data = json.loads(raw_body)
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(
            "Unexpected LLM API response format: missing choices[0].message.content"
        ) from exc

    if not isinstance(content, str):
        raise RuntimeError("Unexpected LLM API response format: message content is not a string")

    raw_model = data.get("model")
    resolved_model = raw_model if isinstance(raw_model, str) and raw_model.strip() else cfg.model
    return ChatCompletionResult(content=content.strip(), model=resolved_model)


def chat_completion(
    prompt: str,
    *,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    config: LLMConfig | None = None,
) -> str:
    """Call an OpenAI-compatible /chat/completions endpoint and return the assistant text."""
    return chat_completion_with_metadata(
        prompt,
        system_prompt=system_prompt,
        config=config,
    ).content
