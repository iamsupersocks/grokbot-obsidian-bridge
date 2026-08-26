"""Start a loopback bridge against a fake upstream."""

from __future__ import annotations

import json
import secrets
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from obsidian_bridge.config import BridgeConfig
from obsidian_bridge.oauth import pkce_challenge
from obsidian_bridge.server import BridgeApp, make_handler

from .fake_upstream import FakeUpstream

OWNER = "a" * 32
UPSTREAM_JWT_SECRET = "b" * 64
PUBLIC_BASE = "https://mcp.example.com"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


class BridgeHarness:
    def __init__(self, tmp_path: Path | str) -> None:
        self.upstream = FakeUpstream().start()
        clients = Path(tmp_path) / "oauth-clients.json"
        self.config = BridgeConfig(
            secret=OWNER,
            secret_configured=True,
            public_base_url=PUBLIC_BASE,
            allowed_hosts=["localhost", "127.0.0.1", "mcp.example.com"],
            bind_host="127.0.0.1",
            bind_port=0,
            upstream_url=self.upstream.url,
            upstream_jwt_secret=UPSTREAM_JWT_SECRET,
            upstream_jwt_configured=True,
            oauth_clients_file=str(clients),
        )
        app = BridgeApp(self.config)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address[:2]
        self.base = f"http://{host}:{port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.upstream.stop()

    def request(
        self,
        method: str,
        path: str,
        *,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
        form: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        body = data
        outgoing = {"Host": "127.0.0.1"}
        if headers:
            outgoing.update(headers)
        if form is not None:
            from urllib.parse import urlencode

            body = urlencode(form).encode("utf-8")
            outgoing.setdefault("Content-Type", "application/x-www-form-urlencoded")
        req = Request(self.base + path, data=body, headers=outgoing, method=method)
        opener = build_opener(_NoRedirect)
        try:
            with opener.open(req, timeout=5) as response:
                return response.status, {key.lower(): value for key, value in response.headers.items()}, response.read()
        except HTTPError as exc:
            try:
                return exc.code, {key.lower(): value for key, value in exc.headers.items()}, exc.read()
            finally:
                exc.close()

    def json(self, method: str, path: str, **kwargs: Any) -> tuple[int, dict[str, str], Any]:
        status, headers, raw = self.request(method, path, **kwargs)
        payload = json.loads(raw.decode("utf-8")) if raw else {}
        return status, headers, payload

    def complete_oauth(self) -> dict[str, str]:
        verifier = secrets.token_urlsafe(64)
        challenge = pkce_challenge(verifier)
        status, _, client = self.json(
            "POST",
            "/register",
            data=json.dumps(
                {
                    "client_name": "test-client",
                    "redirect_uris": ["http://127.0.0.1:9/callback"],
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        if status != 201:
            raise AssertionError(f"register failed: {status} {client}")
        query = (
            "/authorize?response_type=code"
            f"&client_id={client['client_id']}"
            "&redirect_uri=http://127.0.0.1:9/callback"
            f"&code_challenge={challenge}"
            "&code_challenge_method=S256"
            "&resource=https://mcp.example.com/mcp"
            "&state=xyz"
        )
        status, headers, _ = self.request("GET", query)
        if status != 302:
            raise AssertionError(f"authorize failed: {status}")
        request_id = parse_qs(urlparse(headers["location"]).query)["request"][0]
        status, headers, _ = self.request(
            "POST",
            "/oauth/approve",
            form={"request": request_id, "secret": OWNER, "action": "approve"},
        )
        if status != 302:
            raise AssertionError(f"approve failed: {status}")
        code = parse_qs(urlparse(headers["location"]).query)["code"][0]
        status, _, token = self.json(
            "POST",
            "/token",
            form={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": "http://127.0.0.1:9/callback",
                "client_id": client["client_id"],
                "code_verifier": verifier,
                "resource": "https://mcp.example.com/mcp",
            },
        )
        if status != 200:
            raise AssertionError(f"token failed: {status} {token}")
        token["client_id"] = client["client_id"]
        return token
