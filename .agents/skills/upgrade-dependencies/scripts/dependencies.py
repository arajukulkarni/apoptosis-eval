from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from inventory import InventoryError, discover
from metadata import MetadataClient, PrerequisiteError, assess
from verification import verify

SCHEMA_VERSION = 1
COOLDOWN = timedelta(days=7)


def _timestamp(value: str | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError("--now must be an ISO-8601 timestamp") from error
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError("--now must be timezone-aware UTC")
    return parsed.astimezone(UTC)


def _root(script: Path, explicit: str | None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if not root.is_dir():
            raise ValueError(f"root is not a directory: {root}")
        return root
    for candidate in script.resolve().parents:
        if (candidate / "pyproject.toml").is_file() and (candidate / "uv.lock").is_file():
            return candidate
    raise ValueError("could not locate project root (expected pyproject.toml and uv.lock)")


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("command", choices=("inventory", "check", "verify"))
    result.add_argument("--json", action="store_true", help="emit a deterministic JSON report")
    result.add_argument("--root", help="project root (primarily for isolated fixtures)")
    result.add_argument("--now", help="shared UTC run start time; future values require synthetic metadata mode")
    result.add_argument(
        "--metadata-base-url",
        help="metadata endpoint override; HTTP is accepted only for loopback fixtures",
    )
    return result


def _emit(report: dict[str, Any], json_output: bool) -> None:
    if json_output:
        print(json.dumps(report, sort_keys=True, indent=2))
        return
    print(
        f"{report['command']}: {report['outcome']} "
        f"(discovery {report['discovery_status']}, verification {report['verification_status']}, cutoff {report['cutoff']})"
    )
    for item in report.get("findings", []):
        print(f"{item.get('severity', 'info')}: {item.get('message', item)}")
    for item in report.get("results", []):
        print(f"{item.get('status', 'unknown')}: {item.get('name', item)}")


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    started: datetime | None = None
    try:
        started = _timestamp(args.now)
        if not args.metadata_base_url and started > datetime.now(UTC):
            raise ValueError("--now may not be in the future in production mode")
        root = _root(Path(__file__), args.root)
        cutoff = started - COOLDOWN
        report: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "command": args.command,
            "started_at": started.isoformat().replace("+00:00", "Z"),
            "cutoff": cutoff.isoformat().replace("+00:00", "Z"),
            "outcome": "pass",
            "metadata_mode": "synthetic_fixture" if args.metadata_base_url else "production",
            "discovery_status": "not_run",
            "verification_status": "not_run",
            "inventory": None,
            "findings": [],
            "results": [],
        }
        inventory = discover(root)
        report["inventory"] = inventory
        report["discovery_status"] = "incomplete" if any(
            item.get("code") == "tree_traversal_failed" for item in inventory["findings"]
        ) else "complete"
        if args.command == "inventory":
            report["findings"] = list(inventory["findings"])
        else:
            client = MetadataClient(args.metadata_base_url, started)
            results, findings = assess(inventory, client, started, cutoff)
            report["results"] = results
            report["findings"] = [*inventory["findings"], *findings]
            if any(item.get("severity") == "blocker" for item in report["findings"]):
                report["outcome"] = "blocked"
            report["verification_status"] = report["outcome"]
        if args.command == "verify":
            verification_report = verify(root, inventory, results, report["findings"])
            report["verification"] = verification_report
            report["verification_status"] = verification_report["outcome"]
            report["findings"].extend(verification_report["findings"])
            if verification_report["outcome"] != "pass":
                report["outcome"] = verification_report["outcome"]
        _emit(report, args.json)
        if args.command == "inventory":
            return 0
        return 0 if report["outcome"] == "pass" else 1
    except (InventoryError, ValueError, OSError, PrerequisiteError, KeyError, TypeError, IndexError) as error:
        timestamp = started or datetime.now(UTC)
        cutoff = timestamp - COOLDOWN
        report = {
            "schema_version": SCHEMA_VERSION,
            "command": args.command,
            "started_at": timestamp.isoformat().replace("+00:00", "Z"),
            "cutoff": cutoff.isoformat().replace("+00:00", "Z"),
            "outcome": "blocked" if isinstance(error, PrerequisiteError) else "error",
            "metadata_mode": "synthetic_fixture" if args.metadata_base_url else "production",
            "discovery_status": "failed" if isinstance(error, InventoryError) else "not_run",
            "verification_status": "not_run",
            "inventory": None,
            "findings": [{"severity": "blocker" if isinstance(error, PrerequisiteError) else "error", "code": "prerequisite_missing" if isinstance(error, PrerequisiteError) else "input_error", "message": str(error)}],
            "results": [],
        }
        _emit(report, args.json)
        return 1 if isinstance(error, PrerequisiteError) else 2


if __name__ == "__main__":
    raise SystemExit(main())
