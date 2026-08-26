"""Loopback HTTP server: OAuth front door plus Streamable HTTP reverse proxy."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from .config import BridgeConfig, ConfigError
from .constants import DEFAULT_MCP_PATH
from .oauth import OAuthProvider
from .proxy import UpstreamProxy

AUTH_FAIL = {"error": "invalid_token", "error_description": "Unauthorized"}


class BridgeApp:
    def __init__(self, config: BridgeConfig, oauth: OAuthProvider | None = None):
        config.require_ready()
        self.config = config
        self.oauth = oauth or OAuthProvider(config)
        self.proxy = UpstreamProxy(config)

    def www_authenticate(self) -> str:
        metadata = f"{self.config.issuer_url}/.well-known/oauth-protected-resource"
        return f'Bearer realm="mcp", resource_metadata="{metadata}"'


def make_handler(app: BridgeApp):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def version_string(self) -> str:
            return ""

        def send_response(self, code: int, message: str | None = None) -> None:
            self.send_response_only(code, message)
            self.send_header("Date", self.date_time_string())

        def log_message(self, fmt: str, *args: Any) -> None:
            message = fmt % args
            lowered = message.lower()
            if "bearer " in lowered or "secret=" in lowered or "code_verifier" in lowered:
                return
            super().log_message("%s", "<redacted>" if "authorization" in lowered else message)

        def _host_allowed(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0].strip().lower()
            return bool(host) and host in {item.lower() for item in app.config.allowed_hosts}

        def _send(self, status: int, body: bytes, headers: list[tuple[str, str]] | None = None) -> None:
            self.send_response(status)
            outgoing = headers or [("Content-Type", "application/json; charset=utf-8")]
            has_length = any(key.lower() == "content-length" for key, _ in outgoing)
            if not has_length:
                outgoing.append(("Content-Length", str(len(body))))
            outgoing.append(("Cache-Control", "no-store"))
            for key, value in outgoing:
                self.send_header(key, value)
            self.end_headers()
            if body and self.command != "HEAD":
                self.wfile.write(body)
                self.wfile.flush()

        def _send_json(self, status: int, payload: dict[str, Any], extra: list[tuple[str, str]] | None = None) -> None:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            headers = [("Content-Type", "application/json; charset=utf-8")]
            if extra:
                headers.extend(extra)
            self._send(status, body, headers)

        def _read_body(self) -> bytes:
            length = int(self.headers.get("Content-Length") or 0)
            if length < 0 or length > app.config.max_payload_bytes:
                raise ValueError("payload too large")
            return self.rfile.read(length) if length else b""

        def _read_json(self) -> dict[str, Any]:
            raw = self._read_body()
            if not raw:
                return {}
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON object required")
            return data

        def _read_form(self) -> dict[str, str]:
            raw = self._read_body().decode("utf-8", "replace")
            parsed = parse_qs(raw, keep_blank_values=True)
            return {key: (values[0] if values else "") for key, values in parsed.items()}

        def do_GET(self) -> None:
            self._dispatch()

        def do_POST(self) -> None:
            self._dispatch()

        def do_DELETE(self) -> None:
            self._dispatch()

        def do_HEAD(self) -> None:
            self._dispatch()

        def _dispatch(self) -> None:
            if not self._host_allowed():
                self._send_json(421, {"error": "invalid_host"})
                return
            parsed = urlparse(self.path)
            path = parsed.path or "/"
            if path in {"/health", "/healthz"}:
                self._send_json(200, {"status": "ok"})
                return
            if path in {
                "/.well-known/oauth-protected-resource",
                "/.well-known/oauth-protected-resource/mcp",
            }:
                self._send_json(200, app.oauth.protected_resource_metadata())
                return
            if path == "/.well-known/oauth-authorization-server":
                self._send_json(200, app.oauth.authorization_server_metadata())
                return
            if path == "/register" and self.command == "POST":
                self._register()
                return
            if path == "/authorize" and self.command == "GET":
                self._authorize(parsed)
                return
            if path == "/oauth/approve":
                self._approve(parsed)
                return
            if path == "/token" and self.command == "POST":
                self._token()
                return
            if path == DEFAULT_MCP_PATH or path.startswith(DEFAULT_MCP_PATH + "/"):
                self._mcp(path)
                return
            self._send_json(404, {"error": "not_found"})

        def _register(self) -> None:
            try:
                client = app.oauth.register_client(self._read_json())
            except ValueError as exc:
                self._send_json(400, {"error": "invalid_client_metadata", "error_description": str(exc)})
                return
            except json.JSONDecodeError:
                self._send_json(400, {"error": "invalid_client_metadata"})
                return
            self._send_json(201, client.to_dict())

        def _authorize(self, parsed) -> None:
            params = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            try:
                location = app.oauth.begin_authorization(params)
            except ValueError as exc:
                self._send_json(400, {"error": "invalid_request", "error_description": str(exc)})
                return
            self._send(302, b"", [("Location", location), ("Content-Length", "0")])

        def _approve(self, parsed) -> None:
            if self.command == "GET":
                request_id = parse_qs(parsed.query).get("request", [""])[0]
                status, body = app.oauth.approval_page(request_id)
                self._send(status, body.encode("utf-8"), [("Content-Type", "text/html; charset=utf-8")])
                return
            form = self._read_form()
            request_id = form.get("request") or ""
            try:
                location = app.oauth.complete_approval(request_id, form.get("secret") or "", form.get("action") or "deny")
            except PermissionError:
                status, body = app.oauth.approval_page(request_id, invalid=True)
                self._send(403, body.encode("utf-8"), [("Content-Type", "text/html; charset=utf-8")])
                return
            except ValueError:
                status, body = app.oauth.approval_page(request_id)
                self._send(status, body.encode("utf-8"), [("Content-Type", "text/html; charset=utf-8")])
                return
            self._send(302, b"", [("Location", location), ("Content-Length", "0")])

        def _token(self) -> None:
            form = self._read_form()
            try:
                if form.get("grant_type") == "refresh_token":
                    issued = app.oauth.exchange_refresh(form)
                else:
                    issued = app.oauth.exchange_code(form)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(
                200,
                {
                    "access_token": issued.access_token,
                    "refresh_token": issued.refresh_token,
                    "token_type": issued.token_type,
                    "expires_in": issued.expires_in,
                    "scope": issued.scope,
                },
            )

        def _mcp(self, path: str) -> None:
            auth = self.headers.get("Authorization") or ""
            scheme, _, token = auth.partition(" ")
            if scheme.lower() != "bearer" or not token.strip():
                self._send_json(401, AUTH_FAIL, [("WWW-Authenticate", app.www_authenticate())])
                return
            access = app.oauth.authenticate_access(token.strip())
            if access is None:
                self._send_json(401, AUTH_FAIL, [("WWW-Authenticate", app.www_authenticate())])
                return
            try:
                body = self._read_body()
                proxied = app.proxy.forward(
                    self.command,
                    path,
                    self.headers.items(),
                    body,
                    client_id=str(access.get("client_id") or "mcp-client"),
                )
            except ConfigError as exc:
                self._send_json(403, {"error": "forbidden", "error_description": str(exc)})
                return
            except Exception:
                self._send_json(502, {"error": "upstream_unavailable"})
                return
            if proxied.chunks is not None:
                self.send_response(proxied.status, proxied.reason)
                for key, value in proxied.headers:
                    self.send_header(key, value)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                for chunk in proxied.chunks:
                    self.wfile.write(chunk)
                    self.wfile.flush()
                return
            self._send(proxied.status, proxied.body or b"", proxied.headers)

    return Handler


def serve(config: BridgeConfig) -> ThreadingHTTPServer:
    app = BridgeApp(config)
    server = ThreadingHTTPServer((config.bind_host, config.bind_port), make_handler(app))
    return server
