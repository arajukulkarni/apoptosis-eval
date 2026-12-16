"""Behavioral tests for dependency inventory and freshness evidence."""

from __future__ import annotations

import gzip
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import inventory
import metadata
import verification

NOW = datetime(2026, 11, 5, 12, tzinfo=UTC)
CUTOFF = NOW - timedelta(days=7)
HASH = hashlib.sha256(b"wheel payload").hexdigest()


def _package_record(name: str = "demo-pkg", version: str = "1.0", *, upload: str | None = None, sha: str = HASH, yanked: bool = False):
    uploaded = upload or (CUTOFF - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    filename = "demo_pkg-1.0-py3-none-any.whl"
    locked = {
        "name": name,
        "normalized_name": inventory.normalize_name(name),
        "version": version,
        "source": "registry",
        "resolution_markers": ["sys_platform == 'linux'"],
        "artifacts": [{"filename": filename, "url": f"https://files.pythonhosted.org/{filename}", "sha256": sha, "kind": "wheel"}],
    }
    document = {
        "info": {"version": version},
        "urls": [{
            "filename": filename, "url": f"https://files.pythonhosted.org/{filename}",
            "digests": {"sha256": sha}, "upload_time_iso_8601": uploaded, "yanked": yanked,
        }],
    }
    return locked, document


class InventoryTests(unittest.TestCase):
    def test_workspace_inventory_groups_build_lock_markers_and_exclusions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "pyproject.toml").write_text(
                "[project]\nname='fixture'\nrequires-python='>=3.14'\ndependencies=['A_B>=1']\n"
                "[project.optional-dependencies]\nextra=['a-b==2']\n"
                "[dependency-groups]\ndev=['dev-only>=1']\n"
                "[build-system]\nrequires=['build-tool>=2']\n",
                encoding="utf-8",
            )
            (root / "uv.lock").write_text(
                "[[package]]\nname='demo-pkg'\nversion='1.0'\nsource={registry='https://pypi.org/simple'}\n"
                "resolution-markers=[\"sys_platform == 'linux'\"]\n"
                "wheels=[{url='https://files.pythonhosted.org/demo_pkg-1.0-py3-none-any.whl',hash='sha256:" + HASH + "'}]\n"
                "sdist={url='https://files.pythonhosted.org/demo_pkg-1.0.tar.gz',hash='sha256:" + HASH + "'}\n",
                encoding="utf-8",
            )
            (root / ".github" / "workflows").mkdir(parents=True)
            (root / ".github" / "workflows" / "test.yml").write_text("jobs: {}\n", encoding="utf-8")
            (root / "action.yml").write_text("uses: example/action@v1\n", encoding="utf-8")
            (root / "terraform").mkdir()
            (root / "terraform" / "providers.tf").write_text('terraform {\n  required_version = ">= 1.0"\n}\n', encoding="utf-8")
            (root / "terraform" / ".terraform.lock.hcl").write_text('provider "registry.terraform.io/hashicorp/aws" {\n version = "1.0.0"\n hashes = ["zh:' + HASH + '"]\n}\n', encoding="utf-8")
            (root / "docker-compose.yml").write_text("services:\n  app:\n    image: example/app:stable\n", encoding="utf-8")
            (root / ".agents").mkdir()
            (root / ".agents" / "requirements-ci.txt").write_text("extra-dep>=1\n", encoding="utf-8")
            (root / ".env.private").write_text("DO_NOT_READ=secret\n", encoding="utf-8")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "package.json").write_text("{}", encoding="utf-8")
            report = inventory.discover(root)
            self.assertIn(".github/workflows/test.yml", report["manifests"])
            self.assertIn("action.yml", report["manifests"])
            self.assertIn("terraform/providers.tf", report["manifests"])
            self.assertIn("docker-compose.yml", report["manifests"])
            self.assertNotIn("node_modules/package.json", report["manifests"])
            self.assertNotIn(".env.private", report["manifests"])
            declarations = report["python"]["declarations"]
            self.assertIn("extra-dep", {row["normalized_name"] for row in declarations})
            self.assertIn("build-tool", {row["normalized_name"] for row in declarations})
            self.assertTrue(any(row.get("normalized_name") == "python" for row in declarations))
            locked = report["python"]["locked"]
            self.assertEqual(len(locked), 1)
            self.assertEqual(locked[0]["resolution_markers"], ["sys_platform == 'linux'"])
            self.assertEqual({item["kind"] for item in locked[0]["artifacts"]}, {"wheel", "sdist"})
            self.assertTrue(any(item["kind"] == "terraform_cli" for item in report["terraform"]["requirements"]))
            self.assertTrue(any(item["kind"] == "github_action" for item in report["other"]))
            self.assertTrue(any(item["kind"] == "container" for item in report["other"]))

    def test_requirement_families_and_other_manifest_are_blocked_and_visible(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
            (root / "requirements-prod.txt").write_text("unlocked>=1\n", encoding="utf-8")
            (root / "package.json").write_text('{"dependencies":{"x":"*"}}', encoding="utf-8")
            (root / "go.mod").write_text("module example.test/project\n", encoding="utf-8")
            (root / "custom-dependencies.txt").write_text("opaque input\n", encoding="utf-8")
            (root / "custom.lock").write_text("opaque lock\n", encoding="utf-8")
            (root / ".env.secret").write_text("TOKEN=secret\n", encoding="utf-8")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "go.mod").write_text("ignored\n", encoding="utf-8")
            report = inventory.discover(root)
            self.assertIn("requirements-prod.txt", report["manifests"])
            self.assertIn("package.json", report["manifests"])
            self.assertIn("go.mod", report["manifests"])
            self.assertIn("custom-dependencies.txt", report["manifests"])
            self.assertIn("custom.lock", report["manifests"])
            self.assertNotIn(".env.secret", report["manifests"])
            self.assertNotIn("node_modules/go.mod", report["manifests"])
            unsupported_paths = {row["path"] for row in report["other"]}
            self.assertTrue({"go.mod", "custom-dependencies.txt", "custom.lock"}.issubset(unsupported_paths))
            self.assertTrue(any(row["code"] == "unsupported_ecosystem" for row in report["findings"]))
            self.assertIn("unlocked", {row["normalized_name"] for row in report["python"]["declarations"]})

    def test_malformed_manifest_is_an_inventory_error(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "pyproject.toml").write_text("not = [toml", encoding="utf-8")
            with self.assertRaises(inventory.InventoryError):
                inventory.discover(root)

    def test_malformed_lock_collection_and_artifact_are_inventory_errors(self):
        for lock in ("package=[1]\n", "[[package]]\nname='x'\nversion='1.0'\nwheels=[1]\n"):
            with self.subTest(lock=lock), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                (root / "uv.lock").write_text(lock, encoding="utf-8")
                with self.assertRaises(inventory.InventoryError):
                    inventory.discover(root)


