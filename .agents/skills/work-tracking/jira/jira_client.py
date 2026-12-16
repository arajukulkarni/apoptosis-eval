"""Minimal client for the Jira Cloud REST API (v2 - accepts plain-text
description, unlike v3's ADF-only fields).

Auth: HTTP Basic, "<email>:<api_token>" (same account-token model Timi uses).
Credentials are read from .env (JIRA_EMAIL, JIRA_API_TOKEN, JIRA_SITE_URL)
next to this file.
"""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ENV_PATH = Path(__file__).parent / ".env"
DEFAULT_SITE_URL = "https://jumbo-supermarkten.atlassian.net"


def validate_description(description: str) -> None:
    """Reject likely accidentally escaped newlines before sending Jira text."""
    if re.search(r"\\[rn]", description):
        raise ValueError(
            "Description contains literal escaped newline characters (\\n or \\r). "
            "Pass actual line breaks for REST v2 text, or use Jira REST v3 with "
            "the ADF helpers in adf.py for formatted descriptions."
        )


class JiraError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"Jira API error {status}: {body}")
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


def _config() -> tuple[str, str, str]:
    env = _load_env()
    email = env.get("JIRA_EMAIL", "")
    token = env.get("JIRA_API_TOKEN", "")
    site_url = env.get("JIRA_SITE_URL", DEFAULT_SITE_URL).rstrip("/")
    if not email or not token:
        raise RuntimeError(
            f"Missing JIRA_EMAIL/JIRA_API_TOKEN. Fill them in at {ENV_PATH}"
        )
    return email, token, site_url


def request(method: str, path: str, params: dict | None = None, json_body: dict | None = None) -> dict:
    """Call the Jira REST API (v2). `path` should start with /rest/api/2/..."""
    email, token, site_url = _config()

    url = f"{site_url}{path}"
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"

    body_bytes = None
    if json_body is not None:
        body_bytes = json.dumps(json_body).encode("utf-8")

    req = urllib.request.Request(url, data=body_bytes, method=method)
    basic = base64.b64encode(f"{email}:{token}".encode()).decode()
    req.add_header("Authorization", f"Basic {basic}")
    req.add_header("Accept", "application/json")
    if body_bytes is not None:
        req.add_header("Content-Type", "application/json")

    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        raise JiraError(e.code, e.read().decode("utf-8", "replace")) from e

    return json.loads(raw) if raw else {}


def get(path: str, params: dict | None = None) -> dict:
    return request("GET", path, params=params)


def post(path: str, json_body: dict) -> dict:
    return request("POST", path, json_body=json_body)


def put(path: str, json_body: dict) -> dict:
    return request("PUT", path, json_body=json_body)


def whoami() -> dict:
    return get("/rest/api/2/myself")
