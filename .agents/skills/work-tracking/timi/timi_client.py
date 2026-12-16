"""Minimal client for the Timi API (https://timiapp.com/api/documentation).

Auth: X-Api-Key header, formatted as "<email>:<token>".
Credentials are read from .env (TIMI_EMAIL, TIMI_TOKEN) next to this file.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE_URL = "https://timiapp.com/api/v1"
ENV_PATH = Path(__file__).parent / ".env"


class TimiError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"Timi API error {status}: {body}")
        self.status = status
        self.body = body


def _load_env() -> dict:
    env = dict(os.environ)
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            env.setdefault(key.strip(), value.strip())
    return env


def _credentials() -> tuple[str, str]:
    env = _load_env()
    email = env.get("TIMI_EMAIL", "")
    token = env.get("TIMI_TOKEN", "")
    if not email or not token:
        raise RuntimeError(
            f"Missing TIMI_EMAIL/TIMI_TOKEN. Fill them in at {ENV_PATH}"
        )
    return email, token


def request(method: str, path: str, params: dict | None = None, data: dict | None = None) -> dict:
    """Call the Timi API. `params` become the query string, `data` becomes a form-encoded body."""
    email, token = _credentials()

    url = f"{BASE_URL}{path}"
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"

    body_bytes = None
    if data is not None:
        body_bytes = urllib.parse.urlencode(data).encode("utf-8")

    req = urllib.request.Request(url, data=body_bytes, method=method)
    req.add_header("X-Api-Key", f"{email}:{token}")
    req.add_header("Accept", "application/json")
    if body_bytes is not None:
        req.add_header("Content-Type", "application/x-www-form-urlencoded")

    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        raise TimiError(e.code, e.read().decode("utf-8", "replace")) from e

    return json.loads(raw) if raw else {}


def get(path: str, params: dict | None = None) -> dict:
    return request("GET", path, params=params)


def post(path: str, data: dict) -> dict:
    return request("POST", path, data=data)


def patch(path: str, data: dict) -> dict:
    return request("PATCH", path, data=data)
