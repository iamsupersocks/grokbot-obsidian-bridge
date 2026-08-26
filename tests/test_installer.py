from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from obsidian_bridge.constants import UPSTREAM_COMMIT, UPSTREAM_TAG
from obsidian_bridge.installer import validate_endpoint
from obsidian_bridge.upstream import UpstreamPinError, verify_upstream_pin

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "scripts" / "install.sh"
OWNER_CODE_RE = r"^[0-9a-f]{64}$"


def _run(args: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(INSTALLER), *args],
        cwd=cwd or ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


class InstallerTests(unittest.TestCase):
    def test_script_is_local_and_auditable(self) -> None:
        text = INSTALLER.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/usr/bin/env bash"))
        self.assertIsNone(re.search(r"(?m)^\s*(curl|wget|sudo)\b", text))
        self.assertNotIn("| sh", text)
        self.assertNotIn("| bash", text)
        self.assertIn("--dry-run", text)
        self.assertIn("--non-interactive", text)
        self.assertIn(UPSTREAM_TAG, (ROOT / "obsidian_bridge" / "constants.py").read_text(encoding="utf-8"))
        self.assertIn(UPSTREAM_COMMIT, (ROOT / "obsidian_bridge" / "constants.py").read_text(encoding="utf-8"))

    def test_dry_run_does_not_write_or_leak_owner_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            before = {path.name for path in target.iterdir()}
            result = _run(
                [
                    "--dry-run",
                    "--non-interactive",
                    "--root",
                    str(target),
                    "--endpoint",
                    "https://mcp.example.com/mcp",
                ]
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual({path.name for path in target.iterdir()}, before)
            self.assertIn("dry-run", result.stdout)
            self.assertIn("mode 600", result.stdout)
            self.assertIn("would not start", result.stdout)
            self.assertNotRegex(result.stdout, OWNER_CODE_RE)
            self.assertNotRegex(result.stderr, OWNER_CODE_RE)

    def test_dry_run_rejects_unsafe_endpoint(self) -> None:
        result = _run(
            [
                "--dry-run",
                "--non-interactive",
                "--endpoint",
                "http://mcp.example.com/mcp",
            ]
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid endpoint", result.stderr)

    def test_non_interactive_writes_env_and_mcp_without_headers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            result = _run(
                [
                    "--non-interactive",
                    "--skip-venv",
                    "--skip-upstream",
                    "--root",
                    str(target),
                    "--endpoint",
                    "https://mcp.example.com/mcp",
                ]
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            env_file = target / ".env.local"
            self.assertTrue(env_file.is_file())
            self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)
            values = {}
            for line in env_file.read_text(encoding="utf-8").splitlines():
                if "=" in line and not line.startswith("#"):
                    key, value = line.split("=", 1)
                    values[key] = value
            self.assertRegex(values["OBSIDIAN_BRIDGE_SECRET"], OWNER_CODE_RE)
            self.assertRegex(values["OBSIDIAN_BRIDGE_UPSTREAM_JWT_SECRET"], OWNER_CODE_RE)
            self.assertNotEqual(
                values["OBSIDIAN_BRIDGE_SECRET"],
                values["OBSIDIAN_BRIDGE_UPSTREAM_JWT_SECRET"],
            )
            self.assertEqual(values["OBSIDIAN_RUNTIME_MODE"], "headless-readonly")
            self.assertEqual(values["MCP_TOOL_PROFILE"], "standard")
            self.assertEqual(values["MCP_WRITE_MODE"], "readonly")
            self.assertNotRegex(result.stdout, OWNER_CODE_RE)
            self.assertNotRegex(result.stderr, OWNER_CODE_RE)
            self.assertNotIn(values["OBSIDIAN_BRIDGE_SECRET"], result.stdout)
            self.assertNotIn(values["OBSIDIAN_BRIDGE_UPSTREAM_JWT_SECRET"], result.stdout)
            for name in ("mcp.json", ".mcp.json"):
                data = json.loads((target / name).read_text(encoding="utf-8"))
                server = data["mcpServers"]["obsidian-bridge"]
                self.assertEqual(server["url"], "https://mcp.example.com/mcp")
                self.assertNotIn("headers", server)
            self.assertFalse((target / ".runtime" / "upstream").exists())

    def test_endpoint_validation(self) -> None:
        with self.assertRaises(ValueError):
            validate_endpoint("https://mcp.example.com/mcp/full")
        with self.assertRaises(ValueError):
            validate_endpoint("https://user:pass@mcp.example.com/mcp")  # pragma: allowlist secret

    def test_verify_upstream_pin_on_fake_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "upstream"
            repo.mkdir()
            env = {**os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
                   "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"}
            subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
            (repo / "README").write_text("pin\n", encoding="utf-8")
            subprocess.run(["git", "add", "README"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "pin"], cwd=repo, check=True, capture_output=True, env=env)
            sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
            subprocess.run(["git", "tag", "v3.0.0"], cwd=repo, check=True, capture_output=True)
            self.assertEqual(verify_upstream_pin(repo, expected_tag="v3.0.0", expected_commit=sha), sha)
            with self.assertRaises(UpstreamPinError):
                verify_upstream_pin(repo, expected_tag="v3.0.0", expected_commit="0" * 40)


if __name__ == "__main__":
    unittest.main()
