from __future__ import annotations

import json
import base64
import hashlib
import hmac
import tempfile
import unittest

from support.bridge_harness import BridgeHarness, UPSTREAM_JWT_SECRET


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
                "X-Owner-Secret": "should-not-travel",  # pragma: allowlist secret
            },
        )
        self.assertEqual(status, 200)
        seen = self.harness.upstream.requests[-1]["headers"]
        internal_auth = seen.get("authorization", "")
        self.assertTrue(internal_auth.startswith("Bearer "))
        self.assertNotEqual(internal_auth, self.auth["Authorization"])
        token = internal_auth.removeprefix("Bearer ")
        header, payload, signature = token.split(".")
        expected = hmac.new(
            UPSTREAM_JWT_SECRET.encode("utf-8"),
            f"{header}.{payload}".encode("ascii"),
            hashlib.sha256,
        ).digest()
        actual = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        self.assertTrue(hmac.compare_digest(actual, expected))
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        self.assertEqual(claims["scope"], "obsidian")
        self.assertEqual(claims["iss"], "grokbot-obsidian-bridge")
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
