"""Single-owner OAuth 2.1 provider: DCR, PKCE S256, refresh, owner approval."""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlencode, urlsplit, urlunsplit

from .config import BridgeConfig
from .constants import (
    ACCESS_TTL_SECONDS,
    CODE_TTL_SECONDS,
    DEFAULT_SCOPE,
    PENDING_TTL_SECONDS,
    REFRESH_TTL_SECONDS,
)

TOKEN_PREFIX = "ob1"


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def unb64url(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return b64url(digest)


def _redirect(uri: str, **params: str) -> str:
    parsed = urlsplit(uri)
    query = parsed.query
    extra = urlencode({key: value for key, value in params.items() if value is not None})
    joined = f"{query}&{extra}" if query and extra else (query or extra)
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, joined, parsed.fragment))


@dataclass
class OAuthClient:
    client_id: str
    redirect_uris: list[str]
    client_name: str = "MCP client"
    token_endpoint_auth_method: str = "none"
    client_secret: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "client_id": self.client_id,
            "redirect_uris": self.redirect_uris,
            "client_name": self.client_name,
            "token_endpoint_auth_method": self.token_endpoint_auth_method,
        }
        if self.client_secret:
            payload["client_secret"] = self.client_secret
        return payload

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "OAuthClient":
        return cls(
            client_id=str(raw["client_id"]),
            redirect_uris=[str(item) for item in raw.get("redirect_uris") or []],
            client_name=str(raw.get("client_name") or "MCP client"),
            token_endpoint_auth_method=str(raw.get("token_endpoint_auth_method") or "none"),
            client_secret=raw.get("client_secret"),
        )


@dataclass
class AuthorizationRequest:
    client_id: str
    redirect_uri: str
    code_challenge: str
    state: Optional[str]
    resource: str
    scopes: list[str]
    expires_at: float


@dataclass
class AuthorizationCode:
    code: str
    client_id: str
    redirect_uri: str
    code_challenge: str
    resource: str
    scopes: list[str]
    expires_at: float
    subject: str = "owner"


@dataclass
class IssuedToken:
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: int = ACCESS_TTL_SECONDS
    scope: str = DEFAULT_SCOPE


