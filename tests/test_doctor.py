from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from obsidian_bridge.doctor import run_checks
from obsidian_bridge.installer import write_local_env

ROOT = Path(__file__).resolve().parents[1]


class DoctorTests(unittest.TestCase):
    def test_ready_tree_is_green_except_optional_env(self) -> None:
        checks = {item.name: item for item in run_checks(ROOT)}
        self.assertTrue(checks["overview-image"].ok)
        self.assertTrue(checks["not-vendored"].ok)
        self.assertTrue(checks["plugin.json"].ok)
        self.assertTrue(checks["skills/obsidian-bridge/SKILL.md"].ok)

    def test_env_and_mcp_after_install(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets").mkdir()
            (root / "assets" / "bridge-overview.png").write_bytes(b"png")
            for relpath in (
                "plugin.json",
                ".grok-plugin/plugin.json",
                ".codex-plugin/plugin.json",
                ".cursor-plugin/plugin.json",
                "skills/obsidian-bridge/SKILL.md",
                "docs/TUTORIAL.md",
                "docs/ARCHITECTURE.md",
                "docs/SECURITY.md",
                "docs/UPSTREAM.md",
            ):
                path = root / relpath
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("present\n", encoding="utf-8")
            write_local_env(root / ".env.local", public_base="https://mcp.example.com", hostname="mcp.example.com")
            payload = {
                "mcpServers": {
                    "obsidian-bridge": {
                        "type": "http",
                        "url": "https://mcp.example.com/mcp",
                        "tool_timeout_sec": 240,
                    }
                }
            }
            (root / "mcp.json").write_text(json.dumps(payload), encoding="utf-8")
            (root / ".mcp.json").write_text(json.dumps(payload), encoding="utf-8")
            os.chmod(root / ".env.local", stat.S_IRUSR | stat.S_IWUSR)
            checks = {item.name: item for item in run_checks(root)}
            self.assertTrue(checks["env-mode"].ok, checks["env-mode"].detail)
            self.assertTrue(checks["owner-code"].ok)
            self.assertTrue(checks["upstream-auth"].ok)
            self.assertFalse(checks["vault"].ok)
            self.assertTrue(checks["runtime-defaults"].ok)
            self.assertTrue(checks["mcp.json-url"].ok)
            self.assertTrue(checks["mcp.json-headers"].ok)
            self.assertTrue(checks["not-vendored"].ok)


if __name__ == "__main__":
    unittest.main()
