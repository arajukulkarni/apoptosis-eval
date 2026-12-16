"""Fresh authoritative package metadata and seven-day artifact-age decisions."""

from __future__ import annotations

import gzip
import io
import json
import os
import re
import subprocess
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from inventory import canonical_pypi_file_url, normalize_name

MAX_WORKERS = 4
TIMEOUT_SECONDS = 20
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_COMPACT_INDEX_BYTES = 16 * 1024 * 1024
MAX_RELEASE_CANDIDATES = 200
APPROVED_PRERELEASES = {
    ("opentelemetry-semantic-conventions", "0.66b1"),
    ("opentelemetry-exporter-http-transport", "0.66b1"),
    ("opentelemetry-exporter-otlp-common", "0.66b1"),
}


def _aware_timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError("missing upload timestamp")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})", value):
        raise ValueError(f"malformed or timezone-naive upload timestamp {value!r}")
    try:
        result = datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"malformed upload timestamp {value!r}") from error
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(f"upload timestamp is not timezone-aware: {value!r}")
    return result.astimezone(UTC)


def _loopback(host: str | None) -> bool:
    if not host:
        return False
    if not isinstance(host, str):
        return False
    lowered = host.lower().strip("[]")
    if lowered == "localhost" or lowered.endswith(".localhost"):
        return True
    try:
        import ipaddress

        return ipaddress.ip_address(lowered).is_loopback
    except ValueError:
        return False


class _SafeRedirectHandler(HTTPRedirectHandler):
    """Reject redirects outside the configured fixture or trusted HTTPS host set."""

    def __init__(self, *, fixture: bool, trusted_hosts: set[str]):
        super().__init__()
        self.fixture = fixture
        self.trusted_hosts = trusted_hosts

    def redirect_request(self, request, fp, code, message, headers, new_url):
        new = urlparse(new_url)
        old = urlparse(request.full_url)
        if self.fixture:
            allowed = new.scheme == old.scheme and _loopback(new.hostname)
        else:
            allowed = new.scheme == "https" and new.hostname in self.trusted_hosts
        if not allowed:
            raise URLError("redirect target is outside the trusted metadata endpoint")
        return super().redirect_request(request, fp, code, message, headers, new_url)


class MetadataTooLarge(ValueError):
    """A bounded metadata response needs a more compact authoritative query."""


