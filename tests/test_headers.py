from __future__ import annotations

import unittest

from obsidian_bridge.headers import strip_inbound, strip_outbound


class HeaderPolicyTests(unittest.TestCase):
    def test_strips_secrets_and_keeps_session(self) -> None:
        kept = dict(
            strip_inbound(
                {
                    "Authorization": "Bearer abc",
                    "Cookie": "a=b",
                    "X-Forwarded-For": "client",
                    "mcp-session-id": "sess",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                }
            )
        )
        self.assertNotIn("Authorization", kept)
        self.assertEqual(kept["mcp-session-id"], "sess")
        self.assertEqual(kept["Content-Type"], "application/json")

    def test_strips_backend_identity(self) -> None:
        kept = dict(
            strip_outbound(
                {
                    "Set-Cookie": "x=1",
                    "Server": "optimike",
                    "mcp-session-id": "sess",
                    "Content-Type": "text/event-stream",
                }
            )
        )
        self.assertNotIn("Set-Cookie", kept)
        self.assertNotIn("Server", kept)
        self.assertEqual(kept["mcp-session-id"], "sess")


if __name__ == "__main__":
    unittest.main()
