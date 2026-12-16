#!/usr/bin/env python3
"""Deterministic health check for the MCP-free work tracking toolchain: Timi, Jira,
Outlook (published calendar), and GitHub (`gh` CLI).

Checks, per integration: required files/scripts exist -> .env has the
required variables filled in -> (unless --offline) a live authenticated
call actually succeeds. Prints a clear pass/fail line with a remediation
hint for each, and exits non-zero if anything failed (safe for scripting/CI).

Usage:
  python3 validate.py             # full check, including live auth calls
  python3 validate.py --offline   # only check files/env vars, no network calls
"""

from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
import types
import urllib.error
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).parent

PASS, FAIL, SKIP = "OK", "FAIL", "SKIP"


class Result:
    def __init__(self, name: str, status: str, detail: str = ""):
        self.name = name
        self.status = status
        self.detail = detail


def _load_module(module_name: str, file_path: Path) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def _read_env_file(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        env[key.strip()] = value.strip()
    return env


def check_python() -> Result:
    version = sys.version.split()[0]
    if sys.version_info >= (3, 9):
        return Result("Python", PASS, version)
    return Result("Python", FAIL, f"{version} - need >= 3.9 for these scripts")


def check_github(offline: bool) -> Result:
    gh_path = shutil.which("gh")
    if not gh_path:
        return Result(
            "GitHub (gh CLI)", FAIL,
            "`gh` not found on PATH. Install from https://cli.github.com/, "
            "or use `git`/`curl` directly with GH_TOKEN/GITHUB_TOKEN.",
        )
    if offline:
        return Result("GitHub (gh CLI)", SKIP, f"found at {gh_path} - auth not checked (--offline)")

    try:
        proc = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True, timeout=15)
    except Exception as e:
        return Result("GitHub (gh CLI)", FAIL, f"failed to run `gh auth status`: {e}")

    if proc.returncode == 0:
        lines = [l.strip() for l in (proc.stdout + proc.stderr).splitlines() if l.strip()]
        return Result("GitHub (gh CLI)", PASS, lines[0] if lines else "authenticated")
    return Result(
        "GitHub (gh CLI)", FAIL,
        "not authenticated. Run `gh auth login`, or set GH_TOKEN/GITHUB_TOKEN.",
    )


def check_timi(offline: bool) -> Result:
    timi_dir = BASE_DIR / "timi"
    client_path = timi_dir / "timi_client.py"
    env_path = timi_dir / ".env"

    if not client_path.exists():
        return Result("Timi", FAIL, f"missing {client_path} - was .agents/skills/work-tracking/timi/ deleted or not checked out?")

    env = _read_env_file(env_path)
    email, token = env.get("TIMI_EMAIL", ""), env.get("TIMI_TOKEN", "")
    if not email or not token:
        return Result(
            "Timi", FAIL,
            f"TIMI_EMAIL/TIMI_TOKEN not set in {env_path}. "
            "Copy .env.example and fill in from your Timi user profile.",
        )

    if offline:
        return Result("Timi", SKIP, "credentials present - not verified live (--offline)")

    try:
        module = _load_module("work_tracking_timi_client", client_path)
        projects = module.get("/projects.json")
    except Exception:
        return Result(
            "Timi", FAIL,
            "credentials present but the API call failed. "
            "TIMI_TOKEN may be wrong/expired.",
        )
    return Result("Timi", PASS, f"authenticated, {len(projects)} project(s) visible")


def check_jira(offline: bool) -> Result:
    jira_dir = BASE_DIR / "jira"
    client_path = jira_dir / "jira_client.py"
    env_path = jira_dir / ".env"

    if not client_path.exists():
        return Result("Jira", FAIL, f"missing {client_path} - was .agents/skills/work-tracking/jira/ deleted or not checked out?")

    env = _read_env_file(env_path)
    email, token = env.get("JIRA_EMAIL", ""), env.get("JIRA_API_TOKEN", "")
    if not email or not token:
        return Result(
            "Jira", FAIL,
            f"JIRA_EMAIL/JIRA_API_TOKEN not set in {env_path}. Copy .env.example and create a "
            "token at https://id.atlassian.com/manage-profile/security/api-tokens",
        )

    if offline:
        return Result("Jira", SKIP, "credentials present - not verified live (--offline)")

    try:
        module = _load_module("work_tracking_jira_client", client_path)
        module.whoami()
    except Exception:
        return Result(
            "Jira", FAIL,
            "credentials present but the API call failed. "
            "Check JIRA_API_TOKEN is still valid and JIRA_SITE_URL is correct.",
        )
    return Result("Jira", PASS, "authentication verified")


def check_outlook(offline: bool) -> Result:
    outlook_dir = BASE_DIR / "outlook"
    script_path = outlook_dir / "fetch_calendar.py"
    env_path = outlook_dir / ".env"

    if not script_path.exists():
        return Result("Outlook Calendar", FAIL, f"missing {script_path} - was .agents/skills/work-tracking/outlook/ deleted or not checked out?")

    env = _read_env_file(env_path)
    url = env.get("OUTLOOK_ICS_URL", "")
    if not url:
        return Result(
            "Outlook Calendar", FAIL,
            f"OUTLOOK_ICS_URL not set in {env_path}. In Outlook: Calendar settings -> "
            "Shared calendars -> Publish a calendar -> copy the ICS link.",
        )

    if offline:
        return Result("Outlook Calendar", SKIP, "URL present - not verified live (--offline)")

    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            head = resp.read(64).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return Result(
            "Outlook Calendar", FAIL,
            f"HTTP {e.code} fetching ICS URL. The published link may have been revoked/unpublished.",
        )
    except Exception:
        return Result("Outlook Calendar", FAIL, "could not fetch ICS URL. Check the published link and network connectivity.")

    if "BEGIN:VCALENDAR" not in head:
        return Result(
            "Outlook Calendar", FAIL,
            "URL responded but doesn't look like an ICS feed (no BEGIN:VCALENDAR in body).",
        )
    return Result("Outlook Calendar", PASS, "ICS feed reachable and well-formed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--offline", action="store_true", help="skip live network/auth calls; only check files/env vars")
    args = parser.parse_args()

    checks = [
        check_python(),
        check_github(args.offline),
        check_timi(args.offline),
        check_jira(args.offline),
        check_outlook(args.offline),
    ]

    name_width = max(len(c.name) for c in checks)
    for c in checks:
        print(f"[{c.status:^4}] {c.name:<{name_width}}  {c.detail}")

    failed = [c for c in checks if c.status == FAIL]
    print()
    if failed:
        print(f"{len(failed)} check(s) failed.")
        sys.exit(1)
    print("All checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
