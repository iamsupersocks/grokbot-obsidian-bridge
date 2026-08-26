from __future__ import annotations

import json
import secrets
import tempfile
import unittest
from urllib.parse import parse_qs, urlparse

from obsidian_bridge.oauth import pkce_challenge

from support.bridge_harness import OWNER, BridgeHarness


class OAuthFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.harness = BridgeHarness(self.tmp.name)

    def tearDown(self) -> None:
        self.harness.close()
        self.tmp.cleanup()

    def test_discovery_and_dcr(self) -> None:
        status, _, resource = self.harness.json("GET", "/.well-known/oauth-protected-resource")
        self.assertEqual(status, 200)
        self.assertEqual(resource["resource"], "https://mcp.example.com/mcp")
        status, _, issuer = self.harness.json("GET", "/.well-known/oauth-authorization-server")
        self.assertEqual(status, 200)
        self.assertEqual(issuer["code_challenge_methods_supported"], ["S256"])
        self.assertIn("/register", issuer["registration_endpoint"])
        status, _, client = self.harness.json(
            "POST",
            "/register",
            data=json.dumps({"redirect_uris": ["http://127.0.0.1:9/callback"]}).encode(),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 201)
        self.assertTrue(client["client_id"])
        status, _, err = self.harness.json(
            "POST",
            "/register",
            data=json.dumps({"client_name": "no-uris"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(err["error"], "invalid_client_metadata")

    def test_pkce_plain_and_wrong_verifier_fail(self) -> None:
        status, _, client = self.harness.json(
            "POST",
            "/register",
            data=json.dumps({"redirect_uris": ["http://127.0.0.1:9/callback"]}).encode(),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 201)
        status, _, err = self.harness.json(
            "GET",
            "/authorize?response_type=code"
            f"&client_id={client['client_id']}"
            "&redirect_uri=http://127.0.0.1:9/callback"
            "&code_challenge=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
            "&code_challenge_method=plain"
            "&resource=https://mcp.example.com/mcp",
        )
        self.assertEqual(status, 400)
        self.assertIn("plain", err["error_description"])

        verifier = secrets.token_urlsafe(64)
        tokens = self.harness.complete_oauth()
        # complete_oauth already succeeded; now mint a code and break PKCE.
        challenge = pkce_challenge(verifier)
        status, headers, _ = self.harness.request(
            "GET",
            "/authorize?response_type=code"
            f"&client_id={tokens['client_id']}"
            "&redirect_uri=http://127.0.0.1:9/callback"
            f"&code_challenge={challenge}"
            "&code_challenge_method=S256"
            "&resource=https://mcp.example.com/mcp",
        )
        self.assertEqual(status, 302)
        request_id = parse_qs(urlparse(headers["location"]).query)["request"][0]
        status, headers, _ = self.harness.request(
            "POST",
            "/oauth/approve",
            form={"request": request_id, "secret": OWNER, "action": "approve"},
        )
        code = parse_qs(urlparse(headers["location"]).query)["code"][0]
        status, _, err = self.harness.json(
            "POST",
            "/token",
            form={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": "http://127.0.0.1:9/callback",
                "client_id": tokens["client_id"],
                "code_verifier": "wrong-verifier-wrong-verifier-wrong-verif",
                "resource": "https://mcp.example.com/mcp",
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(err["error"], "invalid_grant")

    def test_owner_approval_and_refresh_rotation(self) -> None:
        status, headers, _ = self.harness.request("GET", "/mcp")
        self.assertEqual(status, 401)
        self.assertIn("resource_metadata=", headers.get("www-authenticate", ""))

        tokens = self.harness.complete_oauth()
        status, _, err = self.harness.json(
            "POST",
            "/mcp",
            data=b"{}",
            headers={"Authorization": f"Bearer {OWNER}", "Content-Type": "application/json"},
        )
        self.assertEqual(status, 401)

        status, _, body = self.harness.json(
            "POST",
            "/mcp",
            data=b'{"jsonrpc":"2.0","id":1,"method":"initialize"}',
            headers={
                "Authorization": f"Bearer {tokens['access_token']}",
                "Content-Type": "application/json",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(body["result"]["ok"])

        status, _, refreshed = self.harness.json(
            "POST",
            "/token",
            form={
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh_token"],
                "client_id": tokens["client_id"],
                "resource": "https://mcp.example.com/mcp",
            },
        )
        self.assertEqual(status, 200)
        self.assertNotEqual(refreshed["refresh_token"], tokens["refresh_token"])
        status, _, reuse = self.harness.json(
            "POST",
            "/token",
            form={
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh_token"],
                "client_id": tokens["client_id"],
                "resource": "https://mcp.example.com/mcp",
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(reuse["error"], "invalid_grant")

        status, headers, page = self.harness.request(
            "POST",
            "/register",
            data=json.dumps({"redirect_uris": ["http://127.0.0.1:9/callback"]}).encode(),
            headers={"Content-Type": "application/json"},
        )
        client = json.loads(page)
        verifier = secrets.token_urlsafe(64)
        status, headers, _ = self.harness.request(
            "GET",
            "/authorize?response_type=code"
            f"&client_id={client['client_id']}"
            "&redirect_uri=http://127.0.0.1:9/callback"
            f"&code_challenge={pkce_challenge(verifier)}"
            "&code_challenge_method=S256"
            "&resource=https://mcp.example.com/mcp",
        )
        request_id = parse_qs(urlparse(headers["location"]).query)["request"][0]
        status, _, html = self.harness.request(
            "POST",
            "/oauth/approve",
            form={"request": request_id, "secret": "definitely-not-the-owner-code", "action": "approve"},
        )
        self.assertEqual(status, 403)
        self.assertIn(b"Incorrect owner code", html)


if __name__ == "__main__":
    unittest.main()
