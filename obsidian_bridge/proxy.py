"""Authenticated Streamable HTTP forwarder to a loopback Optimike backend."""

from __future__ import annotations

import http.client
import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Iterable, Iterator
from urllib.parse import urlsplit

from .config import BridgeConfig, ConfigError
from .constants import DEFAULT_MCP_PATH, FORBIDDEN_MCP_SUFFIXES
from .headers import strip_inbound, strip_outbound


@dataclass
class ProxiedResponse:
    status: int
    reason: str
    headers: list[tuple[str, str]]
    body: bytes | None = None
    chunks: Iterable[bytes] | None = None

    def iter_body(self) -> Iterator[bytes]:
        if self.chunks is not None:
            yield from self.chunks
            return
        if self.body:
            yield self.body


class UpstreamProxy:
    def __init__(self, config: BridgeConfig):
        problems = []
        parsed = urlsplit(config.upstream_url)
        if parsed.scheme != "http" or not parsed.hostname:
            problems.append("upstream URL is not a loopback HTTP target")
        if parsed.path.rstrip("/") in {item.rstrip("/") for item in FORBIDDEN_MCP_SUFFIXES}:
            problems.append("upstream full profile is refused")
        if problems:
            raise ConfigError("; ".join(problems))
        self._config = config
        self._host = parsed.hostname or "127.0.0.1"
        self._port = parsed.port or 80
        self._base_path = parsed.path or DEFAULT_MCP_PATH

    def _internal_token(self, client_id: str) -> str:
        secret = self._config.upstream_jwt_secret
        if not secret:
            raise ConfigError("upstream JWT secret is not configured")
        now = int(time.time())
        header = {"alg": "HS256", "typ": "JWT"}
        payload = {
            "cid": client_id,
            "scope": "obsidian",
            "sub": "bridge-owner",
            "iss": "grokbot-obsidian-bridge",
            "iat": now,
            "exp": now + 60,
            "jti": secrets.token_urlsafe(16),
        }

        def encoded(value: dict[str, object]) -> str:
            raw = json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8")
            return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

        signing_input = f"{encoded(header)}.{encoded(payload)}"
        signature = hmac.new(secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256).digest()
        return f"{signing_input}.{base64.urlsafe_b64encode(signature).decode('ascii').rstrip('=')}"

    def _upstream_path(self, request_path: str) -> str:
        path = request_path.split("?", 1)[0]
        lowered = path.lower()
        if lowered.endswith("/full") or lowered == "/mcp/full":
            raise ConfigError("full tool profile is fail-closed")
        if path in {"", "/"}:
            return self._base_path
        if path == DEFAULT_MCP_PATH or path.startswith(DEFAULT_MCP_PATH + "/"):
            # Unqualified /mcp stays standard. Extra suffixes except session-less
            # identity are refused so /mcp/full cannot be smuggled.
            suffix = path[len(DEFAULT_MCP_PATH) :]
            if suffix in {"", "/"}:
                return self._base_path
            raise ConfigError("non-standard MCP path is refused")
        raise ConfigError("only /mcp is proxied")

    def forward(
        self,
        method: str,
        path: str,
        headers: Iterable[tuple[str, str]] | dict[str, str],
        body: bytes | None,
        *,
        client_id: str,
    ) -> ProxiedResponse:
        target = self._upstream_path(path)
        outbound = strip_inbound(headers)
        outbound.append(("Authorization", f"Bearer {self._internal_token(client_id)}"))
        outbound.append(("Host", f"{self._host}:{self._port}"))
        timeout = self._config.request_timeout_seconds
        conn = http.client.HTTPConnection(self._host, self._port, timeout=timeout)
        try:
            conn.request(method.upper(), target, body=body or b"", headers=dict(outbound))
            response = conn.getresponse()
            forwarded = strip_outbound(response.getheaders())
            content_type = (response.getheader("Content-Type") or "").lower()
            if "text/event-stream" in content_type:
                return ProxiedResponse(
                    status=response.status,
                    reason=response.reason,
                    headers=forwarded,
                    chunks=_stream_chunks(response, conn),
                )
            payload = response.read()
            conn.close()
            return ProxiedResponse(
                status=response.status,
                reason=response.reason,
                headers=forwarded,
                body=payload,
            )
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
            raise


def _stream_chunks(response: http.client.HTTPResponse, conn: http.client.HTTPConnection) -> Iterator[bytes]:
    try:
        while True:
            chunk = response.read(8192)
            if not chunk:
                break
            yield chunk
    finally:
        try:
            conn.close()
        except Exception:
            pass
