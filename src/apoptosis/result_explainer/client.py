"""Minimal OpenAI-compatible HTTP client and .env config loader using stdlib only."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from pydantic import BaseModel

DEFAULT_SYSTEM_PROMPT = (
    "You are an ML/AI release-gating assistant. Explain the statistical evaluation "
    "result clearly and concisely in plain English for an engineering team, highlighting "
    "the SHIP / DO NOT SHIP verdict, key metrics, and any failed safeguards or regressed slices."
)


class LLMConfig(BaseModel):
    """Configuration for an OpenAI-compatible chat completions endpoint."""

    api_key: str
    base_url: str
    model: str
    timeout_seconds: float = 30.0

    @staticmethod
    def _parse_env_file(path: Path) -> dict[str, str]:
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

    @staticmethod
    def _resolve_env_value(key: str, dotenv_values: dict[str, str]) -> str | None:
        """Resolve a configuration value from os.environ or .env fallback."""
        val = os.environ.get(key)
        if val:
            return val
        fallback = dotenv_values.get(key)
        return fallback if fallback else None

    @classmethod
    def from_env(cls, env_path: str | Path | None = ".env") -> LLMConfig:
        """Load LLM config from os.environ, falling back to a .env file."""
        dotenv_values: dict[str, str] = {}
        if env_path is not None:
            path = Path(env_path)
            if path.is_file():
                dotenv_values = cls._parse_env_file(path)

        api_key = cls._resolve_env_value("LLM_API_KEY", dotenv_values)
        base_url = cls._resolve_env_value("LLM_BASE_URL", dotenv_values)
        model = cls._resolve_env_value("LLM_MODEL", dotenv_values)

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


class LLMClient:
    """Minimal OpenAI-compatible HTTP client for /chat/completions."""

    def __init__(
        self,
        config: LLMConfig | None = None,
        *,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> None:
        """Initialize the client with an LLMConfig and default system prompt."""
        self.config = config if config is not None else LLMConfig.from_env()
        self.system_prompt = system_prompt

    def _build_payload(self, prompt: str, *, system_prompt: str | None = None) -> bytes:
        """Serialize the chat completion request payload to UTF-8 JSON bytes."""
        resolved_system = self.system_prompt if system_prompt is None else system_prompt
        messages: list[dict[str, str]] = []
        if resolved_system:
            messages.append({"role": "system", "content": resolved_system})
        messages.append({"role": "user", "content": prompt})
        return json.dumps({"model": self.config.model, "messages": messages}).encode("utf-8")

    def _send_request(self, payload: bytes) -> dict[str, Any]:
        """POST JSON payload to /chat/completions and return parsed JSON response."""
        url = f"{self.config.base_url.rstrip('/')}/chat/completions"
        request = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.config.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout_seconds) as response:
                raw_body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace") if exc.fp else str(exc)
            raise RuntimeError(f"LLM API request failed with HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise OSError(f"LLM API connection failed: {exc.reason}") from exc
        return dict(json.loads(raw_body))

    def _parse_response(self, data: dict[str, Any]) -> ChatCompletionResult:
        """Extract assistant content and resolved model identifier from API JSON."""
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(
                "Unexpected LLM API response format: missing choices[0].message.content"
            ) from exc

        if not isinstance(content, str):
            raise RuntimeError(
                "Unexpected LLM API response format: message content is not a string"
            )

        raw_model = data.get("model")
        resolved_model = (
            raw_model if isinstance(raw_model, str) and raw_model.strip() else self.config.model
        )
        return ChatCompletionResult(content=content.strip(), model=resolved_model)

    def complete_with_metadata(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
    ) -> ChatCompletionResult:
        """Call /chat/completions and return both assistant text and resolved model."""
        payload = self._build_payload(prompt, system_prompt=system_prompt)
        data = self._send_request(payload)
        return self._parse_response(data)

    def complete(self, prompt: str, *, system_prompt: str | None = None) -> str:
        """Call /chat/completions and return the assistant text."""
        return self.complete_with_metadata(prompt, system_prompt=system_prompt).content


def chat_completion_with_metadata(
    prompt: str,
    *,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    config: LLMConfig | None = None,
) -> ChatCompletionResult:
    """Call /chat/completions and return both assistant text and resolved model name."""
    return LLMClient(config, system_prompt=system_prompt).complete_with_metadata(prompt)


def chat_completion(
    prompt: str,
    *,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    config: LLMConfig | None = None,
) -> str:
    """Call an OpenAI-compatible /chat/completions endpoint and return the assistant text."""
    return LLMClient(config, system_prompt=system_prompt).complete(prompt)
