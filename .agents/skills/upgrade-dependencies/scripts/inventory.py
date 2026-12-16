"""Owned-tree dependency inventory using finite, heuristic manifest recognition.

This scanner reports the dependency manifest families it knows about and common
lock/dependency naming patterns. It cannot recognize every arbitrary manifest
format, so absence from the inventory is not proof that a tree has no dependencies.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import tomllib
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


class InventoryError(ValueError):
    """An owned manifest is malformed or unreadable."""


EXCLUDED = {
    ".git", "context", "node_modules", ".venv", "venv", "venvs", ".venvs", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".cache", ".tox", ".nox", ".next", "build", "dist", "target", "generated", ".generated", ".terraform", ".scratch",
    ".parallel-execution", "site-packages", "coverage", "htmlcov",
}
KNOWN_PACKAGE_MANIFESTS = {
    "package.json", "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml",
    "Cargo.toml", "Cargo.lock", "Pipfile", "Pipfile.lock", "poetry.lock", "pdm.lock",
    "requirements.txt", "requirements-dev.txt", "requirements-test.txt",
    "go.mod", "go.sum", "composer.json", "composer.lock", "Gemfile", "Gemfile.lock", "pom.xml",
    "build.gradle", "build.gradle.kts", "packages.lock.json", "NuGet.config", "Chart.yaml",
    "Chart.lock", "environment.yml", "conda-lock.yml", "renv.lock", "mix.exs", "mix.lock",
    "cabal.project", "deno.json", "deno.jsonc", "deno.lock", "bun.lock", "bun.lockb",
}
KNOWN_PACKAGE_MANIFEST_SUFFIXES = (".gemspec", ".csproj", ".fsproj", ".vbproj", ".cabal")
HASH_RE = re.compile(r"sha256:([0-9a-f]{64})", re.IGNORECASE)


def canonical_pypi_file_url(value: Any) -> str | None:
    """Return the canonical public PyPI artifact URL, rejecting non-public URLs."""
    if not isinstance(value, str) or not value or "?" in value or "#" in value:
        return None
    try:
        parsed = urlparse(value)
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme.lower() != "https"
        or parsed.hostname is None
        or parsed.hostname.lower() != "files.pythonhosted.org"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.netloc.lower() != "files.pythonhosted.org"
        or port is not None
        or not parsed.path.startswith("/")
        or not parsed.path
        or "\\" in parsed.path
    ):
        return None
    return f"https://files.pythonhosted.org{parsed.path}"


def _is_package_manifest(name: str) -> bool:
    lower_name = name.lower()
    known_names = {manifest.lower() for manifest in KNOWN_PACKAGE_MANIFESTS}
    if name in {"uv.lock", ".terraform.lock.hcl"}:
        return False
    if lower_name in known_names or lower_name.endswith(KNOWN_PACKAGE_MANIFEST_SUFFIXES):
        return True
    if lower_name.endswith((".lock", ".lockb", ".lockfile", ".manifest")):
        return True
    if lower_name.endswith((".py", ".pyc", ".md", ".rst", ".sh", ".bash", ".zsh", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".html", ".css")):
        return False
    return re.search(r"(?:^|[._-])(requirements?|dependencies?|deps)(?:[._-]|$)", lower_name) is not None


def _safe_url(value: str) -> str:
    try:
        parsed = urlparse(value)
        port = parsed.port
    except ValueError:
        return "invalid-url"
    host = parsed.hostname or "invalid"
    if port:
        host = f"{host}:{port}"
    return parsed._replace(netloc=host, query="", fragment="").geturl()


def _safe_source(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _safe_url(item) if isinstance(item, str) and key in {"url", "registry", "git"} else _safe_source(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_safe_source(item) for item in value]
    return value


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise InventoryError(f"cannot read {path}: {error}") from error


def _toml(path: Path) -> dict[str, Any]:
    try:
        data = tomllib.loads(_read(path))
    except tomllib.TOMLDecodeError as error:
        raise InventoryError(f"malformed TOML in {path}: {error}") from error
    if not isinstance(data, dict):
        raise InventoryError(f"malformed TOML in {path}: top-level value must be a table")
    return data


def _manifest(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _walk_error(error: OSError, findings: list[dict[str, Any]]) -> None:
    findings.append({"severity": "blocker", "code": "tree_traversal_failed", "path": str(error.filename or "<unknown>"), "message": f"cannot traverse owned tree: {error}"})


def _iter_files(root: Path, findings: list[dict[str, Any]]):
    def onerror(error: OSError) -> None:
        _walk_error(error, findings)

    for current, dirs, files in os.walk(root, topdown=True, followlinks=False, onerror=onerror):
        base = Path(current)
        dirs[:] = sorted(
            name for name in dirs
            if name not in EXCLUDED and not (base / name).is_symlink()
        )
        for name in sorted(files):
            path = base / name
            if path.is_symlink() or name.lower().startswith(".env"):
                continue
            yield path


def _dependency_rows(value: Any, group: str, source: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if isinstance(value, str):
        rows.append({"requirement": value, "group": group, "source": source})
    elif isinstance(value, list):
        for item in value:
            rows.extend(_dependency_rows(item, group, source))
    elif isinstance(value, dict):
        if isinstance(value.get("include-group"), str):
            rows.append({"requirement": f"include-group:{value['include-group']}", "group": group, "source": source})
        elif isinstance(value.get("include-dependencies"), list):
            rows.append({"requirement": "include-dependencies:" + ",".join(value["include-dependencies"]), "group": group, "source": source})
        elif isinstance(value.get("name"), str):
            requirement = value["name"]
            if value.get("version"):
                requirement += value["version"] if str(value["version"]).startswith(("=", "<", ">", "!", "~")) else f"=={value['version']}"
            rows.append({"requirement": requirement, "group": group, "source": source})
        else:
            rows.append({"requirement": json.dumps(value, sort_keys=True), "group": group, "source": source, "unknown": True})
    return rows


def _expanded_groups(groups: dict[str, Any], source: str) -> list[dict[str, Any]]:
    expanded: list[dict[str, Any]] = []

    def add(group: str, stack: tuple[str, ...] = ()) -> None:
        if group in stack or group not in groups:
            expanded.append({"requirement": f"unresolved-group:{group}", "group": f"group:{group}", "source": source, "unknown": True})
            return
        for item in groups[group] if isinstance(groups[group], list) else [groups[group]]:
            if isinstance(item, dict) and isinstance(item.get("include-group"), str):
                add(item["include-group"], (*stack, group))
            elif isinstance(item, dict) and isinstance(item.get("include-dependencies"), list):
                for dependency in item["include-dependencies"]:
                    expanded.append({"requirement": str(dependency), "group": f"group:{group}", "source": source})
            else:
                expanded.extend(_dependency_rows(item, f"group:{group}", source))

    for name in sorted(groups):
        add(name)
    return expanded


def _declarations(path: Path, root: Path, data: dict[str, Any]) -> list[dict[str, Any]]:
    source = _manifest(path, root)
    rows: list[dict[str, Any]] = []
    project = data.get("project", {})
    if isinstance(project, dict):
        rows.extend(_dependency_rows(project.get("dependencies", []), "runtime", source))
        if isinstance(project.get("requires-python"), str):
            rows.append({"requirement": f"python{project['requires-python']}", "group": "runtime-python", "source": source, "normalized_name": "python"})
        for group, deps in (project.get("optional-dependencies", {}) or {}).items():
            rows.extend(_dependency_rows(deps, f"extra:{group}", source))
    groups = data.get("dependency-groups", {})
    if isinstance(groups, dict):
        rows.extend(_expanded_groups(groups, source))
    build = data.get("build-system", {})
    if isinstance(build, dict):
        rows.extend(_dependency_rows(build.get("requires", []), "build-system", source))
    return rows


def _requirement_name(requirement: str) -> str | None:
    if requirement.startswith(("include-group:", "include-dependencies:", "unresolved-group:", "unsupported:")):
        return None
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", requirement)
    return normalize_name(match.group(1)) if match else None


def _source_summary(name: str, source: Any) -> dict[str, Any]:
    entries = source if isinstance(source, list) else [source]
    safe_entries = []
    for entry in entries:
        if not isinstance(entry, dict):
            safe_entries.append({"kind": "unknown"})
            continue
        summary: dict[str, Any] = {"kind": ",".join(sorted(entry)) or "unknown"}
        url_value = entry.get("url") or entry.get("git")
        if isinstance(url_value, str):
            parsed = urlparse(url_value)
            summary["host"] = parsed.hostname or "invalid"
            summary["path"] = parsed.path
        for field in ("workspace", "path", "directory", "rev", "tag", "branch"):
            if field in entry:
                summary[field] = entry[field]
        safe_entries.append(summary)
    return {"name": name, "entries": safe_entries}


def _add_finding(findings: list[dict[str, Any]], severity: str, code: str, path: str, message: str):
    findings.append({"severity": severity, "code": code, "path": path, "message": message})


def _workspace_members_have_python_support(path: Path, members: Any, files: list[Path]) -> bool:
    if not isinstance(members, list) or not members or not all(isinstance(member, str) for member in members):
        return False
    project_files = [candidate for candidate in files if candidate.name == "pyproject.toml" and candidate != path]
    for member in members:
        matching_projects = [
            candidate
            for candidate in project_files
            if fnmatch.fnmatchcase(candidate.parent.relative_to(path.parent).as_posix(), member.rstrip("/"))
        ]
        if not matching_projects:
            return False
        for candidate in matching_projects:
            project = _toml(candidate).get("project", {})
            if not isinstance(project, dict) or not isinstance(project.get("requires-python"), str):
                return False
    return True


def _python_inventory(root: Path, files: list[Path], findings: list[dict[str, Any]]):
    declarations: list[dict[str, Any]] = []
    uv_sources: list[dict[str, Any]] = []
    uv_indexes: list[dict[str, Any]] = []
    for path in files:
        if path.name == "pyproject.toml":
            data = _toml(path)
            declarations.extend(_declarations(path, root, data))
            project = data.get("project", {})
            if not isinstance(project, dict):
                project = {}
            uv = data.get("tool", {}).get("uv", {}) if isinstance(data.get("tool"), dict) else {}
            workspace = uv.get("workspace", {}) if isinstance(uv, dict) else {}
            workspace_members = workspace.get("members", []) if isinstance(workspace, dict) else []
            if not isinstance(project.get("requires-python"), str) and not _workspace_members_have_python_support(path, workspace_members, files):
                _add_finding(findings, "blocker", "python_support_unproven", _manifest(path, root), "project does not declare an explicit supported Python version interval")
            constraints = uv.get("constraint-dependencies", []) if isinstance(uv, dict) else []
            for row in _dependency_rows(constraints, "constraint", _manifest(path, root)):
                row["normalized_name"] = _requirement_name(row["requirement"])
                declarations.append(row)
            index_url = uv.get("index-url") if isinstance(uv, dict) else None
            extra_indexes = uv.get("extra-index-url", []) if isinstance(uv, dict) else []
            configured_indexes = [index_url] if index_url else []
            configured_indexes.extend(extra_indexes if isinstance(extra_indexes, list) else ([extra_indexes] if extra_indexes else []))
            for index_url in configured_indexes:
                try:
                    parsed_index = urlparse(str(index_url))
                    port = parsed_index.port
                    host = parsed_index.hostname or "invalid"
                    if port:
                        host = f"{host}:{port}"
                except ValueError:
                    uv_indexes.append({"manifest": _manifest(path, root), "host": "invalid"})
                    _add_finding(findings, "blocker", "custom_index", _manifest(path, root), "custom package index source has invalid URL syntax")
                    continue
                uv_indexes.append({"manifest": _manifest(path, root), "host": host, "path": parsed_index.path})
                if host not in {"pypi.org", "www.pypi.org"}:
                    _add_finding(findings, "blocker", "custom_index", _manifest(path, root), f"custom package index source host: {host}")
            indexes = uv.get("index", []) if isinstance(uv, dict) else []
            for idx in indexes if isinstance(indexes, list) else []:
                if isinstance(idx, dict) and idx.get("url"):
                    try:
                        parsed_index = urlparse(str(idx["url"]))
                        port = parsed_index.port
                        host = parsed_index.hostname or "invalid"
                        if port:
                            host = f"{host}:{port}"
                    except ValueError:
                        uv_indexes.append({"manifest": _manifest(path, root), "host": "invalid", "name": idx.get("name")})
                        _add_finding(findings, "blocker", "custom_index", _manifest(path, root), "custom package index source has invalid URL syntax")
                        continue
                    uv_indexes.append({"manifest": _manifest(path, root), "name": idx.get("name"), "host": host, "path": parsed_index.path})
                    if host not in {"pypi.org", "www.pypi.org"}:
                        _add_finding(findings, "blocker", "custom_index", _manifest(path, root), f"custom package index source host: {host}")
            sources = uv.get("sources", {}) if isinstance(uv, dict) else {}
            if isinstance(sources, dict):
                uv_sources.extend(_source_summary(name, source) for name, source in sorted(sources.items()))
                for name, source in sorted(sources.items()):
                    if isinstance(source, list):
                        entries = source
                    else:
                        entries = [source]
                    for entry in entries:
                        if isinstance(entry, dict) and any(k in entry for k in ("git", "url", "path", "directory")):
                            safe_entry = _source_summary(name, entry)["entries"][0]
                            _add_finding(findings, "blocker", "non_registry_source", _manifest(path, root), f"{name} uses non-registry source {safe_entry}")
            for member in workspace.get("members", []) if isinstance(workspace, dict) else []:
                if isinstance(member, str):
                    candidate = (path.parent / member).resolve()
                    if root.resolve() not in candidate.parents and candidate != root.resolve():
                        _add_finding(findings, "blocker", "workspace_escape", _manifest(path, root), f"workspace member escapes root: {member}")
        if path.name.startswith("requirements") and path.suffix == ".txt":
            source = _manifest(path, root)
            for line in _read(path).splitlines():
                item = line.strip()
                if not item or item.startswith(("#", "--")):
                    if item.startswith(("--index-url", "--extra-index-url", "--find-links")):
                        _add_finding(findings, "blocker", "custom_index", source, f"custom requirements source: {item.split()[0]}")
                    continue
                declarations.append({"requirement": item, "group": "requirements", "source": source})
        elif path.name in {"Pipfile", "Pipfile.lock", "poetry.lock", "pdm.lock"}:
            declarations.append({"requirement": f"unsupported:{path.name}", "group": "requirements", "source": _manifest(path, root), "unknown": True})
    lock_path = root / "uv.lock"
    locked: list[dict[str, Any]] = []
    if not lock_path.is_file() and any(path.name == "pyproject.toml" for path in files):
        _add_finding(findings, "blocker", "python_lock_missing", "uv.lock", "Python project manifests exist but the workspace uv.lock is missing")
    if lock_path.is_file():
        lock = _toml(lock_path)
        packages = lock.get("package", [])
        if not isinstance(packages, list):
            raise InventoryError(f"invalid package collection in {lock_path}: expected an array")
        for package in packages:
            if not isinstance(package, dict):
                raise InventoryError(f"invalid package record in {lock_path}: expected a table")
            name = package.get("name")
            version = package.get("version")
            if not isinstance(name, str) or not isinstance(version, str):
                raise InventoryError(f"invalid package record in {lock_path}")
            source = package.get("source", {})
            if not isinstance(source, dict):
                raise InventoryError(f"invalid source record for {name} {version} in {lock_path}")
            source_type = next(iter(source), "registry") if source else "registry"
            source_details = source
            if source_type == "registry":
                registry_url = source.get("registry", "https://pypi.org/simple")
                try:
                    registry_host = urlparse(str(registry_url)).hostname
                except ValueError as error:
                    raise InventoryError(f"invalid registry source URL for {name} {version} in {lock_path}") from error
                if registry_host not in {"pypi.org", "www.pypi.org"}:
                    source_type = "non_registry"
            if source_type == "editable":
                editable = (root / str(source.get("editable", ""))).resolve()
                source_type = "workspace" if root.resolve() in editable.parents and editable.is_dir() else "non_registry"
            artifacts = []
            sdists = package.get("sdist", [])
            if isinstance(sdists, dict):
                sdists = [sdists]
            for kind, records in (("wheel", package.get("wheels", [])), ("sdist", sdists)):
                if not isinstance(records, list):
                    raise InventoryError(f"invalid {kind} artifact list for {name} {version} in {lock_path}")
                for item in records:
                    if not isinstance(item, dict):
                        raise InventoryError(f"invalid {kind} artifact record for {name} {version} in {lock_path}")
                    hash_match = HASH_RE.search(str(item.get("hash", "")))
                    artifact_url = item.get("url")
                    if artifact_url is not None and not isinstance(artifact_url, str):
                        raise InventoryError(f"invalid URL for {kind} artifact {name} {version} in {lock_path}")
                    artifact_path = urlparse(artifact_url).path if artifact_url else ""
                    artifacts.append({
                        "filename": Path(artifact_path).name,
                        "url": canonical_pypi_file_url(artifact_url),
                        "sha256": hash_match.group(1).lower() if hash_match else None,
                        "kind": kind,
                        "markers": package.get("resolution-markers", []),
                    })
            locked.append({
                "name": name, "normalized_name": normalize_name(name), "version": version,
                "source": source_type, "source_details": _safe_source(source_details), "marker": package.get("marker"),
                "resolution_markers": package.get("resolution-markers", []),
                "dependencies": package.get("dependencies", []),
                "artifacts": artifacts, "manifest": "uv.lock",
                "metadata": package.get("metadata", {}),
            })
    declarations.extend([])
    requirement_rows = []
    for row in declarations:
        req = row["requirement"]
        normalized = row.get("normalized_name") or _requirement_name(req)
        row["normalized_name"] = normalized
        if normalized:
            requirement_rows.append(row)
    # PEP 723 metadata is constrained to script files and does not execute the script.
    script_pattern = re.compile(r"(?ms)^# /// script\s*\n(.*?)^# ///\s*$")
    for path in files:
        if path.suffix == ".py":
            text = _read(path)
            match = script_pattern.search(text[:65536])
            if match:
                try:
                    metadata = tomllib.loads("\n".join(line[2:] if line.startswith("# ") else line[1:] for line in match.group(1).splitlines()))
                except tomllib.TOMLDecodeError as error:
                    raise InventoryError(f"malformed PEP 723 metadata in {_manifest(path, root)}: {error}") from error
                rows = _dependency_rows(metadata.get("dependencies", []), "pep723", _manifest(path, root))
                for row in rows:
                    row["normalized_name"] = _requirement_name(row["requirement"])
                requirement_rows.extend(rows)
    return {"declarations": requirement_rows, "locked": locked, "sources": uv_sources, "indexes": uv_indexes}


def _hcl_braced_body(text: str, opening: int) -> str | None:
    depth = 0
    in_string = False
    escaped = False
    line_comment = False
    block_comment = False
    index = opening
    while index < len(text):
        char = text[index]
        following = text[index + 1] if index + 1 < len(text) else ""
        if line_comment:
            if char == "\n":
                line_comment = False
        elif block_comment:
            if char == "*" and following == "/":
                block_comment = False
                index += 1
        elif in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char == "#" or (char == "/" and following == "/"):
            line_comment = True
            if char == "/":
                index += 1
        elif char == "/" and following == "*":
            block_comment = True
            index += 1
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[opening + 1:index]
        index += 1
    return None


def _terraform_blocks(text: str, name: str):
    for match in re.finditer(rf"\b{re.escape(name)}\s*\{{", text):
        opening = text.find("{", match.start(), match.end())
        body = _hcl_braced_body(text, opening)
        if body is not None:
            yield body


def _terraform(root: Path, files: list[Path], findings: list[dict[str, Any]]):
    versions = []
    lock_records = []
    for path in files:
        relative = _manifest(path, root)
        if path.suffix == ".tf":
            text = _read(path)
            for m in re.finditer(r'required_version\s*=\s*"([^"]+)"', text):
                versions.append({"kind": "terraform_cli", "constraint": m.group(1), "manifest": relative})
            for body in _terraform_blocks(text, "required_providers"):
                for provider in re.finditer(r'([A-Za-z0-9_-]+)\s*=\s*\{([^{}]*)\}', body):
                    body = provider.group(2)
                    constraint = re.search(r'version\s*=\s*"([^"]+)"', body)
                    source = re.search(r'source\s*=\s*"([^"]+)"', body)
                    versions.append({"kind": "terraform_provider", "name": source.group(1) if source else f"hashicorp/{provider.group(1)}", "local_name": provider.group(1), "constraint": constraint.group(1) if constraint else None, "manifest": relative})
            for module in re.finditer(r'(?ms)^module\s+"([^"]+)"\s*\{(.*?)^\}', text):
                source = re.search(r'source\s*=\s*"([^"]+)"', module.group(2))
                if source:
                    versions.append({"kind": "terraform_module", "name": module.group(1), "source": source.group(1), "manifest": relative})
                    _add_finding(findings, "blocker", "terraform_module_source_unverified", relative, f"Terraform module {module.group(1)} source {source.group(1)} has no provider-registry age and integrity verification")
        if path.name == ".terraform.lock.hcl":
            text = _read(path)
            for block in re.finditer(r'(?ms)^provider\s+"([^"]+)"\s*\{(.*?)^\}', text):
                body = block.group(2)
                ver = re.search(r'version\s*=\s*"([^"]+)"', body)
                hashes = re.findall(r'"(h1:[^"]+|zh:[0-9a-fA-F]+)"', body)
                lock_records.append({"name": block.group(1), "version": ver.group(1) if ver else None, "hashes": sorted(hashes), "manifest": relative})
    if versions and not lock_records:
        _add_finding(findings, "blocker", "terraform_unlocked", "terraform/versions.tf", "Terraform requirements exist but no .terraform.lock.hcl is present")
    return {"requirements": versions, "locked": lock_records}


def _action_uses(text: str) -> list[str]:
    uses: list[str] = []
    in_run = False
    run_indent = -1

    def shell_command(line: str) -> bool:
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "-", "&&", "||", "|", ";", "\"", "'", "$")):
            return True
        if stripped.startswith(("uses:", "run:", "env:", "name:", "working-directory:", "shell:", "timeout-minutes:", "continue-on-error:", "if:")):
            return True
        return " " in stripped or "=" in stripped

    for line in text.splitlines():
        indent = len(line) - len(line.lstrip())
        if in_run:
            if line.strip() and indent <= run_indent and not shell_command(line):
                in_run = False
            else:
                continue
        match = re.match(r"(?P<indent>\s*)uses\s*:\s*(?P<value>[^\s#]+)", line)
        if match:
            uses.append(match.group("value").strip("'\" "))
        if re.match(r"\s*run\s*:\s*[|>]", line):
            run_indent = indent
            in_run = True
    return uses


def _other_ecosystems(root: Path, files: list[Path], findings: list[dict[str, Any]]):
    artifacts = []
    for path in files:
        relative = _manifest(path, root)
        name = path.name
        if name in {"package.json", "package-lock.json", "npm-shrinkwrap.json"}:
            try:
                parsed = json.loads(_read(path))
            except (json.JSONDecodeError, UnicodeDecodeError) as error:
                raise InventoryError(f"malformed JSON in {relative}: {error}") from error
            if not isinstance(parsed, dict):
                raise InventoryError(f"malformed JSON in {relative}: top-level value must be an object")
            artifacts.append({"family": "javascript", "path": relative, "supported": False})
            _add_finding(findings, "blocker", "unsupported_ecosystem", relative, f"dependency manifest family {name} is inventoried but not verifiable by this CLI")
        elif _is_package_manifest(name) and name not in {"pyproject.toml", "uv.lock", ".terraform.lock.hcl"} and not name.startswith("requirements"):
            family = "javascript" if name.endswith((".json", ".yaml", ".yml", ".lock", ".lockb")) else "rust" if name in {"Cargo.toml", "Cargo.lock"} else "unsupported"
            artifacts.append({"family": family, "path": relative, "supported": False})
            _add_finding(findings, "blocker", "unsupported_ecosystem", relative, f"dependency manifest family {name} is inventoried but not verifiable by this CLI")
        if path.suffix in {".yaml", ".yml"} and path.name not in {"action.yml", "action.yaml"} and (".github/workflows/" in relative or relative.startswith(".github/workflows/")):
            text = _read(path)
            for ref in _action_uses(text):
                if ref.startswith(("./", "docker://")):
                    artifacts.append({"kind": "action" if ref.startswith("docker://") else "local_action", "reference": ref, "manifest": relative, "supported": False})
                elif ref.count("@") == 1:
                    target, revision = ref.rsplit("@", 1)
                    kind = "workflow" if ".yml" in target or ".yaml" in target else "action"
                    artifacts.append({"kind": kind, "reference": target, "revision": revision, "manifest": relative, "supported": False})
                    _add_finding(findings, "blocker", "github_identity_unverified", relative, f"GitHub {kind} ref {ref} requires live identity and artifact-age evidence")
        if name == "action.yml" or name == "action.yaml":
            text = _read(path)
            for ref in _action_uses(text):
                artifacts.append({"kind": "action_dependency", "reference": ref, "manifest": relative, "supported": False})
                if ref.startswith(("./", "docker://")):
                    _add_finding(findings, "blocker", "local_action_unverified", relative, f"local or Docker action dependency {ref} is not verified")
                elif ref.count("@") == 1:
                    target, revision = ref.rsplit("@", 1)
                    artifacts.append({"kind": "github_action", "reference": target, "revision": revision, "manifest": relative, "supported": False})
                    _add_finding(findings, "blocker", "github_identity_unverified", relative, f"GitHub action ref {ref} requires live identity and artifact-age evidence")
        if name.startswith(("compose.", "docker-compose.")) and path.suffix in {".yml", ".yaml"}:
            lines = _read(path).splitlines()
            anchors: dict[str, str] = {}
            for line in lines:
                anchor_match = re.match(r"\s*image\s*:\s*&([A-Za-z0-9_-]+)\s+(.+)", line)
                if anchor_match:
                    anchors[anchor_match.group(1)] = anchor_match.group(2).strip("'\" ")
            for line_no, line in enumerate(lines, 1):
                match = re.match(r"\s*image\s*:\s*['\"]?([^\s'\"]+)", line)
                if not match:
                    continue
                raw_reference = match.group(1)
                reference_match = re.match(r"&[A-Za-z0-9_-]+\s+(.+)", line.split("image:", 1)[1].strip())
                reference = reference_match.group(1).strip("'\" ") if reference_match else raw_reference
                if reference.startswith("*"):
                    anchor = reference[1:]
                    if anchor in anchors:
                        reference = anchors[anchor]
                    else:
                        artifacts.append({"kind": "container", "reference": f"*{anchor}", "manifest": relative, "line": line_no, "supported": False})
                        _add_finding(findings, "blocker", "container_alias_unresolved", relative, f"container image alias *{anchor} could not be resolved")
                        continue
                elif reference.startswith("&"):
                    reference = reference.partition(" ")[2]
                if "${" in reference or "}" in reference:
                    code = "container_dynamic_ref"
                    message = f"container image ref {reference} is dynamically interpolated and cannot be resolved statically"
                else:
                    code = "container_age_unproven"
                    message = f"container image {reference}: tag/digest registry identity and push-age linkage is unproven"
                artifacts.append({"kind": "container", "reference": reference, "manifest": relative, "line": line_no, "supported": False})
                _add_finding(findings, "blocker", code, relative, message)
        if name == "Dockerfile" or name.startswith("Dockerfile."):
            references = re.findall(r'(?m)(?:^|[\s{,])image\s*[:=]\s*["\']([^"\']+)["\']', _read(path))
            for image in references:
                artifacts.append({"kind": "container", "reference": image, "manifest": relative, "supported": False})
                _add_finding(findings, "blocker", "container_age_unproven", relative, f"container image {image}: tag/digest registry identity and push-age linkage is unproven")
            for line_no, line in enumerate(_read(path).splitlines(), 1):
                match = re.match(r"\s*FROM\s+(?:--platform=\S+\s+)?([^\s]+)", line, re.IGNORECASE)
                if match and match.group(1).lower() != "scratch":
                    image = match.group(1)
                    if "${" in image or "}" in image:
                        code = "container_dynamic_ref"
                        message = f"container image ref {image} is dynamically interpolated and cannot be resolved statically"
                    else:
                        code = "container_age_unproven"
                        message = f"container image {image}: tag/digest registry identity and push-age linkage is unproven"
                    artifacts.append({"kind": "container", "reference": image, "manifest": relative, "line": line_no, "supported": False})
                    _add_finding(findings, "blocker", code, relative, message)
    return artifacts


def discover(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    files = list(_iter_files(root, findings))
    python = _python_inventory(root, files, findings)
    terraform = _terraform(root, files, findings)
    other = _other_ecosystems(root, files, findings)
    # Include all owned dependency-relevant names explicitly, even unknown lock/manifest families.
    present = []
    for path in files:
        if _is_package_manifest(path.name) or (path.name.startswith("requirements") and path.suffix == ".txt") or path.name in {"pyproject.toml", "uv.lock", ".terraform.lock.hcl", "Dockerfile"} or path.name.startswith("Dockerfile.") or (path.name.startswith(("compose.", "docker-compose.")) and path.suffix in {".yml", ".yaml"}) or path.name in {"action.yml", "action.yaml"} or path.suffix == ".tf" or (".github/workflows/" in path.as_posix() and path.suffix in {".yml", ".yaml"}):
            present.append(_manifest(path, root))
    findings.sort(key=lambda item: (item["path"], item["code"], item["message"]))
    return {
        "root": str(root),
        "manifests": sorted(set(present)),
        "python": python,
        "terraform": terraform,
        "other": sorted(other, key=lambda item: (item.get("manifest", item.get("path", "")), item.get("reference", ""))),
        "findings": findings,
    }