class MetadataClient:
    """A per-invocation, bounded HTTP client for authoritative metadata."""

    def __init__(self, base_url: str | None, now: datetime):
        self.base_url = (base_url or "https://pypi.org").rstrip("/")
        self.now = now
        parsed = urlparse(self.base_url)
        if base_url is not None:
            if not isinstance(base_url, str):
                raise ValueError("metadata base URL must be a string")
            parsed = urlparse(base_url)
            if parsed.username or parsed.password:
                raise ValueError("metadata base URL must not contain credentials")
            if not _loopback(parsed.hostname):
                raise ValueError("--metadata-base-url is reserved for explicit loopback fixtures")
            if parsed.scheme != "http":
                raise ValueError("fixture metadata base URL must use HTTP to remain isolated on loopback")
        if base_url is None and (parsed.scheme != "https" or parsed.hostname != "pypi.org"):
            raise ValueError("authoritative metadata endpoint must be https://pypi.org")
        if parsed.scheme != "https" and not (parsed.scheme == "http" and _loopback(parsed.hostname)):
            raise ValueError("metadata base URL must use HTTPS (HTTP is allowed only on loopback)")
        if not parsed.hostname:
            raise ValueError("metadata base URL has no host")
        try:
            if parsed.port is None:
                pass
        except ValueError as error:
            raise ValueError("metadata base URL has an invalid port") from error
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("metadata base URL must not contain credentials, query, or fragment")
        self._fixture = base_url is not None
        self._api_cache: dict[tuple[str, tuple[tuple[str, str], ...]], dict[str, Any]] = {}
        self._text_cache: dict[str, str] = {}
        self._cache: dict[tuple[str, str | None], dict[str, Any]] = {}
        self._lock = threading.Lock()

    def _fetch(self, name: str, version: str | None) -> dict[str, Any]:
        key = (normalize_name(name), version)
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        suffix = f"/{quote(version, safe='')}" if version is not None else ""
        url = f"{self.base_url}/pypi/{quote(name, safe='')}{suffix}/json"
        try:
            try:
                body = self._request_json(url, {"pypi.org"})
            except MetadataTooLarge:
                if version is not None:
                    raise
                body = self._compact_releases(name)
        except HTTPError as error:
            raise ValueError(f"metadata HTTP {error.code} for {normalize_name(name)} {version or 'releases'}") from error
        except (URLError, TimeoutError, OSError) as error:
            raise ValueError(f"metadata request failed for {normalize_name(name)} {version or 'releases'}: {type(error).__name__}") from error
        with self._lock:
            self._cache[key] = body
        return body

    def _request_json(self, url: str, trusted_hosts: set[str], headers: dict[str, str] | None = None, *, max_bytes: int = MAX_RESPONSE_BYTES) -> dict[str, Any]:
        request_headers = {"Accept": "application/json", "Accept-Encoding": "gzip", "User-Agent": "dependency-security-check/1", **(headers or {})}
        request = Request(url, headers=request_headers)
        opener = build_opener(_SafeRedirectHandler(fixture=self._fixture, trusted_hosts=trusted_hosts))
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
            encoding = response.headers.get("Content-Encoding", "identity").lower()
        if len(body) > MAX_RESPONSE_BYTES:
            raise MetadataTooLarge("metadata response too large")
        if encoding == "gzip":
            try:
                with gzip.GzipFile(fileobj=io.BytesIO(body)) as compressed:
                    body = compressed.read(max_bytes + 1)
            except (OSError, EOFError) as error:
                raise ValueError("malformed compressed metadata") from error
        elif encoding != "identity":
            raise ValueError("unsupported metadata content encoding")
        if len(body) > max_bytes:
            raise MetadataTooLarge("metadata response too large")
        try:
            result = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("malformed metadata JSON") from error
        if not isinstance(result, dict):
            raise TypeError("metadata JSON must be an object")
        return result

    def _compact_releases(self, name: str) -> dict[str, Any]:
        from packaging.utils import (
            InvalidSdistFilename,
            InvalidWheelFilename,
            parse_sdist_filename,
            parse_wheel_filename,
        )
        from packaging.version import InvalidVersion, Version

        document = self._request_json(
            f"{self.base_url}/simple/{quote(normalize_name(name), safe='')}/",
            {"pypi.org"}, {"Accept": "application/vnd.pypi.simple.v1+json"},
            max_bytes=MAX_COMPACT_INDEX_BYTES,
        )
        if not isinstance(document.get("name"), str) or normalize_name(document["name"]) != normalize_name(name):
            raise ValueError("compact PyPI index returned a different package identity")
        versions, files = document.get("versions"), document.get("files")
        if not isinstance(versions, list) or not all(isinstance(version, str) for version in versions) or not isinstance(files, list):
            raise ValueError("compact PyPI index has malformed version or file records")
        eligible = []
        for raw in versions:
            try:
                parsed = Version(raw)
            except InvalidVersion:
                continue
            if (normalize_name(name), raw) in APPROVED_PRERELEASES or not parsed.is_prerelease:
                eligible.append((parsed, raw))
        wanted = {parsed: raw for parsed, raw in sorted(eligible, reverse=True)[:MAX_RELEASE_CANDIDATES]}
        releases: dict[str, list[dict[str, Any]]] = {raw: [] for raw in versions}
        for file in files:
            if not isinstance(file, dict) or not isinstance(file.get("filename"), str):
                raise TypeError("compact PyPI index has a malformed artifact record")
            filename = file["filename"]
            try:
                if filename.endswith(".whl"):
                    file_name, file_version, _build, _tags = parse_wheel_filename(filename)
                else:
                    file_name, file_version = parse_sdist_filename(filename)
            except (InvalidWheelFilename, InvalidSdistFilename, InvalidVersion):
                continue
            if file_version not in wanted:
                continue
            if normalize_name(file_name) != normalize_name(name):
                raise ValueError("compact PyPI index contains an artifact for a different package")
            releases[wanted[file_version]].append({
                "filename": filename, "url": file.get("url"), "digests": file.get("hashes"),
                "upload_time_iso_8601": file.get("upload-time"),
                "requires_python": file.get("requires-python"), "yanked": file.get("yanked", False),
            })
        return {"releases": releases, "metadata_source": "pypi-simple"}

    def _api_json(self, endpoint: str, fixture_path: str, trusted_hosts: set[str], headers: dict[str, str] | None = None):
        url = f"{self.base_url}/{fixture_path.lstrip('/')}" if self._fixture else endpoint
        cache_key = (url, tuple(sorted((headers or {}).items())))
        with self._lock:
            if cache_key in self._api_cache:
                return self._api_cache[cache_key]
        try:
            result = self._request_json(url, trusted_hosts, headers)
            with self._lock:
                self._api_cache[cache_key] = result
            return result
        except (HTTPError, URLError, TimeoutError, OSError, TypeError, ValueError) as error:
            raise ValueError(f"authoritative metadata request failed: {type(error).__name__}: {error}") from error

    def _request_bytes(self, url: str, trusted_hosts: set[str]) -> bytes:
        request = Request(url, headers={"Accept": "application/json, text/plain, */*", "User-Agent": "dependency-security-check/1"})
        opener = build_opener(_SafeRedirectHandler(fixture=self._fixture, trusted_hosts=trusted_hosts))
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise ValueError("metadata response too large")
        return body

    def _api_text(self, endpoint: str, fixture_path: str, trusted_hosts: set[str]) -> str:
        url = f"{self.base_url}/{fixture_path.lstrip('/')}" if self._fixture else endpoint
        with self._lock:
            if url in self._text_cache:
                return self._text_cache[url]
        try:
            text = self._request_bytes(url, trusted_hosts).decode("utf-8")
            with self._lock:
                self._text_cache[url] = text
            return text
        except (HTTPError, URLError, TimeoutError, OSError, UnicodeDecodeError, ValueError) as error:
            raise ValueError(f"authoritative metadata request failed: {type(error).__name__}: {error}") from error

    def terraform_provider(self, provider: str, version: str, locked_hashes: list[str]) -> dict[str, Any]:
        parts = provider.split("/")
        if len(parts) == 2:
            namespace, kind = parts
        elif len(parts) == 3 and parts[0] == "registry.terraform.io":
            _host, namespace, kind = parts
        else:
            return {"status": "unverifiable", "reason": "Terraform provider source must use registry.terraform.io/namespace/name or namespace/name"}
        namespace, kind = quote(namespace, safe=""), quote(kind, safe="")
        fixture_prefix = f"terraform/providers/{namespace}/{kind}"
        prod_prefix = f"https://registry.terraform.io/v1/providers/{namespace}/{kind}"
        listing = self._api_json(f"{prod_prefix}/versions", f"{fixture_prefix}/versions", {"registry.terraform.io"})
        versions = listing.get("versions")
        version_row = next((row for row in versions if isinstance(row, dict) and row.get("version") == version), None) if isinstance(versions, list) else None
        if version_row is None:
            return {"status": "unverifiable", "version": version, "reason": "locked provider version is absent from the authoritative registry version list"}
        platforms = version_row.get("platforms")
        if not isinstance(platforms, list):
            return {"status": "unverifiable", "version": version, "reason": "Terraform provider release metadata has invalid platform records"}
        if len(platforms) > 32:
            return {"status": "unverifiable", "version": version, "reason": "Terraform provider release exceeds bounded platform query count"}
        checked = []
        locked_zh = {value.removeprefix("zh:").lower() for value in locked_hashes if isinstance(value, str) and value.startswith("zh:")}
        for platform_row in platforms:
            if not isinstance(platform_row, dict) or not isinstance(platform_row.get("os"), str) or not isinstance(platform_row.get("arch"), str):
                return {"status": "unverifiable", "version": version, "reason": "Terraform provider release has malformed platform records"}
            os_name, arch = platform_row["os"], platform_row["arch"]
            fixture_path = f"{fixture_prefix}/{quote(version, safe='')}/download/{quote(os_name, safe='')}/{quote(arch, safe='')}"
            endpoint = f"{prod_prefix}/{quote(version, safe='')}/download/{quote(os_name, safe='')}/{quote(arch, safe='')}"
            download = self._api_json(endpoint, fixture_path, {"registry.terraform.io"})
            download_platform = download.get("platform") if isinstance(download.get("platform"), dict) else download
            shasum = download.get("shasum")
            if download_platform.get("os") != os_name or download_platform.get("arch") != arch:
                return {"status": "unverifiable", "version": version, "reason": "Terraform registry returned a checksum for a different platform"}
            if not isinstance(shasum, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", shasum):
                return {"status": "unverifiable", "version": version, "reason": f"Terraform registry checksum is missing or malformed for {os_name}/{arch}"}
            checked.append({"os": os_name, "arch": arch, "sha256": shasum.lower(), "matches_lock": shasum.lower() in locked_zh})
        matching = [row for row in checked if row["matches_lock"]]
        return {"status": "identity_verified" if matching else "unverifiable", "provider": provider, "version": version, "registry_version_present": True, "platform_checks": checked, "matching_locked_checksums": matching, "age_status": "unavailable", "reason": None if matching else "registry download checksums did not match a locked zh: checksum; authoritative provider publication time is not exposed"}

    def terraform_cli(self, constraints: list[str]) -> dict[str, Any]:
        from packaging.specifiers import InvalidSpecifier, SpecifierSet
        from packaging.version import InvalidVersion, Version

        index = self._api_json("https://releases.hashicorp.com/terraform/index.json", "terraform/index.json", {"releases.hashicorp.com"})
        versions = index.get("versions")
        if not isinstance(versions, dict):
            return {"status": "unverifiable", "reason": "Terraform release index has no versions map"}
        eligible = []
        specs = []
        try:
            specs = [SpecifierSet(value.replace("~>", "~=")) for value in constraints]
        except InvalidSpecifier:
            return {"status": "unverifiable", "reason": "invalid Terraform CLI version constraint"}
        for raw in versions:
            try:
                version = Version(raw)
            except InvalidVersion:
                continue
            if not version.is_prerelease and all(spec.contains(version) for spec in specs):
                eligible.append(version)
        if not eligible:
            return {"status": "unverifiable", "reason": "no stable Terraform CLI release satisfies declared constraints"}
        version = str(max(eligible))
        fixture_path = f"terraform/{quote(version, safe='')}/SHA256SUMS"
        endpoint = f"https://releases.hashicorp.com/terraform/{quote(version, safe='')}/terraform_{quote(version, safe='')}_SHA256SUMS"
        sums_text = self._api_text(endpoint, fixture_path, {"releases.hashicorp.com"})
        checksums = {}
        for line in sums_text.splitlines():
            match = re.fullmatch(r"\s*([0-9a-fA-F]{64})\s+\*?([^\s]+)\s*", line)
            if match:
                checksums[match.group(2)] = match.group(1).lower()
        return {"status": "identity_verified" if checksums else "unverifiable", "version": version, "checksums": checksums, "age_status": "unavailable", "reason": "release index and SHA256SUMS queried; authoritative release publication time is not exposed"}

    def github_ref(self, repository: str, revision: str) -> dict[str, Any]:
        parts = repository.split("/")
        if len(parts) != 2:
            return {"status": "unverifiable", "reason": "GitHub source must be owner/repository"}
        owner, repo = (quote(part, safe="") for part in parts)
        revision_path = quote(revision, safe="")
        endpoint = f"https://api.github.com/repos/{owner}/{repo}/commits/{revision_path}"
        fixture_path = f"github/repos/{owner}/{repo}/commits/{revision_path}"
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if self._fixture:
            commit = self._api_json(endpoint, fixture_path, {"api.github.com"}, headers)
        else:
            # Let gh use its existing credential store; tokens never enter reports or argv.
            try:
                completed = subprocess.run(
                    ["gh", "api", "--hostname", "github.com", f"repos/{owner}/{repo}/commits/{revision_path}",
                     "--header", "Accept: application/vnd.github+json", "--jq", "{sha: .sha}"],
                    capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False,
                    env={**os.environ, "GH_DEBUG": ""},
                )
            except (OSError, subprocess.TimeoutExpired) as error:
                raise ValueError(f"authenticated GitHub metadata request failed: {type(error).__name__}") from error
            if completed.returncode:
                raise ValueError(f"authenticated GitHub metadata request failed: {completed.stderr.strip()}")
            if len(completed.stdout.encode()) > MAX_RESPONSE_BYTES:
                raise MetadataTooLarge("GitHub metadata response too large")
            commit = json.loads(completed.stdout)
            if not isinstance(commit, dict):
                raise ValueError("authenticated GitHub metadata must be an object")
        sha = commit.get("sha")
        immutable = bool(re.fullmatch(r"[0-9a-fA-F]{40,64}", revision))
        resolved = isinstance(sha, str) and re.fullmatch(r"[0-9a-fA-F]{40,64}", sha) is not None
        return {"status": "identity_verified" if resolved else "unverifiable", "repository": repository, "revision": revision, "resolved_sha": sha if resolved else None, "immutable_revision": immutable, "age_status": "unavailable", "reason": "GitHub commit identity queried; commit or release publication time does not prove when a mutable ref last moved" if not immutable else "pinned commit identity is immutable, but trusted seven-day artifact publication linkage is unavailable"}

    def docker_tag(self, repository: str, tag: str) -> dict[str, Any]:
        clean = repository.removeprefix("docker.io/").removeprefix("index.docker.io/")
        components = clean.split("/")
        if len(components) == 1:
            components.insert(0, "library")
        if len(components) != 2:
            return {"status": "unverifiable", "reason": "only Docker Hub image references are supported"}
        namespace, name = (quote(part, safe="") for part in components)
        quoted_tag = quote(tag, safe="")
        fixture_path = f"docker/tags/{namespace}/{name}/{quoted_tag}"
        endpoint = f"https://hub.docker.com/v2/repositories/{namespace}/{name}/tags/{quoted_tag}"
        metadata = self._api_json(endpoint, fixture_path, {"hub.docker.com"})
        pushed = metadata.get("tag_last_pushed")
        images = metadata.get("images", [])
        digests = sorted({image.get("digest") for image in images if isinstance(image, dict) and isinstance(image.get("digest"), str)}) if isinstance(images, list) else []
        return {"status": "identity_verified" if digests else "unverifiable", "repository": "/".join(components), "tag": tag, "digests": digests, "tag_last_pushed": pushed, "age_status": "available" if isinstance(pushed, str) else "unavailable", "reason": None if isinstance(pushed, str) and digests else "Docker Hub did not provide both image digest and tag_last_pushed evidence"}

    def pypi_artifacts(self, name: str, version: str, locked_artifacts: list[dict[str, Any] | str]) -> dict[str, Any]:
        endpoint = f"https://pypi.org/pypi/{quote(name, safe='')}/{quote(version, safe='')}/json"
        fixture_path = f"pypi/{quote(name, safe='')}/{quote(version, safe='')}/json"
        try:
            response = self._api_json(endpoint, fixture_path, {"pypi.org"})
        except ValueError as error:
            return {"status": "unverifiable", "version": version, "reason": str(error)}
        if not isinstance(response.get("info"), dict) or response["info"].get("version") != version:
            return {"status": "unverifiable", "version": version, "reason": "authoritative PyPI endpoint returned an unexpected release identity"}
        locked_keys = set()
        for artifact in locked_artifacts:
            if isinstance(artifact, dict):
                filename, sha256, artifact_url = artifact.get("filename"), artifact.get("sha256"), artifact.get("url")
            else:
                filename, sha256, artifact_url = None, artifact, None
            canonical_url = canonical_pypi_file_url(artifact_url)
            if (
                isinstance(filename, str)
                and isinstance(sha256, str)
                and re.fullmatch(r"[0-9a-fA-F]{64}", sha256)
                and canonical_url is not None
                and PurePosixPath(urlparse(canonical_url).path).name == filename
            ):
                locked_keys.add((filename, sha256.lower(), canonical_url))
        checks = []
        for artifact in response.get("urls", []):
            if not isinstance(artifact, dict):
                continue
            filename = artifact.get("filename")
            digests = artifact.get("digests")
            sha256 = digests.get("sha256") if isinstance(digests, dict) else None
            artifact_url = canonical_pypi_file_url(artifact.get("url"))
            if (
                isinstance(filename, str)
                and isinstance(sha256, str)
                and re.fullmatch(r"[0-9a-fA-F]{64}", sha256)
                and artifact_url is not None
                and PurePosixPath(urlparse(artifact_url).path).name == filename
            ):
                checks.append({
                    "filename": filename,
                    "url": artifact_url,
                    "sha256": sha256.lower(),
                    "matches_lock": (filename, sha256.lower(), artifact_url) in locked_keys,
                })
        matched = [row for row in checks if row["matches_lock"]]
        return {"status": "identity_verified" if matched else "unverifiable", "version": version, "artifacts": checks, "age_status": "unavailable", "reason": None if matched else "PyPI artifact hashes do not match lock hashes"}

    def fetch_many(self, requests: list[tuple[str, str | None]]) -> dict[tuple[str, str | None], dict[str, Any] | str]:
        keys = sorted({(normalize_name(name), version) for name, version in requests}, key=lambda key: (key[0], key[1] or ""))
        results: dict[tuple[str, str | None], dict[str, Any] | str] = {}
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            future_keys = {executor.submit(self._fetch, name, version): (name, version) for name, version in keys}
            for future in as_completed(future_keys):
                key = future_keys[future]
                try:
                    results[key] = future.result()
                except ValueError as error:
                    results[key] = str(error)
        return results


class PrerequisiteError(RuntimeError):
    """A required existing, locked tool is unavailable; no bootstrap was attempted."""


def _packaging():
    try:
        from packaging.requirements import InvalidRequirement, Requirement
        from packaging.specifiers import InvalidSpecifier, SpecifierSet
        from packaging.version import InvalidVersion, Version
    except ImportError as error:
        raise PrerequisiteError("locked packaging library is required for check/verify; refusing bootstrap") from error
    return Requirement, InvalidRequirement, SpecifierSet, InvalidSpecifier, Version, InvalidVersion


def _file_rows(document: dict[str, Any], expected_version: str | None = None) -> list[dict[str, Any]]:
    releases = document.get("releases", {})
    if not isinstance(releases, dict):
        raise TypeError("malformed PyPI metadata: releases must be an object")
    version = expected_version
    files = document.get("urls", [])
    if not isinstance(files, list):
        raise TypeError("malformed PyPI metadata: urls must be a list")
    if not files and version is not None:
        files = releases.get(version, [])
        if not isinstance(files, list):
            raise TypeError(f"malformed PyPI metadata: files for release {version!r} must be a list")
    return files


def _file_time(file: dict[str, Any], now: datetime) -> tuple[datetime | None, str | None]:
    raw = file.get("upload_time_iso_8601")
    if raw is None:
        raw = file.get("upload_time")
    try:
        uploaded = _aware_timestamp(raw)
    except ValueError as error:
        return None, str(error)
    if uploaded > now:
        return None, "upload timestamp is in the future"
    return uploaded, None


def _artifact_key(value: str | None) -> str:
    return PurePosixPath(value or "").name


def _artifact_assessment(locked: dict[str, Any], document: dict[str, Any], now: datetime, cutoff: datetime) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    checked: list[dict[str, Any]] = []
    version = locked["version"]
    files = _file_rows(document, locked.get("version"))
    registry_by_name: dict[str, list[dict[str, Any]]] = {}
    for item in files:
        if not isinstance(item, dict):
            raise TypeError("malformed PyPI metadata: release file entries must be objects")
        if isinstance(item.get("filename"), str):
            registry_by_name.setdefault(item["filename"], []).append(item)
    for artifact in locked.get("artifacts", []):
        filename = artifact.get("filename")
        locked_url = canonical_pypi_file_url(artifact.get("url"))
        matches = registry_by_name.get(filename, [])
        if not matches:
            errors.append(f"locked artifact {filename or '<unknown>'} not found in authoritative metadata")
            checked.append({"filename": filename, "status": "unverifiable", "reason": "no exact registry filename match"})
            continue
        if locked_url is None or PurePosixPath(urlparse(locked_url).path).name != filename:
            reason = "locked artifact URL is not a canonical public PyPI file URL"
            errors.append(f"{filename or '<unknown>'}: {reason}")
            checked.append({"filename": filename, "status": "unverifiable", "reason": reason})
            continue
        for matched in matches:
            registry_url = canonical_pypi_file_url(matched.get("url"))
            if registry_url is None or PurePosixPath(urlparse(registry_url).path).name != filename:
                reason = "authoritative metadata URL is not a canonical public PyPI file URL"
                errors.append(f"{filename}: {reason}")
                checked.append({"filename": filename, "status": "unverifiable", "reason": reason, "locked_url": locked_url})
                continue
            if locked_url != registry_url:
                reason = "artifact URL mismatch"
                errors.append(f"{filename}: {reason}")
                checked.append({"filename": filename, "status": "unverifiable", "reason": reason, "locked_url": locked_url, "registry_url": registry_url})
                continue
            expected_hash = artifact.get("sha256")
            digests = matched.get("digests")
            observed_hash = digests.get("sha256") if isinstance(digests, dict) else None
            if not isinstance(expected_hash, str) or not expected_hash or not isinstance(observed_hash, str) or not observed_hash or expected_hash.lower() != observed_hash.lower():
                reason = "locked SHA256 missing" if not expected_hash else "registry SHA256 missing" if not observed_hash else "SHA256 mismatch"
                errors.append(f"{filename}: {reason}")
                checked.append({"filename": filename, "status": "unverifiable", "reason": reason, "locked_sha256": expected_hash, "registry_sha256": observed_hash})
                continue
            uploaded, timestamp_error = _file_time(matched, now)
            if timestamp_error:
                errors.append(f"{filename}: timestamp is invalid or missing: {timestamp_error}")
                checked.append({"filename": filename, "status": "unverifiable", "reason": timestamp_error, "sha256": expected_hash})
                continue
            yanked = bool(matched.get("yanked"))
            prerelease = _is_prerelease(version)
            approved = (locked["normalized_name"], version) in APPROVED_PRERELEASES
            aged = uploaded <= cutoff
            status = "eligible" if aged and not yanked and (not prerelease or approved) else "blocked"
            reason = None
            if not aged:
                reason = "artifact upload is younger than seven full days"
                errors.append(f"{filename}: {reason}")
            elif yanked:
                reason = "artifact is yanked"
                errors.append(f"{filename}: {reason}")
            elif prerelease and not approved:
                reason = "prerelease is not in the exact approved OpenTelemetry exception"
                errors.append(f"{filename}: {reason}")
            checked.append({
                "filename": filename, "url": locked_url, "registry_url": registry_url,
                "sha256": expected_hash, "uploaded_at": uploaded.isoformat().replace("+00:00", "Z"), "yanked": yanked,
                "status": status, "reason": reason,
            })
    if not locked.get("artifacts"):
        errors.append("lock record contains no wheel or sdist artifacts")
    return checked, errors


def _is_prerelease(version: str) -> bool:
    try:
        *_, Version, InvalidVersion = _packaging()
    except PrerequisiteError:
        return bool(re.search(r"(?:a|b|rc|dev)\d*", version, re.IGNORECASE))
    try:
        return Version(version).is_prerelease
    except InvalidVersion:
        return bool(re.search(r"(?:a|b|rc|dev)\d*", version, re.IGNORECASE))


def _candidate_files(document: dict[str, Any], now: datetime, cutoff: datetime, excluded_versions: list[str] | None = None, name: str | None = None) -> list[dict[str, Any]]:
    releases = document.get("releases", {})
    if not isinstance(releases, dict):
        raise TypeError("malformed PyPI release metadata: releases must be an object")
    try:
        *_, Version, InvalidVersion = _packaging()
    except PrerequisiteError:
        return []
    ordered: list[tuple[Any, str, list[Any]]] = []
    for version, files in releases.items():
        if not isinstance(version, str) or not isinstance(files, list):
            raise TypeError("malformed PyPI release metadata: expected string versions mapped to file lists")
        try:
            parsed = Version(version)
        except InvalidVersion:
            if excluded_versions is not None:
                excluded_versions.append(version)
            continue
        for file in files:
            if not isinstance(file, dict):
                raise TypeError(f"malformed PyPI metadata: files for release {version!r} must be objects")
        approved = (name, version) in APPROVED_PRERELEASES
        if approved or (not parsed.is_prerelease and not parsed.is_devrelease):
            ordered.append((parsed, version, files))
    candidates = []
    for parsed, version, files in sorted(ordered, reverse=True)[:MAX_RELEASE_CANDIDATES]:
        eligible_files = []
        for file in files:
            if not isinstance(file, dict) or file.get("yanked"):
                continue
            filename = file.get("filename")
            digests = file.get("digests")
            sha256 = digests.get("sha256") if isinstance(digests, dict) else None
            artifact_url = canonical_pypi_file_url(file.get("url"))
            if (
                not isinstance(filename, str)
                or not isinstance(sha256, str)
                or not re.fullmatch(r"[0-9a-fA-F]{64}", sha256)
                or artifact_url is None
                or PurePosixPath(urlparse(artifact_url).path).name != filename
            ):
                continue
            uploaded, _error = _file_time(file, now)
            if uploaded is not None and uploaded <= cutoff:
                eligible_files.append({
                    "filename": filename, "sha256": sha256.lower(),
                    "uploaded_at": uploaded.isoformat().replace("+00:00", "Z"), "url": artifact_url,
                    "requires_python": file.get("requires_python"), "yanked": False,
                })
        if eligible_files:
            candidates.append((parsed, {"version": version, "files": sorted(eligible_files, key=lambda item: item["filename"])}))
    return [row for _version, row in sorted(candidates, key=lambda item: item[0], reverse=True)]


def _constraints(declarations: list[dict[str, Any]], name: str, runtime_python: str | None):
    Requirement, InvalidRequirement, _SpecifierSet, _InvalidSpecifier, _Version, _InvalidVersion = _packaging()
    matching = []
    for row in declarations:
        if row.get("normalized_name") != name:
            continue
        text = row["requirement"]
        try:
            requirement = Requirement(text)
        except InvalidRequirement:
            continue
        if requirement.url:
            matching.append((text, False, "direct URL requirement"))
            continue
        matching.append((text, True, None, requirement.specifier, requirement.marker))
    return matching


def _specifier_bounds(specifier, *, candidate: bool):
    """Return conservative inclusive/exclusive interval bounds or None if unsupported."""
    from packaging.version import InvalidVersion, Version

    lower = upper = None
    lower_inclusive = upper_inclusive = False
    for item in specifier:
        operator, raw = item.operator, item.version
        if operator == "!=" and not candidate:
            continue
        if operator == "==" and raw.endswith(".*") and not candidate:
            try:
                parts = tuple(int(part) for part in raw[:-2].split("."))
                low = Version(".".join(map(str, parts)))
                high_parts = list(parts)
                high_parts[-1] += 1
                high = Version(".".join(map(str, high_parts)))
            except (ValueError, TypeError):
                return None
            if lower is None or low > lower:
                lower, lower_inclusive = low, True
            if upper is None or high < upper:
                upper, upper_inclusive = high, False
            continue
        try:
            version = Version(raw)
        except (InvalidVersion, TypeError):
            return None
        if operator in {">", ">="}:
            inclusive = operator == ">="
            if lower is None or version > lower or (version == lower and not inclusive and lower_inclusive):
                lower, lower_inclusive = version, inclusive
        elif operator in {"<", "<="}:
            inclusive = operator == "<="
            if upper is None or version < upper or (version == upper and not inclusive and upper_inclusive):
                upper, upper_inclusive = version, inclusive
        elif operator == "==" and not candidate:
            if lower is None or version > lower or (version == lower and not lower_inclusive):
                lower, lower_inclusive = version, True
            if upper is None or version < upper or (version == upper and not upper_inclusive):
                upper, upper_inclusive = version, True
        elif operator == "~=" and len(version.release) >= 2:
            prefix = list(version.release[:-1])
            prefix[-1] += 1
            high = Version(".".join(map(str, prefix)))
            if lower is None or version > lower:
                lower, lower_inclusive = version, True
            if upper is None or high < upper or (high == upper and upper_inclusive):
                upper, upper_inclusive = high, False
        else:
            return None
    if lower is not None and upper is not None and (lower > upper or (lower == upper and not (lower_inclusive and upper_inclusive))):
        return None
    return lower, lower_inclusive, upper, upper_inclusive


def _interval_contains(container, contained) -> bool:
    c_low, c_low_inclusive, c_high, c_high_inclusive = container
    s_low, s_low_inclusive, s_high, s_high_inclusive = contained
    return not (
        c_low is not None and (s_low is None or c_low > s_low or (c_low == s_low and s_low_inclusive and not c_low_inclusive))
        or c_high is not None and (s_high is None or c_high < s_high or (c_high == s_high and s_high_inclusive and not c_high_inclusive))
    )


def _candidate_allowed(candidate: dict[str, Any], declarations: list[dict[str, Any]], name: str, runtime_python: dict[str, Any] | None) -> tuple[bool, list[str]]:
    Requirement, InvalidRequirement, SpecifierSet, InvalidSpecifier, Version, InvalidVersion = _packaging()
    reasons: list[str] = []
    try:
        version = Version(candidate["version"])
    except (InvalidVersion, KeyError, TypeError):
        return False, ["invalid version"]
    declared_constraints = []
    for row in declarations:
        if row.get("normalized_name") != name:
            continue
        text = row.get("requirement")
        if not isinstance(text, str):
            reasons.append("declaration has no parseable requirement")
            continue
        try:
            requirement = Requirement(text)
        except InvalidRequirement:
            reasons.append(f"unparsed declaration {text}")
            continue
        if requirement.url:
            reasons.append("direct URL requirement cannot be resolved from registry metadata")
        if requirement.specifier:
            declared_constraints.append(requirement.specifier)
        if row.get("unknown"):
            reasons.append(f"unparsed declaration {text}")
    approved = (name, candidate["version"]) in APPROVED_PRERELEASES
    if declared_constraints and any(not specifier.contains(version, prereleases=approved) for specifier in declared_constraints):
        reasons.append("candidate version is outside the combined declared constraint range")

    if runtime_python is None or runtime_python.get("invalid"):
        reasons.append("workspace Python support is missing or invalid")
    else:
        support_intervals = [_specifier_bounds(specifier, candidate=False) for specifier in runtime_python["specifiers"]]
        if not support_intervals or any(interval is None for interval in support_intervals):
            reasons.append(f"workspace Python interval {runtime_python['raw']} cannot be proven as a conservative interval")
        else:
            support = support_intervals[0]
            for interval in support_intervals[1:]:
                low, low_inc, high, high_inc = support
                other_low, other_low_inc, other_high, other_high_inc = interval
                if other_low is not None and (low is None or other_low > low or (other_low == low and not other_low_inc)):
                    low, low_inc = other_low, other_low_inc
                if other_high is not None and (high is None or other_high < high or (other_high == high and not other_high_inc)):
                    high, high_inc = other_high, other_high_inc
                support = (low, low_inc, high, high_inc)
            if support[0] is not None and support[2] is not None and (support[0] > support[2] or (support[0] == support[2] and not (support[1] and support[3]))):
                reasons.append(f"workspace Python declarations describe an empty interval: {runtime_python['raw']}")
            files = candidate.get("files")
            if not isinstance(files, list) or not files:
                reasons.append("candidate has no eligible artifacts")
            else:
                for artifact in files:
                    requires_python = artifact.get("requires_python") if isinstance(artifact, dict) else None
                    filename = artifact.get("filename", "<unknown>") if isinstance(artifact, dict) else "<unknown>"
                    if not isinstance(requires_python, str) or not requires_python:
                        reasons.append(f"{filename}: candidate Requires-Python metadata is missing")
                        continue
                    try:
                        candidate_specifier = SpecifierSet(requires_python)
                    except InvalidSpecifier:
                        reasons.append(f"invalid Requires-Python metadata {requires_python!r}")
                        continue
                    candidate_interval = _specifier_bounds(candidate_specifier, candidate=True)
                    if candidate_interval is None or not _interval_contains(candidate_interval, support):
                        reasons.append(f"{filename}: Requires-Python {requires_python} does not prove compatibility with workspace interval {runtime_python['raw']}")
    return not reasons, reasons


def _runtime_python(inventory: dict[str, Any]) -> dict[str, Any] | None:
    """Preserve workspace Python constraints without inferring host support."""
    values = []
    for declaration in inventory["python"]["declarations"]:
        if declaration.get("normalized_name") == "python":
            requirement = declaration.get("requirement", "")
            values.append(requirement.removeprefix("python"))
    if not values:
        return None
    from packaging.specifiers import InvalidSpecifier, SpecifierSet

    specs = []
    for value in values:
        try:
            specs.append(SpecifierSet(value))
        except InvalidSpecifier:
            return {"raw": ",".join(sorted(values)), "specifiers": [], "invalid": True}
    return {"raw": ",".join(sorted(values)), "specifiers": specs, "invalid": False}


def _lock_key(item: dict[str, Any]) -> str:
    artifacts = item.get("artifacts", [])
    artifact_keys = sorted(
        [(artifact.get("filename"), artifact.get("sha256"), artifact.get("url"))
         for artifact in artifacts if isinstance(artifact, dict)],
        key=lambda value: json.dumps(value, sort_keys=True),
    )
    return json.dumps({
        "name": item.get("name"),
        "version": item.get("version"),
        "source": item.get("source"),
        "resolution_markers": item.get("resolution_markers", []),
        "artifacts": artifact_keys,
    }, sort_keys=True, separators=(",", ":"))


def assess(inventory: dict[str, Any], client: MetadataClient, now: datetime, cutoff: datetime) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    _packaging()
    locked = inventory["python"]["locked"]
    sorted_locked = sorted(locked, key=lambda row: (row["normalized_name"], row["version"], json.dumps(row.get("resolution_markers", []), sort_keys=True)))
    occurrences: Counter[str] = Counter()
    locked = []
    for original in sorted_locked:
        item = dict(original)
        base_key = _lock_key(item)
        occurrence = occurrences[base_key]
        occurrences[base_key] += 1
        item["lock_key"] = f"{base_key}#{occurrence}"
        locked.append(item)
    registry = [item for item in locked if item["source"] == "registry"]
    requests = [(item["name"], item["version"]) for item in registry]
    identities = sorted({item["normalized_name"] for item in registry})
    requests.extend((name, None) for name in identities)
    metadata = client.fetch_many(requests)
    results = []
    findings = []
    supported_python = _runtime_python(inventory)
    for item in locked:
        identity = {"name": item["name"], "version": item["version"], "source": item["source"], "resolution_markers": item.get("resolution_markers", []), "lock_key": item["lock_key"]}
        if item["source"] == "workspace":
            results.append({**identity, "status": "not_applicable", "locked_artifacts": [], "findings": []})
            continue
        if item not in registry:
            result = {**identity, "status": "blocked", "locked_artifacts": [], "findings": ["non-public-registry source needs native integrity verification"]}
            results.append(result)
            findings.append({"severity": "blocker", "code": "non_registry_dependency", "message": f"{item['name']} {item['version']} source {item['source']} is not verified by PyPI metadata"})
            continue
        locked_doc = metadata.get((item["normalized_name"], item["version"]))
        release_doc = metadata.get((item["normalized_name"], None))
        if not isinstance(locked_doc, dict):
            message = locked_doc if isinstance(locked_doc, str) else f"locked version metadata missing for {item['name']} {item['version']}"
            results.append({**identity, "status": "blocked", "locked_artifacts": [], "findings": [message]})
            findings.append({"severity": "blocker", "code": "locked_metadata_unavailable", "message": message})
            continue
        if isinstance(locked_doc, dict) and (not isinstance(locked_doc.get("info"), dict) or locked_doc["info"].get("version") != item["version"]):
            message = f"authoritative version endpoint returned an unexpected version for {item['name']} {item['version']}"
            results.append({**identity, "status": "blocked", "locked_artifacts": [], "findings": [message]})
            findings.append({"severity": "blocker", "code": "locked_version_mismatch", "message": message})
            continue
        checked, errors = _artifact_assessment(item, locked_doc, now, cutoff)
        candidates = []
        excluded_versions: list[str] = []
        if not isinstance(release_doc, dict):
            release_error = release_doc if isinstance(release_doc, str) else f"candidate metadata missing for {item['name']}"
            errors.append(release_error)
        else:
            candidate_rows = _candidate_files(release_doc, now, cutoff, excluded_versions, item["normalized_name"])
            for version in sorted(excluded_versions):
                findings.append({
                    "severity": "info", "code": "invalid_candidate_version",
                    "name": item["name"], "version": version,
                    "message": f"{item['name']} release {version!r} is not a valid Python version and was excluded from upgrade candidates",
                })
            for candidate in candidate_rows:
                allowed, reasons = _candidate_allowed(candidate, inventory["python"]["declarations"], item["normalized_name"], supported_python)
                candidates.append({**candidate, "compatible_with_declared_constraints": allowed, "compatibility_gaps": reasons})
            if not candidate_rows:
                errors.append("no eligible stable release has complete artifact metadata")
        unconstrained = next((row for row in candidates if not any("declared constraint" in gap for gap in row["compatibility_gaps"])), None)
        selected = next((row for row in candidates if row["compatible_with_declared_constraints"]), None)
        if not candidates:
            errors.append("no eligible stable release has complete artifact metadata")
        if selected is None:
            errors.append("no eligible stable release is proven compatible with all declaration constraints and runtime support")
        status = "pass" if not errors else "blocked"
        result = {
            **identity, "status": status, "locked_artifacts": checked,
            "candidate": selected, "newest_eligible_unconstrained": unconstrained,
            "excluded_candidate_versions": sorted(excluded_versions),
            "resolution": "metadata-only; dependency graph resolution was not performed",
            "compatibility_gap": "a native resolver is required before claiming an upgrade graph",
            "findings": sorted(set(errors)),
        }
        results.append(result)
        evidence = client.pypi_artifacts(item["name"], item["version"], item.get("artifacts", []))
        result["native_registry_evidence"] = evidence
        if evidence.get("status") != "identity_verified":
            findings.append({"severity": "blocker", "code": "native_registry_identity_unverified", "name": item["name"], "version": item["version"], "message": evidence.get("reason") or "authoritative PyPI metadata did not verify locked artifact hashes"})
        for error in sorted(set(errors)):
            findings.append({"severity": "blocker", "code": "artifact_or_candidate_gap", "name": item["name"], "version": item["version"], "message": error})
        if selected is None and isinstance(release_doc, dict) and len(release_doc.get("releases", {})) > MAX_RELEASE_CANDIDATES:
            findings.append({"severity": "blocker", "code": "candidate_limit", "name": item["name"], "message": f"candidate listing exceeded bound {MAX_RELEASE_CANDIDATES}"})

    terraform = inventory.get("terraform", {})
    if terraform.get("requirements"):
        findings.append({"severity": "blocker", "code": "terraform_native_check_required", "message": "Terraform requirements require authoritative registry freshness checks before check can pass"})
    if inventory.get("other"):
        findings.append({"severity": "blocker", "code": "non_python_native_check_required", "message": "non-Python artifacts require authoritative registry freshness checks before check can pass"})
    cli_constraints = [row.get("constraint") for row in terraform.get("requirements", []) if row.get("kind") == "terraform_cli" and isinstance(row.get("constraint"), str)]
    if cli_constraints:
        try:
            evidence = client.terraform_cli(cli_constraints)
        except (ValueError, OSError) as error:
            evidence = {"status": "unverifiable", "reason": str(error)}
        results.append({"kind": "terraform_cli", **evidence})
        if evidence.get("status") != "identity_verified":
            findings.append({"severity": "blocker", "code": "terraform_cli_identity_unverified", "message": evidence.get("reason") or "Terraform CLI release identity could not be verified"})
        if evidence.get("age_status") != "available":
            findings.append({"severity": "blocker", "code": "terraform_cli_age_unproven", "message": evidence.get("reason") or "Terraform CLI release age cannot be linked to authoritative publication metadata"})
    for requirement in terraform.get("requirements", []):
        if requirement.get("kind") != "terraform_provider":
            continue
        provider = requirement.get("name")
        locked_provider = next((row for row in terraform.get("locked", []) if row.get("name") == provider or row.get("name", "").endswith("/" + requirement.get("local_name", ""))), None)
        if not isinstance(provider, str) or not locked_provider or not isinstance(locked_provider.get("version"), str):
            evidence = {"status": "unverifiable", "reason": "no matching locked Terraform provider version"}
        else:
            try:
                evidence = client.terraform_provider(provider, locked_provider["version"], locked_provider.get("hashes", []))
            except (ValueError, OSError) as error:
                evidence = {"status": "unverifiable", "reason": str(error)}
        results.append({"kind": "terraform_provider", "name": provider, **evidence})
        if evidence.get("status") != "identity_verified":
            findings.append({"severity": "blocker", "code": "terraform_provider_identity_unverified", "message": evidence.get("reason") or f"Terraform provider {provider} checksum identity is unverified"})
        if evidence.get("age_status") != "available":
            findings.append({"severity": "blocker", "code": "terraform_provider_age_unproven", "message": evidence.get("reason") or f"Terraform provider {provider} publication age is unavailable"})

    for artifact in inventory.get("other", []):
        kind = artifact.get("kind")
        reference = artifact.get("reference")
        if kind in {"action", "workflow", "github_action"} and isinstance(reference, str) and isinstance(artifact.get("revision"), str):
            target = reference.removeprefix("https://github.com/").removeprefix("github.com/")
            repository = "/".join(target.split("/")[:2])
            try:
                evidence = client.github_ref(repository, artifact["revision"])
            except (ValueError, OSError) as error:
                evidence = {"status": "unverifiable", "reason": str(error)}
            results.append({"kind": "github_ref", "reference": reference, **evidence})
            findings.append({"severity": "blocker", "code": "github_ref_age_unproven", "message": evidence.get("reason") or f"GitHub ref {reference}@{artifact['revision']} movement age is unavailable"})
        elif kind == "container" and isinstance(reference, str):
            if "${" in reference or "}" in reference:
                findings.append({"severity": "blocker", "code": "container_dynamic_ref", "message": f"container image {reference} is dynamically interpolated"})
                continue
            image, separator, digest = reference.partition("@sha256:")
            last = image.rsplit("/", 1)[-1]
            has_explicit_tag = ":" in last
            if not has_explicit_tag and separator:
                evidence = {"kind": "container", "reference": reference, "status": "unverifiable", "reason": "digest-only Docker Hub identity has no associated tag_last_pushed evidence"}
                results.append(evidence)
                findings.append({"severity": "blocker", "code": "container_registry_evidence_incomplete", "message": evidence["reason"]})
                continue
            if has_explicit_tag:
                repository, tag = image.rsplit(":", 1)
            else:
                repository, tag = image, "latest"
            if repository.startswith(("ghcr.io/", "quay.io/", "gcr.io/", "registry.", "localhost/")):
                results.append({"kind": "container", "reference": reference, "status": "unverifiable", "reason": "custom registry is not queried"})
                findings.append({"severity": "blocker", "code": "custom_container_registry", "message": f"container registry for {reference} has no configured authoritative metadata adapter"})
                continue
            try:
                evidence = client.docker_tag(repository, tag)
            except (ValueError, OSError) as error:
                evidence = {"status": "unverifiable", "reason": str(error)}
            matches = bool(separator and f"sha256:{digest}" in evidence.get("digests", []))
            age_ok = False
            pushed = evidence.get("tag_last_pushed")
            if isinstance(pushed, str):
                try:
                    stamp = _aware_timestamp(pushed)
                    age_ok = stamp <= cutoff and stamp <= now
                except ValueError:
                    age_ok = False
            evidence = {**evidence, "locked_digest_matches_tag": matches if separator else None, "age_eligible": age_ok}
            results.append({"kind": "container", "reference": reference, **evidence})
            if isinstance(pushed, str) and not age_ok:
                findings.append({"severity": "blocker", "code": "container_push_age_ineligible", "message": f"Docker Hub tag_last_pushed timestamp is malformed, future, or younger than seven days for {reference}"})
            if not evidence.get("digests") or not isinstance(pushed, str) or not age_ok or (separator and not matches):
                findings.append({"severity": "blocker", "code": "container_registry_evidence_incomplete", "message": evidence.get("reason") or f"Docker Hub tag digest and last-pushed age evidence is unavailable or ineligible for {reference}"})
    return results, findings
