from __future__ import annotations

import json
import tempfile
import unittest

from support.bridge_harness import BridgeHarness


class ProxyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.harness = BridgeHarness(self.tmp.name)
        self.tokens = self.harness.complete_oauth()
        self.auth = {"Authorization": f"Bearer {self.tokens['access_token']}"}

    def tearDown(self) -> None:
        self.harness.close()
        self.tmp.cleanup()

    def test_sessions_are_forwarded_and_returned(self) -> None:
        status, headers, raw = self.harness.request(
            "POST",
            "/mcp",
            data=b'{"jsonrpc":"2.0","id":1,"method":"initialize"}',
            headers={**self.auth, "Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("mcp-session-id"), "sess-test-1")
        status, headers, raw = self.harness.request(
            "POST",
            "/mcp",
            data=b'{"jsonrpc":"2.0","id":2,"method":"tools/list"}',
            headers={
                **self.auth,
                "Content-Type": "application/json",
                "mcp-session-id": "sess-test-1",
            },
        )
        body = json.loads(raw)
        self.assertEqual(body["result"]["echo_session"], "sess-test-1")
        status, _, raw = self.harness.request(
            "DELETE",
            "/mcp",
            headers={**self.auth, "mcp-session-id": "sess-test-1"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.harness.upstream.requests[-1]["method"], "DELETE")
        self.assertEqual(self.harness.upstream.requests[-1]["headers"].get("mcp-session-id"), "sess-test-1")

    def test_streaming_is_passed_through(self) -> None:
        status, headers, raw = self.harness.request(
            "GET",
            "/mcp",
            headers={**self.auth, "Accept": "text/event-stream", "mcp-session-id": "sess-test-1"},
        )
        self.assertEqual(status, 200)
        self.assertIn("text/event-stream", headers.get("content-type", ""))
        self.assertIn(b"event: message", raw)
        self.assertIn(b"{\"ok\":true}", raw)
        self.assertIn(b"{\"done\":true}", raw)

    def test_header_stripping(self) -> None:
        status, headers, _ = self.harness.request(
            "POST",
            "/mcp",
            data=b"{}",
            headers={
                **self.auth,
                "Content-Type": "application/json",
                "Cookie": "session=client-cookie",
                "X-Forwarded-For": "client-forwarded",
                "X-Real-IP": "client-forwarded",
                "X-Owner-Secret": "should-not-travel",
            },
        )
        self.assertEqual(status, 200)
        seen = self.harness.upstream.requests[-1]["headers"]
        self.assertNotIn("authorization", seen)
        self.assertNotIn("cookie", seen)
        self.assertNotIn("x-forwarded-for", seen)
        self.assertNotIn("x-real-ip", seen)
        self.assertNotIn("x-owner-secret", seen)
        self.assertEqual(seen.get("content-type"), "application/json")
        self.assertNotIn("set-cookie", headers)
        self.assertNotIn("server", headers)
        self.assertNotIn("x-powered-by", headers)
        self.assertEqual(headers.get("mcp-session-id"), "sess-test-1")

    def test_full_profile_is_refused(self) -> None:
        status, _, body = self.harness.json(
            "POST",
            "/mcp/full",
            data=b"{}",
            headers={**self.auth, "Content-Type": "application/json"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(body["error"], "forbidden")
        self.assertEqual(self.harness.upstream.requests, [])


if __name__ == "__main__":
    unittest.main()
