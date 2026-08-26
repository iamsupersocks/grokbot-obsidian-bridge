from __future__ import annotations

import unittest

from obsidian_bridge.config import BridgeConfig, ConfigError, load_config
from obsidian_bridge.constants import MIN_SECRET_LEN
from obsidian_bridge.server import BridgeApp


class FailClosedTests(unittest.TestCase):
    def test_placeholder_secret_is_rejected(self) -> None:
        cfg = load_config(environ={"OBSIDIAN_BRIDGE_SECRET": "changeme"})
        self.assertFalse(cfg.secret_configured)
        self.assertIn("owner code", " ".join(cfg.validate_for_serve()))

    def test_short_secret_is_rejected(self) -> None:
        cfg = load_config(environ={"OBSIDIAN_BRIDGE_SECRET": "x" * (MIN_SECRET_LEN - 1)})
        self.assertFalse(cfg.secret_configured)

    def test_http_public_base_is_rejected(self) -> None:
        cfg = load_config(
            environ={
                "OBSIDIAN_BRIDGE_SECRET": "x" * 32,
                "OBSIDIAN_BRIDGE_PUBLIC_BASE_URL": "http://mcp.example.com",
            }
        )
        self.assertIsNone(cfg.public_base_url)

    def test_non_loopback_upstream_falls_back(self) -> None:
        cfg = load_config(
            environ={
                "OBSIDIAN_BRIDGE_SECRET": "x" * 32,
                "OBSIDIAN_BRIDGE_PUBLIC_BASE_URL": "https://mcp.example.com",
                "OBSIDIAN_BRIDGE_UPSTREAM_URL": "http://example.com/mcp",
            }
        )
        self.assertEqual(cfg.upstream_url, "http://127.0.0.1:3010/mcp")

    def test_write_or_full_mode_refuses_to_serve(self) -> None:
        base = {
            "secret": "x" * 32,
            "secret_configured": True,
            "public_base_url": "https://mcp.example.com",
            "upstream_url": "http://127.0.0.1:3010/mcp",
        }
        writable = BridgeConfig(**base, write_mode="full")
        self.assertIn("write mode", " ".join(writable.validate_for_serve()))
        live = BridgeConfig(**base, runtime_mode="live")
        self.assertIn("runtime mode", " ".join(live.validate_for_serve()))
        full = BridgeConfig(**base, tool_profile="full")
        self.assertIn("tool profile", " ".join(full.validate_for_serve()))
        with self.assertRaises(ConfigError):
            BridgeApp(writable)

    def test_wrong_upstream_pin_refuses_to_serve(self) -> None:
        cfg = BridgeConfig(
            secret="x" * 32,
            secret_configured=True,
            public_base_url="https://mcp.example.com",
            upstream_url="http://127.0.0.1:3010/mcp",
            upstream_commit="deadbeef",
        )
        self.assertTrue(any("upstream pin" in item for item in cfg.validate_for_serve()))

    def test_upstream_auth_is_required_and_distinct(self) -> None:
        base = {
            "secret": "x" * 32,
            "secret_configured": True,
            "public_base_url": "https://mcp.example.com",
            "upstream_url": "http://127.0.0.1:3010/mcp",
        }
        missing = BridgeConfig(**base)
        self.assertIn("upstream JWT", " ".join(missing.validate_for_serve()))
        reused = BridgeConfig(
            **base,
            upstream_jwt_secret="x" * 32,
            upstream_jwt_configured=True,
        )
        self.assertIn("must differ", " ".join(reused.validate_for_serve()))


if __name__ == "__main__":
    unittest.main()