@dataclass
class OAuthProvider:
    config: BridgeConfig
    clients: dict[str, OAuthClient] = field(default_factory=dict)
    pending: dict[str, AuthorizationRequest] = field(default_factory=dict)
    codes: dict[str, AuthorizationCode] = field(default_factory=dict)
    used_refresh: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        if not self.config.secret:
            raise ValueError("OAuth requires a configured owner code")
        self._key = hashlib.sha256(("obsidian-oauth-v1\0" + self.config.secret).encode()).digest()
        self._clients_path = Path(self.config.oauth_clients_file).expanduser()
        self._load_clients()

    def _load_clients(self) -> None:
        try:
            raw = json.loads(self._clients_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError, TypeError, json.JSONDecodeError):
            return
        if not isinstance(raw, dict):
            return
        for client_id, value in raw.items():
            if isinstance(value, dict):
                client = OAuthClient.from_dict(value)
                if client.client_id == client_id:
                    self.clients[client_id] = client

    def _save_clients(self) -> None:
        self._clients_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self._clients_path.with_suffix(self._clients_path.suffix + ".tmp")
        payload = {key: value.to_dict() for key, value in self.clients.items()}
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self._clients_path)
            os.chmod(self._clients_path, 0o600)
        finally:
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass

    def _prune(self) -> None:
        now = time.time()
        self.pending = {key: value for key, value in self.pending.items() if value.expires_at >= now}
        self.codes = {key: value for key, value in self.codes.items() if value.expires_at >= now}

    def protected_resource_metadata(self) -> dict[str, Any]:
        return {
            "resource": self.config.resource_url,
            "authorization_servers": [self.config.issuer_url],
            "bearer_methods_supported": ["header"],
            "scopes_supported": [DEFAULT_SCOPE],
        }

    def authorization_server_metadata(self) -> dict[str, Any]:
        issuer = self.config.issuer_url
        return {
            "issuer": issuer,
            "authorization_endpoint": f"{issuer}/authorize",
            "token_endpoint": f"{issuer}/token",
            "registration_endpoint": f"{issuer}/register",
            "revocation_endpoint": f"{issuer}/revoke",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": [DEFAULT_SCOPE],
            "resource_indicators_supported": True,
        }

    def register_client(self, body: dict[str, Any]) -> OAuthClient:
        redirect_uris = body.get("redirect_uris")
        if not isinstance(redirect_uris, list) or not redirect_uris:
            raise ValueError("redirect_uris are required")
        cleaned: list[str] = []
        for item in redirect_uris:
            uri = str(item).strip()
            parsed = urlsplit(uri)
            if parsed.scheme not in {"https", "http"} or not parsed.netloc:
                raise ValueError("redirect_uris must be absolute URLs")
            if parsed.username or parsed.password:
                raise ValueError("redirect_uris must not contain credentials")
            if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "localhost"}:
                raise ValueError("http redirect_uris are only allowed on loopback")
            cleaned.append(uri)
        client = OAuthClient(
            client_id=secrets.token_urlsafe(24),
            redirect_uris=cleaned,
            client_name=str(body.get("client_name") or "MCP client"),
            token_endpoint_auth_method="none",
        )
        self.clients[client.client_id] = client
        self._save_clients()
        return client

    def begin_authorization(self, params: dict[str, str]) -> str:
        self._prune()
        if params.get("response_type") != "code":
            raise ValueError("unsupported_response_type")
        if params.get("code_challenge_method") != "S256":
            raise ValueError("plain PKCE is refused")
        challenge = params.get("code_challenge") or ""
        if len(challenge) < 43:
            raise ValueError("code_challenge is required")
        client_id = params.get("client_id") or ""
        client = self.clients.get(client_id)
        if client is None:
            raise ValueError("unknown client")
        redirect_uri = params.get("redirect_uri") or ""
        if redirect_uri not in client.redirect_uris:
            raise ValueError("redirect_uri is not registered")
        resource = (params.get("resource") or "").rstrip("/")
        if resource != self.config.resource_url:
            raise ValueError("resource does not match this MCP server")
        request_id = secrets.token_urlsafe(24)
        self.pending[request_id] = AuthorizationRequest(
            client_id=client_id,
            redirect_uri=redirect_uri,
            code_challenge=challenge,
            state=params.get("state"),
            resource=resource,
            scopes=[DEFAULT_SCOPE],
            expires_at=time.time() + PENDING_TTL_SECONDS,
        )
        return f"{self.config.issuer_url}/oauth/approve?request={request_id}"

    def approval_page(self, request_id: str, invalid: bool = False) -> tuple[int, str]:
        self._prune()
        pending = self.pending.get(request_id)
        if pending is None:
            return 400, _page("Request expired", "Restart authentication from the MCP client.")
        client = self.clients.get(pending.client_id)
        name = client.client_name if client else "MCP client"
        warning = "<p>Incorrect owner code.</p>" if invalid else ""
        body = (
            "<!doctype html><meta charset=utf-8><title>Authorize Obsidian Bridge</title>"
            "<main><h1>Authorize Obsidian Bridge</h1><p>"
            + html.escape(name)
            + " is requesting read-only vault access through this bridge.</p>"
            + warning
            + "<form method=post action='/oauth/approve'>"
            "<input type=hidden name=request value='"
            + html.escape(request_id, quote=True)
            + "'>"
            "<label>Private owner code<input type=password name=secret required autocomplete=off></label>"
            "<button name=action value=approve>Authorize</button>"
            "<button name=action value=deny>Deny</button></form></main>"
        )
        return 200, body

    def complete_approval(self, request_id: str, owner_secret: str, action: str) -> str:
        self._prune()
        pending = self.pending.get(request_id)
        if pending is None:
            raise ValueError("expired")
        if action != "approve":
            self.pending.pop(request_id, None)
            return _redirect(pending.redirect_uri, error="access_denied", state=pending.state or "")
        provided = hashlib.sha256((owner_secret or "").encode()).digest()
        expected = hashlib.sha256((self.config.secret or "").encode()).digest()
        if not hmac.compare_digest(provided, expected):
            raise PermissionError("invalid owner code")
        self.pending.pop(request_id, None)
        code = secrets.token_urlsafe(32)
        self.codes[code] = AuthorizationCode(
            code=code,
            client_id=pending.client_id,
            redirect_uri=pending.redirect_uri,
            code_challenge=pending.code_challenge,
            resource=pending.resource,
            scopes=pending.scopes,
            expires_at=time.time() + CODE_TTL_SECONDS,
        )
        return _redirect(pending.redirect_uri, code=code, state=pending.state or "")

    def exchange_code(self, params: dict[str, str]) -> IssuedToken:
        self._prune()
        if params.get("grant_type") != "authorization_code":
            raise ValueError("unsupported_grant_type")
        client_id = params.get("client_id") or ""
        if client_id not in self.clients:
            raise ValueError("invalid_client")
        code = self.codes.get(params.get("code") or "")
        if code is None or code.client_id != client_id:
            raise ValueError("invalid_grant")
        if code.redirect_uri != (params.get("redirect_uri") or ""):
            raise ValueError("invalid_grant")
        resource = (params.get("resource") or "").rstrip("/")
        if resource != code.resource:
            raise ValueError("invalid_target")
        verifier = params.get("code_verifier") or ""
        if pkce_challenge(verifier) != code.code_challenge:
            raise ValueError("invalid_grant")
        self.codes.pop(code.code, None)
        return self._issue_tokens(client_id, code.scopes, code.resource)

    def exchange_refresh(self, params: dict[str, str]) -> IssuedToken:
        if params.get("grant_type") != "refresh_token":
            raise ValueError("unsupported_grant_type")
        client_id = params.get("client_id") or ""
        token = params.get("refresh_token") or ""
        payload = self.decode_token(token, "refresh")
        if payload is None or payload.get("client_id") != client_id:
            raise ValueError("invalid_grant")
        jti = str(payload.get("jti") or "")
        if not jti or jti in self.used_refresh:
            raise ValueError("invalid_grant")
        self.used_refresh.add(jti)
        resource = payload.get("resource") or self.config.resource_url
        requested = (params.get("resource") or resource).rstrip("/")
        if requested != resource:
            raise ValueError("invalid_target")
        return self._issue_tokens(client_id, payload.get("scopes") or [DEFAULT_SCOPE], resource)

    def authenticate_access(self, token: str) -> Optional[dict[str, Any]]:
        # The owner code is never a valid MCP bearer token.
        if token == (self.config.secret or ""):
            return None
        payload = self.decode_token(token, "access")
        if payload is None:
            return None
        resource = payload.get("resource") or ""
        if resource and resource != self.config.resource_url:
            return None
        return payload

    def _issue_tokens(self, client_id: str, scopes: list[str], resource: str) -> IssuedToken:
        access = self._encode_token("access", client_id, scopes, ACCESS_TTL_SECONDS, resource)
        refresh = self._encode_token("refresh", client_id, scopes, REFRESH_TTL_SECONDS, resource)
        return IssuedToken(
            access_token=access,
            refresh_token=refresh,
            scope=" ".join(scopes),
        )

    def _encode_token(
        self,
        kind: str,
        client_id: str,
        scopes: list[str],
        ttl: int,
        resource: str,
    ) -> str:
        now = int(time.time())
        payload = {
            "kind": kind,
            "client_id": client_id,
            "scopes": scopes,
            "iat": now,
            "exp": now + ttl,
            "jti": secrets.token_urlsafe(16),
            "resource": resource,
            "subject": "owner",
        }
        encoded = b64url(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
        signature = b64url(hmac.new(self._key, encoded.encode(), hashlib.sha256).digest())
        return f"{TOKEN_PREFIX}.{encoded}.{signature}"

    def decode_token(self, token: str, expected_kind: str) -> Optional[dict[str, Any]]:
        try:
            prefix, encoded, signature = token.split(".", 2)
            if prefix != TOKEN_PREFIX:
                return None
            expected = b64url(hmac.new(self._key, encoded.encode(), hashlib.sha256).digest())
            if not hmac.compare_digest(signature, expected):
                return None
            payload = json.loads(unb64url(encoded))
            if payload.get("kind") != expected_kind or int(payload.get("exp", 0)) < int(time.time()):
                return None
            return payload
        except (ValueError, TypeError, json.JSONDecodeError):
            return None


def _page(title: str, message: str) -> str:
    return (
        "<!doctype html><meta charset=utf-8><title>Obsidian Bridge</title><main><h1>"
        + html.escape(title)
        + "</h1><p>"
        + html.escape(message)
        + "</p></main>"
    )
