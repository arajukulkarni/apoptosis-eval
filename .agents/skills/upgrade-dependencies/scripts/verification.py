"""Isolated guarded wheel downloads for artifacts with passing fresh evidence."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def _guard(root: Path) -> Path:
    return root / "scripts" / "dependency_command.py"


def _wheel_targets(filename: str) -> list[dict[str, str]]:
    try:
        from packaging.tags import sys_tags
        from packaging.utils import InvalidWheelFilename, parse_wheel_filename
    except ImportError:
        return []
    try:
        _name, _version, _build, tags = parse_wheel_filename(filename)
    except InvalidWheelFilename:
        return []
    if not tags:
        return []
    try:
        host_tag = next(iter(sys_tags()))
    except (ImportError, StopIteration):
        return []
    host_interpreter = str(host_tag.interpreter)
    host_implementation = next((prefix for prefix in ("cp", "pp", "graalpy", "py") if host_interpreter.startswith(prefix)), "py")
    host_python_version = "".join(character for character in host_interpreter.removeprefix("cp").removeprefix("pp").removeprefix("graalpy").removeprefix("py") if character.isdigit())
    host_target = {
        "platform": str(host_tag.platform),
        "python_version": host_python_version,
        "implementation": host_implementation,
        "abi": str(host_tag.abi),
    }
    targets: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for tag in tags:
        if not all(hasattr(tag, field) for field in ("platform", "interpreter", "abi")):
            continue
        platform = str(tag.platform)
        interpreter = str(tag.interpreter)
        if interpreter == "py2" and host_python_version.startswith("3") and any(str(other.interpreter) == "py3" for other in tags):
            continue
        python_version = "".join(character for character in interpreter.removeprefix("cp").removeprefix("py").removeprefix("pp") if character.isdigit())
        implementation = next((prefix for prefix in ("cp", "pp", "graalpy", "py") if interpreter.startswith(prefix)), "py")
        abi = str(tag.abi)
        if interpreter == "py3" and abi == "none":
            target = {
                **host_target,
                "platform": platform,
                "python_version": host_python_version,
                "implementation": "py",
                "abi": "none",
            }
        else:
            if abi == "abi3" and implementation == "cp" and host_implementation == "cp":
                python_version = max((python_version, host_python_version), key=lambda value: (int(value[0]), int(value[1:])))
            target = {"platform": platform, "python_version": python_version, "implementation": implementation, "abi": abi}
        targets[tuple(target[field] for field in ("platform", "python_version", "implementation", "abi"))] = target
    return [targets[key] for key in sorted(targets)]


def _wheel_target(filename: str) -> dict[str, str] | None:
    """Compatibility wrapper retained for callers/tests of the original helper."""
    targets = _wheel_targets(filename)
    return targets[0] if targets else None


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _lock_key(item: dict[str, Any]) -> str:
    artifacts = sorted(
        [(artifact.get("filename"), artifact.get("sha256"), artifact.get("url"))
         for artifact in item.get("artifacts", []) if isinstance(artifact, dict)],
        key=lambda value: json.dumps(value, sort_keys=True),
    )
    return json.dumps({
        "name": item.get("name"), "version": item.get("version"), "source": item.get("source"),
        "resolution_markers": item.get("resolution_markers", []), "artifacts": artifacts,
    }, sort_keys=True, separators=(",", ":"))


def _occurrences(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    result = []
    for original in sorted(items, key=lambda row: (row.get("normalized_name", ""), row.get("version", ""), json.dumps(row.get("resolution_markers", []), sort_keys=True))):
        item = dict(original)
        base_key = _lock_key(item)
        occurrence = counts[base_key]
        counts[base_key] += 1
        item["lock_key"] = f"{base_key}#{occurrence}"
        result.append(item)
    return result


def _finding(code: str, message: str, **extra: Any) -> dict[str, Any]:
    return {"severity": "blocker", "code": code, "message": message, **extra}


def _security_or_network_stop(findings: list[dict[str, Any]]) -> bool:
    stop_terms = (
        "security", "malware", "network", "request failed", "connection", "timed out", "timeout", "refused", "urlerror",
        "metadata http", "http error", "ssl", "certificate", "dns", "name or service not known", "temporary failure", "max retries",
    )
    stop_codes = {"network_error", "security_error", "malware_detected", "guard_warning"}
    return any(
        item.get("severity") in {"blocker", "error"}
        and (item.get("code") in stop_codes or any(term in f"{item.get('code', '')} {item.get('message', '')}".lower() for term in stop_terms))
        for item in findings
    )


def _security_or_network_output(output: str) -> bool:
    lowered = output.lower()
    terms = (
        "socket firewall", "sfw-free", "malware", "security", "network", "connection", "timed out", "timeout",
        "refused", "blocked", "denied", "ssl", "certificate", "dns", "name or service not known",
        "temporary failure", "max retries", "http 4", "http 5", "http 429", "hash", "digest", "checksum", "integrity",
    )
    return any(term in lowered for term in terms)


def verify(root: Path, inventory: dict[str, Any], results: list[dict[str, Any]], findings: list[dict[str, Any]]) -> dict[str, Any]:
    """Download only fresh eligible public wheels, even when unrelated evidence is incomplete."""
    outcome: dict[str, Any] = {"outcome": "blocked", "results": [], "findings": []}
    locked = _occurrences(inventory.get("python", {}).get("locked", []))

    def blocked_results(reason: str) -> None:
        for item in locked:
            outcome["results"].append({
                "name": item.get("name"), "version": item.get("version"), "lock_key": item.get("lock_key"),
                "status": "not_applicable" if item.get("source") == "workspace" else "blocked", "artifacts": [],
                "reason": "workspace package is not downloaded" if item.get("source") == "workspace" else reason,
                "coverage_gaps": [] if item.get("source") == "workspace" else [reason],
            })

    warnings = [item for item in findings if item.get("severity") == "warning"]
    if warnings:
        outcome["findings"].extend(_finding("check_warning", str(item.get("message", "dependency check warning"))) for item in warnings)
    security_or_network_stop = _security_or_network_stop(findings) or bool(warnings)
    if not _guard(root).is_file():
        outcome["findings"].append(_finding("guard_missing", f"required repository guard is missing: {_guard(root)}"))
        blocked_results("required repository guard is missing")
        return outcome
    if shutil.which("sfw") is None:
        outcome["findings"].append(_finding("sfw_missing", "Socket Firewall Free (sfw) is required; refusing to bootstrap it"))
        blocked_results("Socket Firewall Free is unavailable")
        return outcome
    pip = shutil.which("pip")
    pip3 = shutil.which("pip3") if pip is None else None
    pip_command = "pip" if pip is not None else "pip3" if pip3 is not None else None
    if pip_command is None:
        outcome["findings"].append(_finding("pip_missing", "pip or pip3 is required; refusing to bootstrap either"))
        blocked_results("pip and pip3 are unavailable")
        return outcome

    registry = [item for item in locked if item.get("source") == "registry"]
    registry_results = [item for item in results if item.get("source") == "registry"]
    results_by_key = {item.get("lock_key"): item for item in registry_results if item.get("lock_key")}
    if not results_by_key:
        results_by_key = {(item.get("name"), item.get("version")): item for item in registry_results}
        locked = [{**item, "verification_key": (item.get("name"), item.get("version"))} for item in locked]
        registry = [item for item in locked if item.get("source") == "registry"]
    else:
        locked = [{**item, "verification_key": item.get("lock_key")} for item in locked]
        registry = [item for item in locked if item.get("source") == "registry"]
    registry_sources = {"registry"}
    account = {item.get("verification_key") for item in registry}
    for item in locked:
        key = item.get("verification_key") or (item.get("name"), item.get("version"))
        if item.get("source") == "workspace":
            outcome["results"].append({
                "name": item.get("name"), "version": item.get("version"), "lock_key": item.get("lock_key"),
                "status": "not_applicable", "artifacts": [], "reason": "workspace package is not downloaded",
            })
        elif item.get("source") not in registry_sources:
            outcome["findings"].append(_finding("unsupported_source", f"{item.get('name')} {item.get('version')} is not a public PyPI registry artifact"))
            outcome["results"].append({
                "name": item.get("name"), "version": item.get("version"), "lock_key": item.get("lock_key"),
                "status": "not_attempted" if security_or_network_stop else "coverage_gap", "artifacts": [],
                "reason": "stopped after security or network failure" if security_or_network_stop else None,
                "coverage_gaps": [] if security_or_network_stop else ["non-public PyPI registry artifact is not covered by the pip verifier"],
            })
        elif security_or_network_stop:
            outcome["results"].append({
                "name": item.get("name"), "version": item.get("version"), "lock_key": item.get("lock_key"),
                "status": "not_attempted", "artifacts": [], "reason": "stopped after security or network failure",
                "coverage_gaps": ["stopped after security or network failure"],
            })
        elif item.get("source") in registry_sources and key not in results_by_key:
            outcome["findings"].append(_finding("lock_not_accounted", f"locked occurrence {item.get('name')} {item.get('version')} has no check result"))
        elif item.get("source") in registry_sources and results_by_key[key].get("status") != "pass":
            outcome["findings"].append(_finding("lock_not_fresh", f"locked occurrence {item.get('name')} {item.get('version')} did not pass metadata check"))
    if account != results_by_key.keys():
        outcome["findings"].append(_finding("lock_identity_incomplete", "one or more public registry lock occurrences are not exactly accounted for"))
    terraform_requirements = [item for item in inventory.get("terraform", {}).get("requirements", []) if item.get("kind") in {"terraform_cli", "terraform_provider"}]
    if terraform_requirements:
        outcome["findings"].append(_finding("terraform_coverage_gap", "Terraform provider and CLI artifacts are inventoried but not covered by this pip verifier"))
    if inventory.get("other"):
        outcome["findings"].append(_finding("ecosystem_coverage_gap", "non-Python dependency artifacts are not covered by this pip verifier"))
    if not registry and not inventory.get("terraform", {}).get("requirements") and not inventory.get("other"):
        outcome["findings"].append(_finding("no_registry_artifacts", "no Python registry wheel artifacts were available for verification"))
    if security_or_network_stop:
        outcome["findings"].append(_finding("security_network_stop", "verification stopped before downloads because check reported a security or network failure"))
        return outcome

    stop_verification = False
    failures = False
    with tempfile.TemporaryDirectory(prefix="dependency-verify-") as temporary:
        base = Path(temporary)
        home = base / "home"
        cache = base / "cache"
        temp = base / "tmp"
        wheelhouse = base / "wheelhouse"
        for directory in (home, cache, temp, wheelhouse):
            directory.mkdir()
        env = os.environ.copy()
        env.update({
            "HOME": str(home), "USERPROFILE": str(home), "TMPDIR": str(temp), "TEMP": str(temp), "TMP": str(temp),
            "PIP_CONFIG_FILE": os.devnull, "PIP_NO_CACHE_DIR": "1", "PIP_CACHE_DIR": str(cache),
            "PIP_INDEX_URL": "https://pypi.org/simple", "PIP_EXTRA_INDEX_URL": "",
            "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INPUT": "1",
        })
        for item in sorted(registry, key=lambda row: (row["name"], row["version"], row.get("lock_key", ""))):
            identity = item["verification_key"]
            checked = results_by_key.get(identity)
            verified_artifacts: list[dict[str, Any]] = []
            unresolved: list[str] = []
            if checked is None:
                unresolved.append("locked occurrence has no check result")
                checked = {}
            wheel_items = [artifact for artifact in checked.get("locked_artifacts", []) if isinstance(artifact, dict) and isinstance(artifact.get("filename"), str) and artifact["filename"].endswith(".whl") and artifact.get("status") == "eligible"]
            source_items = [artifact for artifact in checked.get("locked_artifacts", []) if isinstance(artifact, dict) and isinstance(artifact.get("filename"), str) and artifact["filename"].endswith((".tar.gz", ".zip", ".tar.bz2", ".tar.xz"))]
            blocked_artifacts = [artifact for artifact in checked.get("locked_artifacts", []) if isinstance(artifact, dict) and artifact.get("status") != "eligible"]
            if source_items:
                unresolved.extend(f"source/build artifact not executed: {artifact['filename']}" for artifact in source_items)
            unresolved.extend(f"locked artifact is not eligible for download: {artifact.get('filename')} ({artifact.get('reason') or 'missing freshness evidence'})" for artifact in blocked_artifacts)
            if not wheel_items:
                unresolved.append("no eligible wheel; source builds are deliberately not executed")
            download_index = 0
            for wheel in wheel_items:
                filename = wheel["filename"]
                url = wheel.get("registry_url")
                sha256 = wheel.get("sha256")
                parsed_url = urlparse(url or "")
                if parsed_url.scheme != "https" or parsed_url.hostname != "files.pythonhosted.org" or parsed_url.username or parsed_url.password or parsed_url.port not in {None, 443}:
                    unresolved.append(f"authoritative HTTPS wheel URL is unavailable or untrusted for {filename}")
                    continue
                if not isinstance(sha256, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", sha256):
                    unresolved.append(f"locked/fresh SHA256 is missing or malformed for {filename}")
                    continue
                targets = _wheel_targets(filename)
                if not targets:
                    unresolved.append(f"wheel tags could not be parsed for {filename}")
                    continue
                # Tag aliases name the same archive; one fresh fetch verifies its bytes.
                for target in targets[:1]:
                    target_args = [
                        "--platform", target["platform"], "--python-version", target["python_version"],
                        "--implementation", target["implementation"], "--abi", target["abi"],
                    ]
                    requirement_file = base / f"{item['normalized_name']}-{item['version']}-{download_index}.txt"
                    requirement_file.write_text(f"{item['name']} @ {url} --hash=sha256:{sha256}\n", encoding="utf-8")
                    destination = wheelhouse / f"{len(outcome['results'])}-{download_index}"
                    destination.mkdir()
                    download_index += 1
                    command = [
                        sys.executable, str(_guard(root)), "--", pip_command, "download", "--no-deps",
                        "--only-binary=:all:", "--require-hashes", "--no-cache-dir", "--disable-pip-version-check",
                        "--dest", str(destination), "-r", str(requirement_file), *target_args,
                    ]
                    completed = subprocess.run(command, cwd=root, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
                    if getattr(completed, "stdout", None):
                        print(completed.stdout, file=sys.stderr, end="")
                    if completed.returncode:
                        failures = True
                        stop_verification = _security_or_network_output(getattr(completed, "stdout", "") or "")
                        if stop_verification:
                            message = f"guarded pip download failed for {item['name']} {item['version']} ({completed.returncode})"
                            diagnostic = (getattr(completed, "stdout", "") or "").strip()
                            outcome["findings"].append(_finding("guarded_download_failed", f"{message}: {diagnostic}" if diagnostic else message))
                            unresolved.append(message)
                        else:
                            unresolved.append(f"guarded pip download failed for {item['name']} {item['version']} ({completed.returncode})")
                        break
                    downloaded = destination / filename
                    if not downloaded.is_file():
                        failures = True
                        outcome["findings"].append(_finding("artifact_missing", f"pip returned success but expected wheel is absent: {filename}"))
                        unresolved.append(f"expected wheel is absent: {filename}")
                        break
                    if _hash_file(downloaded).lower() != sha256.lower():
                        failures = True
                        stop_verification = True
                        outcome["findings"].append(_finding("download_hash_mismatch", f"downloaded wheel SHA256 differs from fresh metadata and lock: {filename}"))
                        unresolved.append(f"downloaded wheel SHA256 differs from fresh metadata and lock: {filename}")
                        break
                    verified_artifacts.append({"filename": filename, "sha256": sha256, "status": "hash_verified", "guard": "clean exit", "target": target})
                if stop_verification:
                    break
            outcome["results"].append({
                "name": item["name"], "version": item["version"], "lock_key": item.get("lock_key"),
                "status": "partial" if unresolved or not verified_artifacts else "verified",
                "artifacts": verified_artifacts, "coverage_gaps": unresolved,
            })
            if unresolved:
                outcome["findings"].extend(_finding("artifact_coverage_gap", message, name=item["name"], version=item["version"]) for message in unresolved)
            if stop_verification:
                for remaining in registry[registry.index(item) + 1:]:
                    if not any(row.get("lock_key") == remaining.get("lock_key") for row in outcome["results"]):
                        outcome["results"].append({"name": remaining["name"], "version": remaining["version"], "lock_key": remaining.get("lock_key"), "status": "not_attempted", "reason": "stopped after security or network failure", "coverage_gaps": ["stopped after security or network failure"]})
                for remaining in locked:
                    if remaining.get("source") not in {"registry", "workspace"} and not any(row.get("lock_key") == remaining.get("lock_key") for row in outcome["results"]):
                        outcome["results"].append({"name": remaining.get("name"), "version": remaining.get("version"), "lock_key": remaining.get("lock_key"), "status": "not_attempted", "artifacts": [], "reason": "stopped after security or network failure", "coverage_gaps": ["stopped after security or network failure"]})
                break
    check_blocked = any(item.get("severity") in {"blocker", "error"} for item in findings)
    outcome["outcome"] = "blocked" if failures or outcome["findings"] or check_blocked else "pass"
    return outcome