class FreshnessTests(unittest.TestCase):
    def test_exact_cutoff_passes_and_reupload_uses_actual_artifact_timestamp(self):
        locked, document = _package_record(upload=CUTOFF.isoformat().replace("+00:00", "Z"))
        rows, errors = metadata._artifact_assessment(locked, document, NOW, CUTOFF)
        self.assertEqual(rows[0]["status"], "eligible")
        self.assertFalse(errors)
        old = CUTOFF - timedelta(days=30)
        document["urls"][0]["upload_time_iso_8601"] = (old - timedelta(days=1)).isoformat().replace("+00:00", "Z")
        rows, errors = metadata._artifact_assessment(locked, document, NOW, CUTOFF)
        self.assertEqual(rows[0]["uploaded_at"], (old - timedelta(days=1)).isoformat().replace("+00:00", "Z"))
        self.assertFalse(errors)

    def test_young_missing_malformed_future_and_hash_mismatch_are_blocked(self):
        scenarios = [
            (CUTOFF + timedelta(seconds=1), HASH, "younger"),
            (CUTOFF - timedelta(days=1), "0" * 64, "mismatch"),
            (None, HASH, "missing"),
            ("not-a-time", HASH, "malformed"),
            ((NOW + timedelta(days=1)).isoformat(), HASH, "future"),
        ]
        for uploaded, sha, excerpt in scenarios:
            with self.subTest(excerpt=excerpt):
                stamp = uploaded.isoformat().replace("+00:00", "Z") if isinstance(uploaded, datetime) else uploaded
                locked, document = _package_record(upload=stamp, sha=sha)
                if excerpt == "mismatch":
                    locked["artifacts"][0]["sha256"] = HASH
                if uploaded is None:
                    document["urls"][0].pop("upload_time_iso_8601")
                rows, errors = metadata._artifact_assessment(locked, document, NOW, CUTOFF)
                self.assertTrue(errors)
                self.assertEqual(rows[0]["status"], "unverifiable" if excerpt != "younger" else "blocked")
                self.assertIn(excerpt, " ".join(errors))

    def test_yanked_and_unapproved_prerelease_rejected_approved_exact_exception_allowed(self):
        locked, doc = _package_record(yanked=True)
        self.assertIn("yanked", " ".join(metadata._artifact_assessment(locked, doc, NOW, CUTOFF)[1]))
        beta, beta_doc = _package_record(name="ordinary", version="1.0b1")
        self.assertIn("prerelease", " ".join(metadata._artifact_assessment(beta, beta_doc, NOW, CUTOFF)[1]))
        approved, approved_doc = _package_record(name="opentelemetry-semantic-conventions", version="0.66b1")
        self.assertFalse(metadata._artifact_assessment(approved, approved_doc, NOW, CUTOFF)[1])

    def test_locked_artifact_url_must_match_authoritative_public_file_identity(self):
        locked, document = _package_record()
        filename = locked["artifacts"][0]["filename"]
        locked["artifacts"][0]["url"] = f"https://files.pythonhosted.org/other/{filename}"
        rows, errors = metadata._artifact_assessment(locked, document, NOW, CUTOFF)
        self.assertEqual(rows[0]["status"], "unverifiable")
        self.assertIn("URL mismatch", " ".join(errors))

        locked, document = _package_record()
        document["urls"][0]["url"] = f"https://attacker.example/{locked['artifacts'][0]['filename']}"
        rows, errors = metadata._artifact_assessment(locked, document, NOW, CUTOFF)
        self.assertEqual(rows[0]["status"], "unverifiable")
        self.assertIn("not a canonical public PyPI file URL", " ".join(errors))

    def test_authoritative_artifact_identity_requires_url_and_matching_hash(self):
        client = metadata.MetadataClient("http://127.0.0.1:1234", NOW)
        filename = "demo.whl"
        response = {"info": {"version": "1.0"}, "urls": [{
            "filename": filename, "url": f"https://files.pythonhosted.org/{filename}",
            "digests": {"sha256": HASH},
        }]}
        with patch.object(client, "_api_json", return_value=response):
            foreign_lock_url = client.pypi_artifacts("demo", "1.0", [{
                "filename": filename, "url": f"https://attacker.example/{filename}", "sha256": HASH,
            }])
            self.assertEqual(foreign_lock_url["status"], "unverifiable")
            self.assertFalse(foreign_lock_url["artifacts"][0]["matches_lock"])
            matching_lock = client.pypi_artifacts("demo", "1.0", [{
                "filename": filename, "url": f"https://files.pythonhosted.org/{filename}", "sha256": HASH,
            }])
            self.assertEqual(matching_lock["status"], "identity_verified")

    def test_metadata_fixture_url_requires_https_except_loopback(self):
        with self.assertRaises(ValueError):
            metadata.MetadataClient("http://example.org", NOW)
        client = metadata.MetadataClient("http://127.0.0.1:1234", NOW)
        self.assertEqual(client.base_url, "http://127.0.0.1:1234")

    def test_github_metadata_uses_authenticated_cli_without_exposing_tokens(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            executable = root / "gh"
            log = root / "arguments.json"
            executable.write_text(
                "#!/usr/bin/env python3\nimport json, os, pathlib, sys\n"
                "pathlib.Path(os.environ['GH_TEST_LOG']).write_text(json.dumps(sys.argv[1:]))\n"
                "print(json.dumps({'sha': 'a' * 40}))\n",
                encoding="utf-8",
            )
            executable.chmod(0o755)
            with patch.dict(os.environ, {"PATH": f"{root}:{os.environ['PATH']}", "GH_TEST_LOG": str(log)}), patch("metadata.build_opener", side_effect=AssertionError("unauthenticated GitHub HTTP request")):
                result = metadata.MetadataClient(None, NOW).github_ref("example/private", "v1")
            self.assertEqual(result["status"], "identity_verified")
            self.assertEqual(result["resolved_sha"], "a" * 40)
            self.assertEqual(result["age_status"], "unavailable")
            arguments = json.loads(log.read_text())
            self.assertIn("github.com", arguments)
            self.assertIn("repos/example/private/commits/v1", arguments)
            self.assertFalse(any("authorization" in argument.lower() for argument in arguments))

    def test_conservative_python_intervals_and_every_group_constraints(self):
        from packaging.specifiers import SpecifierSet

        declarations = [
            {"normalized_name": "demo-pkg", "group": "build-system", "requirement": "demo-pkg<2"},
            {"normalized_name": "demo-pkg", "group": "extra:test", "requirement": "demo-pkg>=1"},
        ]
        candidate = {"version": "2.0", "files": [{"filename": "x.whl", "requires_python": ">=3.14"}]}
        support = {"raw": ">=3.14", "specifiers": [SpecifierSet(">=3.14")], "invalid": False}
        allowed, reasons = metadata._candidate_allowed(candidate, declarations, "demo-pkg", support)
        self.assertFalse(allowed)
        self.assertIn("declared constraint", " ".join(reasons))
        declarations.pop(0)
        candidate["version"] = "1.5"
        candidate["files"][0]["requires_python"] = ">=3.14,<3.20"
        allowed, reasons = metadata._candidate_allowed(candidate, declarations, "demo-pkg", support)
        self.assertFalse(allowed)
        self.assertIn("Requires-Python", " ".join(reasons))
        candidate["files"][0]["requires_python"] = ">=3.14"
        self.assertTrue(metadata._candidate_allowed(candidate, declarations, "demo-pkg", support)[0])
        support["invalid"] = True
        self.assertFalse(metadata._candidate_allowed(candidate, declarations, "demo-pkg", support)[0])

    def test_candidate_per_artifact_requires_python_invalid_hash_and_locked_release_fallback(self):
        candidate_document = {"releases": {"2.0": [
            {"filename": "good.whl", "url": "https://files.pythonhosted.org/good.whl", "digests": {"sha256": HASH}, "upload_time_iso_8601": (CUTOFF - timedelta(days=1)).isoformat(), "requires_python": ">=3.14"},
            {"filename": "bad.whl", "url": "https://files.pythonhosted.org/bad.whl", "digests": [], "upload_time_iso_8601": (CUTOFF - timedelta(days=1)).isoformat(), "requires_python": ">=3.14"},
        ]}}
        candidates = metadata._candidate_files(candidate_document, NOW, CUTOFF)
        self.assertEqual([row["filename"] for row in candidates[0]["files"]], ["good.whl"])
        locked, document = _package_record()
        document = {"info": {"version": "wrong"}, "releases": {"1.0": document["urls"], "2.0": []}}
        rows, errors = metadata._artifact_assessment(locked, document, NOW, CUTOFF)
        self.assertFalse(errors)
        self.assertEqual(len(rows), 1)

    def test_workspace_manifest_hashes_and_all_declaration_groups_constrain_candidate(self):
        from packaging.specifiers import SpecifierSet

        declarations = [
            {"normalized_name": "demo-pkg", "group": group, "requirement": requirement}
            for group, requirement in (("runtime", "demo-pkg>=1"), ("extra:tools", "demo-pkg<2"), ("group:qa", "demo-pkg!=1.5"), ("build-system", "demo-pkg>=1.2"))
        ]
        candidate = {"version": "2.0", "files": [{"filename": "ok.whl", "requires_python": ">=3.14,<4"}]}
        support = {"raw": ">=3.14,<4", "specifiers": [SpecifierSet(">=3.14,<4")], "invalid": False}
        self.assertFalse(metadata._candidate_allowed(candidate, declarations, "demo-pkg", support)[0])
        candidate["version"] = "1.5"
        self.assertFalse(metadata._candidate_allowed(candidate, declarations, "demo-pkg", support)[0])
        candidate["version"] = "1.8"
        self.assertTrue(metadata._candidate_allowed(candidate, declarations, "demo-pkg", support)[0])

    def test_uncapped_python_lower_bound_never_proves_finite_requires_python(self):
        from packaging.specifiers import SpecifierSet

        candidate = {"version": "2.0", "files": [{"filename": "bounded.whl", "requires_python": ">=3.14,<3.20"}]}
        support = {"raw": ">=3.14", "specifiers": [SpecifierSet(">=3.14")], "invalid": False}
        allowed, reasons = metadata._candidate_allowed(candidate, [], "demo-pkg", support)
        self.assertFalse(allowed)
        self.assertIn("Requires-Python", " ".join(reasons))

    def test_invalid_workspace_python_specifier_is_not_treated_as_missing_support(self):
        invalid = metadata._runtime_python({"python": {"declarations": [{"normalized_name": "python", "requirement": "python=>=3.14"}]}})
        self.assertTrue(invalid["invalid"])
        candidate = {"version": "2.0", "files": [{"filename": "bounded.whl", "requires_python": ">=3.14,<4"}]}
        self.assertFalse(metadata._candidate_allowed(candidate, [], "demo-pkg", invalid)[0])

    def test_version_comparison_helpers_preserve_latest_eligible_and_cap(self):
        release_time = (CUTOFF - timedelta(days=1)).isoformat()

        def file_record(version, *, yanked=False, requires_python=">=3.14"):
            return [{"filename": f"demo_pkg-{version}-py3-none-any.whl", "url": f"https://files.pythonhosted.org/demo_pkg-{version}-py3-none-any.whl", "digests": {"sha256": HASH}, "upload_time_iso_8601": release_time, "requires_python": requires_python, "yanked": yanked}]

        document = {"releases": {
            "3.0": file_record("3.0", yanked=True),
            "2.9rc1": file_record("2.9rc1"),
            "2.8": file_record("2.8"),
            "2.7": file_record("2.7", requires_python=">=3.14,<3.20"),
        }}
        rows = metadata._candidate_files(document, NOW, CUTOFF)
        self.assertEqual([row["version"] for row in rows], ["2.8", "2.7"])
        from packaging.specifiers import SpecifierSet
        support = {"raw": ">=3.14", "specifiers": [SpecifierSet(">=3.14")], "invalid": False}
        allowed, reasons = metadata._candidate_allowed(rows[0], [], "demo-pkg", support)
        self.assertTrue(allowed, reasons)
        self.assertFalse(metadata._candidate_allowed(rows[1], [], "demo-pkg", support)[0])

    def test_candidate_scan_skips_yanked_prereleases_and_selects_latest_eligible(self):
        previous = metadata.MAX_RELEASE_CANDIDATES
        metadata.MAX_RELEASE_CANDIDATES = 1
        try:
            document = {"releases": {
                "3.0": [{"filename": "top.whl", "digests": {}, "upload_time_iso_8601": (CUTOFF - timedelta(days=1)).isoformat()}],
                "2.0": [{"filename": "good.whl", "digests": {"sha256": HASH}, "upload_time_iso_8601": (CUTOFF - timedelta(days=1)).isoformat(), "requires_python": ">=3.14"}],
            }}
            self.assertEqual(metadata._candidate_files(document, NOW, CUTOFF), [])
        finally:
            metadata.MAX_RELEASE_CANDIDATES = previous

    def test_invalid_candidate_requires_python_blocks_without_fallback(self):
        from packaging.specifiers import SpecifierSet
        candidate = {"version": "2.0", "files": [{"filename": "bad.whl", "requires_python": ">=>=3.14"}]}
        support = {"raw": ">=3.14", "specifiers": [SpecifierSet(">=3.14")], "invalid": False}
        allowed, reasons = metadata._candidate_allowed(candidate, [], "demo-pkg", support)
        self.assertFalse(allowed)
        self.assertIn("invalid Requires-Python", " ".join(reasons))

    def test_duplicate_lock_occurrences_keep_separate_accounting(self):
        locked, _ = _package_record()
        second = dict(locked, resolution_markers=["sys_platform == 'win32'"])
        class Client:
            def fetch_many(self, requests):
                return {
                    ("demo-pkg", "1.0"): {"info": {"version": "1.0"}, "urls": []},
                    ("demo-pkg", None): {"releases": {}},
                }

            def pypi_artifacts(self, name, version, hashes):
                return {"status": "unverifiable", "reason": "fixture deliberately lacks registry files"}

            def terraform_cli(self, constraints):
                return {"status": "unverifiable", "reason": "not configured"}

            def terraform_provider(self, provider, version, hashes):
                return {"status": "unverifiable", "reason": "not configured"}

            def github_ref(self, repository, revision):
                return {"status": "unverifiable", "reason": "not configured"}

            def docker_tag(self, repository, tag):
                return {"status": "unverifiable", "reason": "not configured"}
        inventory_report = {"python": {"locked": [locked, second], "declarations": []}, "terraform": {}, "other": []}
        results, _findings = metadata.assess(inventory_report, Client(), NOW, CUTOFF)
        self.assertEqual(len(results), 2)
        self.assertNotEqual(results[0]["lock_key"], results[1]["lock_key"])
        self.assertGreaterEqual(len({result["lock_key"] for result in results}), 2)
        self.assertTrue(all(result["status"] == "blocked" for result in results))

    def test_loopback_metadata_server_refuses_external_redirect_and_caches(self):
        payload = json.dumps({"info": {"version": "1.0"}}).encode()
        calls = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                calls.append(self.path)
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_args):
                return

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = metadata.MetadataClient(f"http://127.0.0.1:{server.server_port}", NOW)
            client.fetch_many([("demo-pkg", "1.0"), ("demo-pkg", "1.0")])
            client.fetch_many([("demo-pkg", "1.0")])
            self.assertEqual(calls, ["/pypi/demo-pkg/1.0/json"])
            client.terraform_cli(["==1.0.0"])
            client.terraform_cli(["==1.0.0"])
            self.assertEqual(calls.count("/terraform/index.json"), 1)
            class RedirectHandler(http.server.BaseHTTPRequestHandler):
                def do_GET(self):
                    self.send_response(302)
                    self.send_header("Location", "https://example.org/")
                    self.end_headers()

                def log_message(self, *_args):
                    return
            redirect = http.server.HTTPServer(("127.0.0.1", 0), RedirectHandler)
            try:
                redirected = metadata.MetadataClient(f"http://127.0.0.1:{redirect.server_port}", NOW)
                self.assertIn("request failed", redirected.fetch_many([("demo-pkg", "1.0")])[("demo-pkg", "1.0")])
            finally:
                redirect.server_close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_all_native_metadata_apis_use_synthetic_loopback_fixtures(self):
        checksum = "a" * 64
        body_by_path = {
            "/terraform/providers/hashicorp/aws/versions": {"versions": [{"version": "1.0.0", "platforms": [{"os": "linux", "arch": "amd64"}]}]},
            "/terraform/providers/hashicorp/aws/1.0.0/download/linux/amd64": {"platform": {"os": "linux", "arch": "amd64"}, "shasum": checksum},
            "/terraform/index.json": {"versions": {"1.0.0": {}}},
            "/github/repos/example/action/commits/main": {"sha": "b" * 40},
            "/docker/tags/library/nginx/latest": {"tag_last_pushed": "2026-10-01T00:00:00Z", "images": [{"digest": "sha256:" + checksum}]},
            "/docker/tags/library/nginx/missing-age": {"tag_last_pushed": None, "images": []},
            "/pypi/demo/1.0/json": {"info": {"version": "1.0"}, "urls": [{"filename": "demo.whl", "url": "https://files.pythonhosted.org/demo.whl", "digests": {"sha256": HASH}}]},
            "/terraform/1.0.0/SHA256SUMS": "c" * 64 + "  terraform_1.0.0_linux_amd64.zip\n",
        }

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                payload = body_by_path.get(self.path)
                if payload is None:
                    self.send_error(404)
                    return
                if isinstance(payload, dict):
                    payload = json.dumps(payload).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                else:
                    payload = payload.encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_args):
                return

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = metadata.MetadataClient(f"http://127.0.0.1:{server.server_port}", NOW)
            provider = client.terraform_provider("hashicorp/aws", "1.0.0", ["zh:" + checksum])
            self.assertEqual(provider["status"], "identity_verified")
            self.assertEqual(provider["age_status"], "unavailable")
            cli = client.terraform_cli(["==1.0.0"])
            self.assertIn("terraform_1.0.0_linux_amd64.zip", cli["checksums"])
            github = client.github_ref("example/action", "main")
            self.assertEqual(github["resolved_sha"], "b" * 40)
            self.assertFalse(github["immutable_revision"])
            docker = client.docker_tag("nginx", "latest")
            self.assertEqual(docker["digests"], ["sha256:" + checksum])
            pypi = client.pypi_artifacts("demo", "1.0", [{"filename": "demo.whl", "url": "https://files.pythonhosted.org/demo.whl", "sha256": HASH}])
            self.assertEqual(pypi["status"], "identity_verified")
            no_age = client.docker_tag("nginx", "missing-age")
            self.assertEqual(no_age["age_status"], "unavailable")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_utc_timestamp_boundary_and_offsets(self):
        timestamp = "2026-10-29T14:00:00+02:00"
        locked, document = _package_record(upload=timestamp)
        rows, errors = metadata._artifact_assessment(locked, document, NOW, CUTOFF)
        self.assertFalse(errors)
        self.assertEqual(rows[0]["status"], "eligible")
        locked, document = _package_record(upload="2026-10-29T14:00:01+02:00")
        rows, errors = metadata._artifact_assessment(locked, document, NOW, CUTOFF)
        self.assertIn("younger", " ".join(errors))

    def test_public_cli_inventory_filters_code_and_docs_but_preserves_unknown_manifests(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "dependencies.py").write_text("print('not a manifest')\n", encoding="utf-8")
            (root / "dependencies_test.py").write_text("def test_example(): pass\n", encoding="utf-8")
            (root / "maintain-dependencies.md").write_text("dependency guide\n", encoding="utf-8")
            (root / "custom-dependencies.opaque").write_text("unknown dependency format\n", encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "inventory", "--json", "--root", str(root)],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            report = json.loads(completed.stdout)
            self.assertEqual(report["discovery_status"], "complete")
            self.assertEqual(report["verification_status"], "not_run")
            self.assertEqual(report["inventory"]["manifests"], ["custom-dependencies.opaque"])
            self.assertTrue(any(
                finding["code"] == "unsupported_ecosystem" and finding["path"] == "custom-dependencies.opaque"
                for finding in report["findings"]
            ))

    def test_public_cli_inventory_uses_member_python_support_for_workspace_root(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "pyproject.toml").write_text(
                '[tool.uv.workspace]\nmembers = ["agent-platform", "commerce-agent"]\n', encoding="utf-8"
            )
            for member in ("agent-platform", "commerce-agent"):
                project = root / member
                project.mkdir()
                (project / "pyproject.toml").write_text(
                    "[project]\nname='" + member + "'\nrequires-python='>=3.14'\n", encoding="utf-8"
                )
            (root / "uv.lock").write_text("", encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "inventory", "--json", "--root", str(root)],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            report = json.loads(completed.stdout)
            self.assertFalse(any(
                finding["code"] == "python_support_unproven" and finding["path"] == "pyproject.toml"
                for finding in report["findings"]
            ))
            self.assertEqual(report["discovery_status"], "complete")

    def test_public_cli_inventory_parses_nested_terraform_provider_constraints(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            terraform = root / "terraform"
            terraform.mkdir()
            (terraform / "versions.tf").write_text(
                'terraform {\n  required_version = ">= 1.14.0"\n'
                '  required_providers {\n    aws = {\n      source = "hashicorp/aws"\n'
                '      version = "< 7.0"\n    }\n  }\n}\n', encoding="utf-8"
            )
            (terraform / ".terraform.lock.hcl").write_text(
                'provider "registry.terraform.io/hashicorp/aws" {\n  version = "6.0.0"\n  hashes = ["zh:' + HASH + '"]\n}\n',
                encoding="utf-8",
            )
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "inventory", "--json", "--root", str(root)],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            report = json.loads(completed.stdout)
            providers = [item for item in report["inventory"]["terraform"]["requirements"] if item["kind"] == "terraform_provider"]
            self.assertEqual(len(providers), 1)
            self.assertEqual(providers[0]["name"], "hashicorp/aws")
            self.assertEqual(providers[0]["constraint"], "< 7.0")
            self.assertEqual(providers[0]["manifest"], "terraform/versions.tf")

    def test_public_cli_production_rejects_future_now_but_accepts_past_and_fixture_time(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            future = (NOW + timedelta(days=30)).isoformat().replace("+00:00", "Z")
            rejected = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "inventory", "--json", "--root", str(root), "--now", future],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(rejected.returncode, 2, rejected.stderr + rejected.stdout)
            production_report = json.loads(rejected.stdout)
            self.assertEqual(production_report["metadata_mode"], "production")
            self.assertEqual(production_report["discovery_status"], "not_run")
            self.assertEqual(production_report["verification_status"], "not_run")
            self.assertIn("may not be in the future", production_report["findings"][0]["message"])

            past = "2026-11-04T12:00:00Z"
            accepted = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "inventory", "--json", "--root", str(root), "--now", past],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(accepted.returncode, 0, accepted.stderr + accepted.stdout)
            accepted_report = json.loads(accepted.stdout)
            self.assertEqual(accepted_report["started_at"], past)
            self.assertEqual(accepted_report["discovery_status"], "complete")
            self.assertEqual(accepted_report["verification_status"], "not_run")

            synthetic = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "inventory", "--json", "--root", str(root), "--now", future, "--metadata-base-url", "http://127.0.0.1:1"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(synthetic.returncode, 0, synthetic.stderr + synthetic.stdout)
            self.assertEqual(json.loads(synthetic.stdout)["started_at"], future)

    def test_cli_inventory_json_uses_injected_root_and_single_utc_cutoff(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "pyproject.toml").write_text("[project]\nname='fixture'\n", encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "inventory", "--json", "--root", str(root), "--now", "2026-11-05T12:00:00Z", "--metadata-base-url", "http://127.0.0.1:1"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            report = json.loads(completed.stdout)
            self.assertEqual(report["started_at"], "2026-11-05T12:00:00Z")
            self.assertEqual(report["cutoff"], "2026-10-29T12:00:00Z")
            self.assertEqual(report["schema_version"], 1)

    def test_public_cli_check_uses_loopback_metadata_and_keeps_json_stdout_clean(self):
        release_upload = (CUTOFF - timedelta(days=10)).isoformat().replace("+00:00", "Z")
        locked_filename = "demo_pkg-1.0-py3-none-any.whl"
        candidate_filename = "demo_pkg-2.0-py3-none-any.whl"
        locked_release = {
            "info": {"version": "1.0"},
            "urls": [{"filename": locked_filename, "url": f"https://files.pythonhosted.org/{locked_filename}", "digests": {"sha256": HASH}, "upload_time_iso_8601": release_upload, "yanked": False}],
        }
        candidate_release = {
            "info": {"version": "2.0"},
            "urls": [{"filename": candidate_filename, "url": f"https://files.pythonhosted.org/{candidate_filename}", "digests": {"sha256": HASH}, "upload_time_iso_8601": release_upload, "requires_python": ">=3.14,<4", "yanked": False}],
        }
        release_list = {"info": {"version": "2.0"}, "releases": {"2.0": candidate_release["urls"], "1.0": locked_release["urls"]}}
        responses = {
            "/pypi/demo-pkg/1.0/json": locked_release,
            "/pypi/demo-pkg/json": release_list,
        }

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                payload = responses.get(self.path)
                if payload is None:
                    self.send_error(404)
                    return
                encoded = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, *_args):
                return

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                (root / "pyproject.toml").write_text("[project]\nname='fixture'\nrequires-python='>=3.14,<4'\ndependencies=['demo-pkg>=1']\n", encoding="utf-8")
                (root / "uv.lock").write_text(
                    "[[package]]\nname='demo-pkg'\nversion='1.0'\nsource={registry='https://pypi.org/simple'}\n"
                    "wheels=[{url='https://files.pythonhosted.org/" + locked_filename + "',hash='sha256:" + HASH + "'}]\n",
                    encoding="utf-8",
                )
                completed = subprocess.run(
                    [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "check", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                    text=True, capture_output=True, check=False,
                )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            report = json.loads(completed.stdout)
            self.assertEqual(report["outcome"], "pass")
            self.assertEqual(report["discovery_status"], "complete")
            self.assertEqual(report["verification_status"], "pass")
            self.assertEqual(report["metadata_mode"], "synthetic_fixture")
            self.assertEqual(report["results"][0]["candidate"]["version"], "2.0")
            self.assertEqual(report["results"][0]["native_registry_evidence"]["status"], "identity_verified")
            self.assertEqual(completed.stderr, "")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_public_cli_verify_uses_fresh_isolated_runs_and_preserves_existing_cache(self):
        with self._cli_verify_fixture() as fixture:
            root, path, server, _filename, payload = fixture
            (root / "normal-cache").mkdir()
            sentinel = root / "normal-cache" / "sentinel"
            sentinel.write_text("preserve", encoding="utf-8")
            env = {**os.environ, "PATH": f"{path}:{os.environ['PATH']}", "PIP_CACHE_DIR": str(root / "normal-cache"), "VERIFY_PAYLOAD": str(payload), "VERIFY_LOG": str(root / "download-log")}
            reports = []
            for _ in range(2):
                completed = subprocess.run(
                    [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "verify", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                    text=True, capture_output=True, env=env, check=False,
                )
                self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
                report = json.loads(completed.stdout)
                self.assertEqual(report["metadata_mode"], "synthetic_fixture")
                self.assertEqual(report["discovery_status"], "complete")
                self.assertEqual(report["verification_status"], "pass")
                self.assertEqual(report["verification"]["results"][0]["artifacts"][0]["status"], "hash_verified")
                reports.append(report)
            logs = [json.loads(path.read_text(encoding="utf-8")) for path in sorted((root / "download-log").glob("*"))]
            self.assertEqual(len(logs), 2)
            self.assertNotEqual(logs[0]["HOME"], logs[1]["HOME"])
            self.assertNotEqual(logs[0]["PIP_CACHE_DIR"], logs[1]["PIP_CACHE_DIR"])
            self.assertTrue(all(log["PIP_CACHE_DIR"] != str(root / "normal-cache") for log in logs))
            self.assertTrue(all(log["args"][log["args"].index("--python-version") + 1] == f"{sys.version_info.major}{sys.version_info.minor}" for log in logs))
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "preserve")

    def test_public_cli_verify_socket_warning_stops_zero_exit_package_download(self):
        with self._cli_verify_fixture() as fixture:
            root, path, server, _filename, payload = fixture
            env = {**os.environ, "PATH": f"{path}:{os.environ['PATH']}", "VERIFY_PAYLOAD": str(payload), "VERIFY_LOG": str(root / "download-log"), "SFW_WARNING": "1"}
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "verify", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                text=True, capture_output=True, env=env, check=False,
            )
            self.assertEqual(completed.returncode, 1, completed.stderr + completed.stdout)
            report = json.loads(completed.stdout)
            self.assertEqual(report["outcome"], "blocked")
            self.assertIn("Warning: Socket Firewall did not detect any package fetch attempts", completed.stderr)
            self.assertTrue(any(item["code"] == "guarded_download_failed" and "Warning: Socket Firewall did not detect any package fetch attempts" in item["message"] for item in report["verification"]["findings"]))
            self.assertFalse(any(artifact.get("status") == "hash_verified" for result in report["verification"]["results"] for artifact in result.get("artifacts", [])))

    def test_public_cli_verify_security_metadata_error_marks_occurrences_not_attempted(self):
        with self._cli_verify_fixture(metadata_error=True) as fixture:
            root, path, server, _filename, payload = fixture
            env = {**os.environ, "PATH": f"{path}:{os.environ['PATH']}", "VERIFY_PAYLOAD": str(payload), "VERIFY_LOG": str(root / "download-log")}
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "verify", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                text=True, capture_output=True, env=env, check=False,
            )
            self.assertEqual(completed.returncode, 1, completed.stderr + completed.stdout)
            report = json.loads(completed.stdout)
            self.assertEqual(report["verification"]["results"][0]["status"], "not_attempted")
            self.assertFalse((root / "download-log").exists())
            self.assertTrue(any(item["code"] == "security_network_stop" for item in report["verification"]["findings"]))

    def test_public_cli_verify_warnings_and_terraform_gap_attempt_python_but_stays_blocked(self):
        with self._cli_verify_fixture(terraform=True) as fixture:
            root, path, server, _filename, payload = fixture
            env = {**os.environ, "PATH": f"{path}:{os.environ['PATH']}", "VERIFY_PAYLOAD": str(payload), "VERIFY_LOG": str(root / "download-log")}
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "verify", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                text=True, capture_output=True, env=env, check=False,
            )
            self.assertEqual(completed.returncode, 1, completed.stderr + completed.stdout)
            report = json.loads(completed.stdout)
            self.assertEqual(report["outcome"], "blocked")
            self.assertEqual(report["metadata_mode"], "synthetic_fixture")
            self.assertEqual(report["verification"]["results"][0]["artifacts"][0]["status"], "hash_verified")
            self.assertTrue(any(item["code"] == "terraform_coverage_gap" for item in report["verification"]["findings"]))
            self.assertEqual(len(list((root / "download-log").glob("*"))), 1)

    def test_public_cli_verify_young_artifact_does_not_create_download(self):
        with self._cli_verify_fixture(upload=(CUTOFF + timedelta(days=1))) as fixture:
            root, path, server, _filename, payload = fixture
            env = {**os.environ, "PATH": f"{path}:{os.environ['PATH']}", "VERIFY_PAYLOAD": str(payload), "VERIFY_LOG": str(root / "download-log")}
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "verify", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                text=True, capture_output=True, env=env, check=False,
            )
            self.assertEqual(completed.returncode, 1, completed.stderr + completed.stdout)
            report = json.loads(completed.stdout)
            self.assertEqual(report["verification"]["results"][0]["artifacts"], [])
            self.assertFalse((root / "download-log").exists())

    def test_public_cli_verify_foreign_interpreter_flags_and_download_hash_mismatch(self):
        interpreter = f"cp{sys.version_info.major}{sys.version_info.minor}"
        with self._cli_verify_fixture(filename=f"demo_pkg-1.0-{interpreter}-{interpreter}-win_amd64.whl", wrong_payload=True) as fixture:
            root, path, server, _filename, payload = fixture
            env = {**os.environ, "PATH": f"{path}:{os.environ['PATH']}", "VERIFY_PAYLOAD": str(payload), "VERIFY_LOG": str(root / "download-log")}
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "verify", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                text=True, capture_output=True, env=env, check=False,
            )
            self.assertEqual(completed.returncode, 1, completed.stderr + completed.stdout)
            report = json.loads(completed.stdout)
            self.assertTrue(any(item["code"] == "download_hash_mismatch" for item in report["verification"]["findings"]))
            command_record = json.loads(next((root / "download-log").glob("*")).read_text(encoding="utf-8"))
            command = command_record["args"]
            for option in ("--platform", "--python-version", "--implementation", "--abi"):
                self.assertIn(option, command)
            self.assertEqual(command[command.index("--python-version") + 1], str(sys.version_info.major) + str(sys.version_info.minor))
            self.assertEqual(command[command.index("--platform") + 1], "win_amd64")
            self.assertEqual(command[command.index("--implementation") + 1], "cp")
            self.assertEqual(command[command.index("--abi") + 1], interpreter)

    def test_public_cli_verify_candidate_compatibility_gap_does_not_block_locked_wheel_download(self):
        with self._cli_verify_fixture(unbounded_python=True) as fixture:
            root, path, server, _filename, payload = fixture
            env = {**os.environ, "PATH": f"{path}:{os.environ['PATH']}", "VERIFY_PAYLOAD": str(payload), "VERIFY_LOG": str(root / "download-log")}
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "verify", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                text=True, capture_output=True, env=env, check=False,
            )
            self.assertEqual(completed.returncode, 1, completed.stderr + completed.stdout)
            report = json.loads(completed.stdout)
            self.assertEqual(report["outcome"], "blocked")
            self.assertTrue(any(item["code"] == "artifact_or_candidate_gap" for item in report["findings"]))
            self.assertEqual(report["verification"]["results"][0]["status"], "verified")
            self.assertEqual(report["verification"]["results"][0]["artifacts"][0]["status"], "hash_verified")
            self.assertEqual(len(list((root / "download-log").glob("*"))), 1)

    def test_public_cli_reports_legacy_versions_without_aborting_valid_checks(self):
        with self._cli_verify_fixture(legacy_versions=True) as fixture:
            root, path, server, _filename, payload = fixture
            env = {**os.environ, "PATH": f"{path}:{os.environ['PATH']}", "VERIFY_PAYLOAD": str(payload), "VERIFY_LOG": str(root / "download-log")}
            for command in ("check", "verify"):
                with self.subTest(command=command):
                    completed = subprocess.run(
                        [sys.executable, str(SCRIPT_DIR / "dependencies.py"), command, "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                        text=True, capture_output=True, env=env, check=False,
                    )
                    self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
                    report = json.loads(completed.stdout)
                    self.assertEqual(report["outcome"], "pass")
                    self.assertEqual(report["results"][0]["candidate"]["version"], "1.0")
                    self.assertEqual(report["results"][0]["excluded_candidate_versions"], ["2004d"])
                    excluded = [item for item in report["findings"] if item["code"] == "invalid_candidate_version"]
                    self.assertEqual(len(excluded), 1)
                    self.assertEqual(excluded[0]["severity"], "info")
                    self.assertEqual(excluded[0]["version"], "2004d")
                    if command == "verify":
                        self.assertEqual(report["verification"]["results"][0]["artifacts"][0]["status"], "hash_verified")

    def test_public_cli_check_allows_latest_candidate_despite_long_old_history(self):
        with self._cli_verify_fixture(historical_versions=True) as fixture:
            root, _path, server, _filename, _payload = fixture
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "check", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            report = json.loads(completed.stdout)
            self.assertEqual(report["results"][0]["candidate"]["version"], "1.0")
            self.assertFalse(any(row["code"] == "candidate_limit" for row in report["findings"]))

    def test_public_cli_check_considers_only_exact_approved_prerelease(self):
        name = "opentelemetry-semantic-conventions"
        for version, expected in (("0.66b1", 0), ("0.66b2", 1)):
            with self.subTest(version=version), self._cli_verify_fixture(
                filename=f"opentelemetry_semantic_conventions-{version}-py3-none-any.whl",
                package_name=name, version=version,
            ) as fixture:
                root, _path, server, _filename, _payload = fixture
                completed = subprocess.run(
                    [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "check", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                    text=True, capture_output=True, check=False,
                )
                self.assertEqual(completed.returncode, expected, completed.stderr + completed.stdout)
                report = json.loads(completed.stdout)
                if expected == 0:
                    self.assertEqual(report["results"][0]["candidate"]["version"], "0.66b1")
                else:
                    self.assertIsNone(report["results"][0]["candidate"])

    def test_public_cli_check_uses_bounded_compact_index_for_large_metadata(self):
        with self._cli_verify_fixture(oversized_release_metadata=True) as fixture:
            root, _path, server, _filename, _payload = fixture
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "check", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            self.assertEqual(json.loads(completed.stdout)["results"][0]["candidate"]["version"], "1.0")

    def test_public_cli_compact_index_ignores_only_unselected_legacy_filenames(self):
        for extra, expected in (("demo-pkg-0.1-0.tar.gz", 0), ("foreign_pkg-1.0.tar.gz", 1)):
            with self.subTest(filename=extra), self._cli_verify_fixture(
                oversized_release_metadata=True, extra_compact_filename=extra,
            ) as fixture:
                root, _path, server, _filename, _payload = fixture
                completed = subprocess.run(
                    [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "check", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                    text=True, capture_output=True, check=False,
                )
                self.assertEqual(completed.returncode, expected, completed.stderr + completed.stdout)
                report = json.loads(completed.stdout)
                if expected == 0:
                    self.assertEqual(report["results"][0]["candidate"]["version"], "1.0")
                else:
                    self.assertIsNone(report["results"][0]["candidate"])

    def test_public_cli_verifies_two_packages_in_distinct_download_directories(self):
        with self._cli_verify_fixture(second_package=True) as fixture:
            root, path, server, _filename, payload = fixture
            env = {**os.environ, "PATH": f"{path}:{os.environ['PATH']}", "VERIFY_PAYLOAD": str(payload), "VERIFY_LOG": str(root / "download-log")}
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "verify", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                text=True, capture_output=True, env=env, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            results = json.loads(completed.stdout)["verification"]["results"]
            self.assertEqual({row["name"] for row in results}, {"demo-pkg", "peer-pkg"})
            self.assertTrue(all(row["status"] == "verified" for row in results))
            logs = [json.loads(item.read_text()) for item in sorted((root / "download-log").glob("*"))]
            destinations = [row["args"][row["args"].index("--dest") + 1] for row in logs]
            self.assertEqual(len(destinations), 2)
            self.assertEqual(len(set(destinations)), 2)

    def test_public_cli_uses_supported_python_for_generic_and_stable_abi_wheels(self):
        for filename in (
            "demo_pkg-1.0-py3-none-win_amd64.whl",
            "demo_pkg-1.0-cp311-abi3-manylinux_2_17_x86_64.whl",
            "demo_pkg-1.0-py2.py3-none-any.whl",
            "demo_pkg-1.0-cp314-cp314-manylinux_2_17_x86_64.manylinux2014_x86_64.whl",
        ):
            with self.subTest(filename=filename), self._cli_verify_fixture(filename=filename) as fixture:
                root, path, server, _filename, payload = fixture
                env = {**os.environ, "PATH": f"{path}:{os.environ['PATH']}", "VERIFY_PAYLOAD": str(payload), "VERIFY_LOG": str(root / "download-log")}
                completed = subprocess.run(
                    [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "verify", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                    text=True, capture_output=True, env=env, check=False,
                )
                self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
                logs = list((root / "download-log").glob("*"))
                self.assertEqual(len(logs), 1)
                log = json.loads(logs[0].read_text())
                args = log["args"]
                self.assertEqual(args[args.index("--python-version") + 1], f"{sys.version_info.major}{sys.version_info.minor}")
                if "win_amd64" in filename:
                    self.assertEqual(args[args.index("--platform") + 1], "win_amd64")

    def test_public_check_recipe_uses_locked_project_interpreter(self):
        with self._cli_verify_fixture() as fixture:
            root, path, server, _filename, _payload = fixture
            python = path / "python3"
            python.write_text(
                f"#!{sys.executable}\nimport subprocess, sys\n"
                "if sys.argv[1].endswith('dependency_command.py'):\n"
                f" raise SystemExit(subprocess.call([{sys.executable!r}, *sys.argv[1:]]))\n"
                "raise SystemExit('system Python must not run the metadata helper')\n",
                encoding="utf-8",
            )
            python.chmod(0o755)
            uv = path / "uv"
            uv.write_text(
                f"#!{sys.executable}\nimport os, subprocess, sys\n"
                "assert sys.argv[1:4] == ['run', '--no-sync', 'python']\n"
                "assert os.environ['UV_PYTHON_DOWNLOADS'] == 'never'\n"
                f"raise SystemExit(subprocess.call([{sys.executable!r}, *sys.argv[4:]]))\n",
                encoding="utf-8",
            )
            uv.chmod(0o755)
            completed = subprocess.run(
                ["just", "--justfile", str(SCRIPT_DIR.parents[3] / "justfile"), "dependency-check", "--json", "--root", str(root), "--now", NOW.isoformat().replace("+00:00", "Z"), "--metadata-base-url", f"http://127.0.0.1:{server.server_port}"],
                text=True, capture_output=True, env={**os.environ, "PATH": f"{path}:{os.environ['PATH']}"}, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            self.assertEqual(json.loads(completed.stdout)["outcome"], "pass")

    def _cli_verify_fixture(self, *, filename="demo_pkg-1.0-py3-none-any.whl", terraform=False, upload=None, wrong_payload=False, metadata_error=False, unbounded_python=False, legacy_versions=False, historical_versions=False, package_name="demo-pkg", version="1.0", oversized_release_metadata=False, extra_compact_filename=None, second_package=False):
        class Context:
            def __enter__(self_inner):
                self_inner.temporary = tempfile.TemporaryDirectory()
                root = Path(self_inner.temporary.name)
                self_inner.root = root
                python_constraint = ">=3.14" if unbounded_python else ">=3.14,<4"
                dependency = f"{package_name}=={version}" if version != "1.0" else f"{package_name}>=1"
                project = f"[project]\nname='fixture'\nrequires-python='{python_constraint}'\ndependencies=['{dependency}']\n"
                (root / "pyproject.toml").write_text(project, encoding="utf-8")
                if terraform:
                    (root / "terraform").mkdir()
                    (root / "terraform" / "providers.tf").write_text('terraform { required_version = ">= 1.0" }\n', encoding="utf-8")
                guard_dir = root / "scripts"
                guard_dir.mkdir()
                shutil.copyfile(SCRIPT_DIR.parents[3] / "scripts" / "dependency_command.py", guard_dir / "dependency_command.py")
                (root / "uv.lock").write_text(
                    f"[[package]]\nname='{package_name}'\nversion='{version}'\nsource={{registry='https://pypi.org/simple'}}\n"
                    f"wheels=[{{url='https://files.pythonhosted.org/{filename}',hash='sha256:{HASH}'}}]\n",
                    encoding="utf-8",
                )
                if second_package:
                    with (root / "uv.lock").open("a", encoding="utf-8") as lock:
                        lock.write("\n[[package]]\nname='peer-pkg'\nversion='1.0'\nsource={registry='https://pypi.org/simple'}\n"
                                   f"wheels=[{{url='https://files.pythonhosted.org/peer_pkg-1.0-py3-none-any.whl',hash='sha256:{HASH}'}}]\n")
                release_upload = upload or (CUTOFF - timedelta(days=1))
                if not isinstance(release_upload, str):
                    release_upload = release_upload.isoformat().replace("+00:00", "Z")
                metadata_payload = {"info": {"version": version}, "urls": [{
                    "filename": filename, "url": f"https://files.pythonhosted.org/{filename}",
                    "digests": {"sha256": HASH}, "upload_time_iso_8601": release_upload, "yanked": False,
                }]}

                class Handler(http.server.BaseHTTPRequestHandler):
                    def do_GET(self):
                        if metadata_error and self.path == f"/pypi/{package_name}/{version}/json":
                            self.send_error(503)
                            return
                        if self.path == f"/pypi/{package_name}/json":
                            document = {"info": {"version": version}, "releases": {version: [{
                                "filename": filename, "url": f"https://files.pythonhosted.org/{filename}",
                                "digests": {"sha256": HASH}, "upload_time_iso_8601": release_upload,
                                "requires_python": ">=3.14,<4", "yanked": False,
                            }]}}
                            if legacy_versions:
                                document["releases"]["2004d"] = [{
                                    "filename": "demo_pkg-2004d.tar.gz",
                                    "url": "https://files.pythonhosted.org/demo_pkg-2004d.tar.gz",
                                    "digests": {"sha256": HASH},
                                    "upload_time_iso_8601": "2013-10-01T15:26:28.692518Z",
                                    "yanked": False,
                                }]
                            if historical_versions:
                                for number in range(metadata.MAX_RELEASE_CANDIDATES + 1):
                                    document["releases"][f"0.{number}"] = []
                            if oversized_release_metadata:
                                document["unused_project_description"] = "x" * (metadata.MAX_RESPONSE_BYTES + 1)
                            encoded = json.dumps(document).encode()
                        elif self.path == f"/simple/{package_name}/":
                            compact = {
                                "name": package_name, "versions": [version],
                                "meta": {"api-version": "1.4"},
                                "files": [{
                                    "filename": filename, "url": f"https://files.pythonhosted.org/{filename}",
                                    "hashes": {"sha256": HASH}, "upload-time": release_upload,
                                    "requires-python": ">=3.14,<4", "yanked": False,
                                }],
                            }
                            if extra_compact_filename:
                                compact["files"].append({"filename": extra_compact_filename})
                            encoded = json.dumps(compact).encode()
                        elif self.path in {"/pypi/peer-pkg/json", "/pypi/peer-pkg/1.0/json"}:
                            peer_files = [{
                                "filename": "peer_pkg-1.0-py3-none-any.whl",
                                "url": "https://files.pythonhosted.org/peer_pkg-1.0-py3-none-any.whl",
                                "digests": {"sha256": HASH}, "upload_time_iso_8601": release_upload,
                                "requires_python": ">=3.14,<4", "yanked": False,
                            }]
                            peer = {"info": {"version": "1.0"}, "urls": peer_files, "releases": {"1.0": peer_files}}
                            encoded = json.dumps(peer).encode()
                        elif self.path == "/terraform/index.json":
                            encoded = json.dumps({"versions": {"1.0.0": {}}}).encode()
                        elif self.path == "/terraform/1.0.0/SHA256SUMS":
                            encoded = ("a" * 64 + "  terraform_1.0.0_linux_amd64.zip\n").encode()
                        else:
                            encoded = json.dumps(metadata_payload).encode()
                        if oversized_release_metadata:
                            encoded = gzip.compress(encoded)
                        self.send_response(200)
                        if oversized_release_metadata:
                            self.send_header("Content-Encoding", "gzip")
                        self.send_header("Content-Length", str(len(encoded)))
                        self.end_headers()
                        self.wfile.write(encoded)

                    def log_message(self, *_args):
                        return

                self_inner.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
                self_inner.thread = threading.Thread(target=self_inner.server.serve_forever, daemon=True)
                self_inner.thread.start()
                path = root / "bin"
                path.mkdir()
                sfw = path / "sfw"
                sfw.write_text("#!/usr/bin/env python3\nimport os, subprocess, sys\nargs=sys.argv[1:]\nassert args[0] == '--'\nif os.environ.get('SFW_WARNING'):\n print('Warning: Socket Firewall did not detect any package fetch attempts', file=sys.stderr, flush=True)\nresult=subprocess.run(args[1:], stdout=sys.stdout, stderr=sys.stderr, check=False)\nraise SystemExit(result.returncode)\n", encoding="utf-8")
                sfw.chmod(0o755)
                pip = path / "pip"
                pip.write_text("#!/usr/bin/env python3\nimport json, os, pathlib, sys\nargs=sys.argv[1:]\nlog_root=pathlib.Path(os.environ['VERIFY_LOG'])\nlog_root.mkdir(exist_ok=True)\nlog=log_root / str(len(list(log_root.glob('*'))))\nlog.write_text(json.dumps({'args': args, 'HOME': os.environ['HOME'], 'PIP_CACHE_DIR': os.environ['PIP_CACHE_DIR']}))\ndest=pathlib.Path(args[args.index('--dest')+1])\nname=pathlib.Path(pathlib.Path(args[args.index('-r')+1]).read_text().split()[2].split('/')[-1])\npayload=pathlib.Path(os.environ['VERIFY_PAYLOAD']).read_bytes()\ndest.joinpath(name.name).write_bytes(payload)\n", encoding="utf-8")
                pip.chmod(0o755)
                payload = root / "wheel.payload"
                payload.write_bytes(b"wrong wheel" if wrong_payload else b"wheel payload")
                self_inner.root = root
                self_inner.payload = payload
                self_inner.path = path
                self_inner.filename = filename
                return root, path, self_inner.server, filename, payload

            def __exit__(self_inner, *_args):
                self_inner.server.shutdown()
                self_inner.server.server_close()
                self_inner.thread.join(timeout=2)
                self_inner.temporary.cleanup()

        return Context()

    def test_cli_malformed_json_manifest_returns_structured_error_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "package.json").write_text("{broken", encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "inventory", "--json", "--root", str(root)],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(completed.returncode, 2)
            report = json.loads(completed.stdout)
            self.assertEqual(report["outcome"], "error")
            self.assertIn("malformed JSON", report["findings"][0]["message"])
            self.assertNotIn("Traceback", completed.stdout + completed.stderr)

    def test_inventory_warning_findings_do_not_change_inventory_exit_status(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "package.json").write_text('{"dependencies":{"unsupported":"*"}}', encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "dependencies.py"), "inventory", "--json", "--root", str(root)],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertTrue(any(row["severity"] == "blocker" for row in json.loads(completed.stdout)["findings"]))


class VerificationTests(unittest.TestCase):
    def test_fresh_verification_uses_pip3_fallback_and_requires_a_pip_executable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            guard = root / "scripts" / "dependency_command.py"
            guard.parent.mkdir()
            guard.write_text("# intercepted\n", encoding="utf-8")
            filename = "demo_pkg-1.0-py3-none-any.whl"
            item = {
                "name": "demo-pkg", "normalized_name": "demo-pkg", "version": "1.0", "source": "registry",
                "artifacts": [{"filename": filename}],
            }
            inventory_report = {"python": {"locked": [item]}, "terraform": {"requirements": []}, "other": []}
            checked = [{
                "name": "demo-pkg", "version": "1.0", "status": "pass", "source": "registry",
                "locked_artifacts": [{
                    "filename": filename, "registry_url": f"https://files.pythonhosted.org/{filename}",
                    "sha256": HASH, "status": "eligible",
                }],
            }]
            calls = []
            requirements_files = []

            def download(command, **_kwargs):
                calls.append(command)
                requirements_files.append(Path(command[command.index("-r") + 1]).read_text(encoding="utf-8"))
                destination = Path(command[command.index("--dest") + 1])
                (destination / filename).write_bytes(b"wheel payload")
                return types.SimpleNamespace(returncode=0, stdout="downloaded")

            path_tools = {"sfw": "/fake/sfw", "pip": None, "pip3": "/fake/pip3"}
            with patch.object(verification.shutil, "which", side_effect=path_tools.get), \
                    patch.object(verification, "_wheel_targets", return_value=[{
                        "platform": "any", "python_version": "3", "implementation": "py", "abi": "none",
                    }]), \
                    patch.object(verification.subprocess, "run", side_effect=download):
                report = verification.verify(root, inventory_report, checked, [])

            self.assertEqual(report["outcome"], "pass")
            self.assertEqual(report["results"][0]["artifacts"][0]["status"], "hash_verified")
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][calls[0].index("--") + 1], "pip3")
            self.assertIn("--require-hashes", calls[0])
            self.assertIn("--no-cache-dir", calls[0])
            self.assertIn(f"https://files.pythonhosted.org/{filename}", requirements_files[0])
            self.assertIn(f"--hash=sha256:{HASH}", requirements_files[0])

            path_tools["pip3"] = None
            with patch.object(verification.shutil, "which", side_effect=path_tools.get), \
                    patch.object(verification.subprocess, "run", side_effect=AssertionError("must not download")) as run:
                blocked = verification.verify(root, inventory_report, checked, [])

            self.assertEqual(blocked["outcome"], "blocked")
            self.assertTrue(any(finding["code"] == "pip_missing" for finding in blocked["findings"]))
            self.assertEqual(blocked["results"][0]["status"], "blocked")
            run.assert_not_called()

    def test_fresh_isolated_cache_dirs_preserve_normal_cache_and_hash_check_wheel(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            guard = root / "scripts" / "dependency_command.py"
            guard.parent.mkdir()
            guard.write_text("# fake guard path; subprocess intercepted\n", encoding="utf-8")
            normal_cache = root / "normal-cache"
            normal_cache.mkdir()
            sentinel = normal_cache / "sentinel"
            sentinel.write_text("preserve", encoding="utf-8")
            filename = "demo_pkg-1.0-py3-none-any.whl"
            second_filename = "demo_pkg-1.0-cp314-cp314-manylinux_2_28_x86_64.whl"
            second_payload = b"second wheel payload"
            second_hash = hashlib.sha256(second_payload).hexdigest()
            item = {
                "name": "demo-pkg", "normalized_name": "demo-pkg", "version": "1.0", "source": "registry",
                "artifacts": [{"filename": filename, "kind": "wheel"}, {"filename": second_filename, "kind": "wheel"}],
            }
            inventory_report = {"python": {"locked": [item]}, "terraform": {"requirements": []}, "other": []}
            check = [{
                "name": "demo-pkg", "normalized_name": "demo-pkg", "version": "1.0", "status": "pass", "source": "registry", "locked_artifacts": [
                    {"filename": filename, "registry_url": f"https://files.pythonhosted.org/{filename}", "sha256": HASH, "status": "eligible"},
                    {"filename": second_filename, "registry_url": f"https://files.pythonhosted.org/{second_filename}", "sha256": second_hash, "status": "eligible"},
                ],
            }]
            temp_dirs: list[str] = []
            captured_envs: list[dict[str, str]] = []

            def run_fake(command, *, cwd, env, text, stdout, stderr, check):
                captured_envs.append(dict(env))
                destination = Path(command[command.index("--dest") + 1])
                temp_dirs.append(str(destination))
                requirements = Path(command[command.index("-r") + 1]).read_text(encoding="utf-8")
                target_filename = Path(urlparse(requirements.split()[2]).path).name
                fixture_payload = {filename: b"wheel payload", second_filename: second_payload}[target_filename]
                (destination / target_filename).write_bytes(fixture_payload)
                return types.SimpleNamespace(returncode=0, stdout="downloaded", stderr="")

            fake_packaging = types.ModuleType("packaging")
            fake_utils = types.ModuleType("packaging.utils")
            fake_utils.parse_wheel_filename = lambda _name: (None, None, None, {"tag"})
            fake_packaging.utils = fake_utils
            with patch.dict(sys.modules, {"packaging": fake_packaging, "packaging.utils": fake_utils}), \
                    patch.object(verification, "_wheel_targets", side_effect=lambda filename: [{"platform": "any", "python_version": "315", "implementation": "cp", "abi": "cp315"}] if filename.endswith("py3-none-any.whl") else [{"platform": "manylinux_2_28_x86_64", "python_version": "314", "implementation": "cp", "abi": "cp314"}]), \
                    patch.object(verification.shutil, "which", side_effect=lambda name: "/fake/sfw" if name == "sfw" else "/fake/pip"), \
                    patch.object(verification.subprocess, "run", side_effect=run_fake), \
                    patch.dict(os.environ, {"PIP_CACHE_DIR": str(normal_cache)}, clear=False):
                first = verification.verify(root, inventory_report, check, [])
                second = verification.verify(root, inventory_report, check, [])
            self.assertEqual(first["outcome"], "pass")
            self.assertEqual(second["outcome"], "pass")
            self.assertEqual(len(set(temp_dirs)), 4)
            self.assertNotEqual(captured_envs[0]["HOME"], captured_envs[2]["HOME"])
            self.assertNotEqual(captured_envs[0]["PIP_CACHE_DIR"], captured_envs[2]["PIP_CACHE_DIR"])
            self.assertNotEqual(captured_envs[0]["PIP_CACHE_DIR"], str(normal_cache))
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "preserve")
            self.assertEqual({row["filename"] for row in first["results"][0]["artifacts"]}, {filename, second_filename})
            self.assertTrue(all(row["status"] == "hash_verified" for row in first["results"][0]["artifacts"]))

    def test_multi_platform_wheel_targets_cover_each_tag_platform(self):
        targets = verification._wheel_targets("demo_pkg-1.0-cp313-cp313-manylinux_2_28_x86_64.manylinux_2_31_x86_64.whl")
        self.assertEqual({target["platform"] for target in targets}, {"manylinux_2_28_x86_64", "manylinux_2_31_x86_64"})

    def test_non_security_check_blocker_does_not_prevent_fresh_artifact_verification(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            guard = root / "scripts" / "dependency_command.py"
            guard.parent.mkdir()
            guard.write_text("# intercepted\n", encoding="utf-8")
            filename = "demo_pkg-1.0-py3-none-any.whl"
            item = {"name": "demo-pkg", "normalized_name": "demo-pkg", "version": "1.0", "source": "registry", "artifacts": [{"filename": filename}]}
            checked = [{
                "name": "demo-pkg", "normalized_name": "demo-pkg", "version": "1.0", "status": "pass", "source": "registry",
                "lock_key": verification._occurrences([item])[0]["lock_key"],
                "locked_artifacts": [{"filename": filename, "registry_url": f"https://files.pythonhosted.org/{filename}", "sha256": HASH, "status": "eligible"}],
            }]
            calls = []

            def write_wheel(command, **_kwargs):
                calls.append(command)
                destination = Path(command[command.index("--dest") + 1])
                (destination / filename).write_bytes(b"wheel payload")
                return types.SimpleNamespace(returncode=0)

            with patch.object(verification.shutil, "which", side_effect=lambda name: "/fake/tool"), patch.object(verification.subprocess, "run", side_effect=write_wheel):
                report = verification.verify(root, {"python": {"locked": [item]}, "terraform": {"requirements": []}, "other": []}, checked, [{"severity": "blocker", "code": "candidate_gap", "message": "runtime candidate compatibility is unproven"}])
            self.assertEqual(len(calls), 1)
            self.assertEqual(report["results"][0]["artifacts"][0]["status"], "hash_verified")
            self.assertEqual(report["outcome"], "blocked")

    def test_check_security_network_finding_stops_before_download(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            guard = root / "scripts" / "dependency_command.py"
            guard.parent.mkdir()
            guard.write_text("# intercepted\n", encoding="utf-8")
            item = {"name": "demo-pkg", "normalized_name": "demo-pkg", "version": "1.0", "source": "registry", "artifacts": []}
            checked = [{"name": "demo-pkg", "version": "1.0", "source": "registry", "locked_artifacts": [{"filename": "demo.whl", "status": "eligible"}]}]
            with patch.object(verification.shutil, "which", return_value="/fake/tool"), patch.object(verification.subprocess, "run", side_effect=AssertionError("must not download")):
                report = verification.verify(root, {"python": {"locked": [item]}, "terraform": {"requirements": []}, "other": []}, checked, [{"severity": "blocker", "code": "network_error", "message": "metadata request failed"}])
            self.assertEqual(report["outcome"], "blocked")
            self.assertEqual(report["results"][0]["status"], "not_attempted")
            self.assertEqual(report["findings"][-1]["code"], "security_network_stop")

    def test_hash_mismatch_stops_the_remaining_locked_batch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            guard = root / "scripts" / "dependency_command.py"
            guard.parent.mkdir()
            guard.write_text("# intercepted\n", encoding="utf-8")
            first_name = "demo_pkg-1.0-py3-none-any.whl"
            second_name = "next_pkg-1.0-py3-none-any.whl"
            items = [
                {"name": name, "normalized_name": name.replace("_", "-"), "version": "1.0", "source": "registry", "artifacts": [{"filename": filename}]}
                for name, filename in (("demo_pkg", first_name), ("next_pkg", second_name))
            ]
            checked = [
                {"name": item["name"], "normalized_name": item["normalized_name"], "version": "1.0", "source": "registry", "status": "pass", "lock_key": verification._occurrences([item])[0]["lock_key"], "locked_artifacts": [{"filename": item["artifacts"][0]["filename"], "registry_url": f"https://files.pythonhosted.org/{item['artifacts'][0]['filename']}", "sha256": HASH, "status": "eligible"}]}
                for item in items
            ]
            calls = []

            def wrong_payload(command, **_kwargs):
                calls.append(command)
                destination = Path(command[command.index("--dest") + 1])
                filename = first_name if len(calls) == 1 else second_name
                (destination / filename).write_bytes(b"wrong payload")
                return types.SimpleNamespace(returncode=0)

            with patch.object(verification.shutil, "which", side_effect=lambda name: "/fake/tool"), patch.object(verification.subprocess, "run", side_effect=wrong_payload):
                outcome = verification.verify(root, {"python": {"locked": items}, "terraform": {"requirements": []}, "other": []}, checked, [])
            self.assertEqual(outcome["outcome"], "blocked")
            self.assertEqual(len(calls), 1)
            self.assertTrue(any(row["code"] == "download_hash_mismatch" for row in outcome["findings"]))


if __name__ == "__main__":
    unittest.main()
