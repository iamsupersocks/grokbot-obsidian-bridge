"""Fail-closed runtime configuration for the public Obsidian bridge."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Mapping, Optional
from urllib.parse import urlsplit

from .constants import (
    ALLOWED_RUNTIME_MODES,
    ALLOWED_TOOL_PROFILES,
    ALLOWED_WRITE_MODES,
    DEFAULT_BIND_HOST,
    DEFAULT_BIND_PORT,
    DEFAULT_MCP_PATH,
    DEFAULT_PUBLIC_BASE,
    DEFAULT_RUNTIME_MODE,
    DEFAULT_TOOL_PROFILE,
    DEFAULT_UPSTREAM_URL,
    DEFAULT_WRITE_MODE,
    INSECURE_PLACEHOLDERS,
    LOOPBACK_HOSTS,
    MIN_SECRET_LEN,
    UPSTREAM_COMMIT,
    UPSTREAM_REPO,
    UPSTREAM_TAG,
)

__all__ = ["BridgeConfig", "ConfigError", "load_config"]

DEFAULT_SECRET_VAR = "OBSIDIAN_BRIDGE_SECRET"  # pragma: allowlist secret
_HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,253})$")
_PUBLIC_BASE_RE = re.compile(r"^https://[a-z0-9]([a-z0-9.-]{0,253})(:\d{1,5})?$")
_PATH_RE = re.compile(r"^/[A-Za-z0-9/_-]{0,127}$")


class ConfigError(ValueError):
    """Raised when the bridge cannot start in a fail-closed state."""


@dataclass
class BridgeConfig:
    secret: Optional[str] = None
    secret_configured: bool = False
    public_base_url: Optional[str] = None
    allowed_hosts: list[str] = field(default_factory=lambda: ["localhost", "127.0.0.1"])
    mcp_path: str = DEFAULT_MCP_PATH
    bind_host: str = DEFAULT_BIND_HOST
    bind_port: int = DEFAULT_BIND_PORT
    upstream_url: str = DEFAULT_UPSTREAM_URL
    upstream_jwt_secret: Optional[str] = None
    upstream_jwt_configured: bool = False
    runtime_mode: str = DEFAULT_RUNTIME_MODE
    tool_profile: str = DEFAULT_TOOL_PROFILE
    write_mode: str = DEFAULT_WRITE_MODE
    oauth_clients_file: str = ".runtime/oauth-clients.json"
    request_timeout_seconds: float = 60.0
    max_payload_bytes: int = 1_048_576
    upstream_repo: str = UPSTREAM_REPO
    upstream_tag: str = UPSTREAM_TAG
    upstream_commit: str = UPSTREAM_COMMIT

    @property
    def resource_url(self) -> str:
        base = (self.public_base_url or DEFAULT_PUBLIC_BASE).rstrip("/")
        return f"{base}{self.mcp_path}"

    @property
    def issuer_url(self) -> str:
        return (self.public_base_url or DEFAULT_PUBLIC_BASE).rstrip("/")

    def validate_for_serve(self) -> list[str]:
        problems: list[str] = []
        if not self.secret_configured or not self.secret:
            problems.append("owner code is missing or insecure")
        if not self.public_base_url or not _PUBLIC_BASE_RE.match(self.public_base_url):
            problems.append("public base URL must be an https origin")
        if self.mcp_path != DEFAULT_MCP_PATH:
            problems.append("MCP path must stay exactly /mcp")
        if self.bind_host not in LOOPBACK_HOSTS:
            problems.append("proxy bind host must be loopback")
        if self.runtime_mode not in ALLOWED_RUNTIME_MODES:
            problems.append("runtime mode must be headless-readonly")
        if self.tool_profile not in ALLOWED_TOOL_PROFILES:
            problems.append("tool profile must be standard")
        if self.write_mode not in ALLOWED_WRITE_MODES:
            problems.append("write mode must be readonly")
        problems.extend(_upstream_problems(self.upstream_url))
        if not self.upstream_jwt_configured or not self.upstream_jwt_secret:
            problems.append("upstream JWT secret is missing or insecure")
        elif self.upstream_jwt_secret == self.secret:
            problems.append("upstream JWT secret must differ from the owner code")
        if self.upstream_tag != UPSTREAM_TAG or self.upstream_commit != UPSTREAM_COMMIT:
            problems.append("upstream pin does not match the published v3.0.0 commit")
        return problems

    def require_ready(self) -> None:
        problems = self.validate_for_serve()
        if problems:
            raise ConfigError("; ".join(problems))


def _upstream_problems(url: str) -> list[str]:
    parsed = urlsplit(url)
    problems: list[str] = []
    if parsed.scheme != "http":
        problems.append("upstream must be plain HTTP on loopback")
    host = (parsed.hostname or "").lower()
    if host not in LOOPBACK_HOSTS:
        problems.append("upstream host must be loopback")
    if parsed.path not in {"", DEFAULT_MCP_PATH}:
        if parsed.path.endswith("/full") or parsed.path == "/mcp/full":
            problems.append("upstream must not expose the full tool profile")
        else:
            problems.append("upstream path must be /mcp")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        problems.append("upstream URL must not contain credentials, query, or fragment")
    return problems


def _hosts_env(env: Mapping[str, str], name: str, default: list[str]) -> list[str]:
    raw = env.get(name)
    if not raw:
        return list(default)
    out = []
    for item in raw.split(","):
        host = item.strip().lower()
        if host and _HOST_RE.match(host):
            out.append(host)
    return out or list(default)


def _is_placeholder(secret: str) -> bool:
    return secret.strip().lower() in INSECURE_PLACEHOLDERS


def load_config(
    *,
    secret: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> BridgeConfig:
    env: Mapping[str, str] = environ if environ is not None else os.environ
    cfg = BridgeConfig()

    raw_secret = secret if secret is not None else env.get(DEFAULT_SECRET_VAR)
    if raw_secret is None or raw_secret.strip() == "":
        cfg.secret = None
        cfg.secret_configured = False
    else:
        stripped = raw_secret.strip()
        if _is_placeholder(stripped) or len(stripped) < MIN_SECRET_LEN:
            cfg.secret = None
            cfg.secret_configured = False
        else:
            cfg.secret = stripped
            cfg.secret_configured = True

    raw_public = (env.get("OBSIDIAN_BRIDGE_PUBLIC_BASE_URL") or "").strip().lower().rstrip("/")
    cfg.public_base_url = raw_public if _PUBLIC_BASE_RE.match(raw_public) else None
    cfg.allowed_hosts = _hosts_env(env, "OBSIDIAN_BRIDGE_ALLOWED_HOSTS", cfg.allowed_hosts)

    raw_path = env.get("OBSIDIAN_BRIDGE_PATH", cfg.mcp_path)
    cfg.mcp_path = raw_path if raw_path == DEFAULT_MCP_PATH and _PATH_RE.match(raw_path) else DEFAULT_MCP_PATH

    raw_bind = (env.get("OBSIDIAN_BRIDGE_BIND_HOST") or cfg.bind_host).strip().lower()
    cfg.bind_host = raw_bind if raw_bind in LOOPBACK_HOSTS else DEFAULT_BIND_HOST
    try:
        port = int(env.get("OBSIDIAN_BRIDGE_BIND_PORT") or cfg.bind_port)
        cfg.bind_port = port if 1 <= port <= 65535 else DEFAULT_BIND_PORT
    except ValueError:
        cfg.bind_port = DEFAULT_BIND_PORT

    raw_upstream = (env.get("OBSIDIAN_BRIDGE_UPSTREAM_URL") or cfg.upstream_url).strip()
    cfg.upstream_url = raw_upstream if not _upstream_problems(raw_upstream) else DEFAULT_UPSTREAM_URL

    raw_upstream_secret = (env.get("OBSIDIAN_BRIDGE_UPSTREAM_JWT_SECRET") or "").strip()
    if (
        len(raw_upstream_secret) >= MIN_SECRET_LEN
        and not _is_placeholder(raw_upstream_secret)
    ):
        cfg.upstream_jwt_secret = raw_upstream_secret
        cfg.upstream_jwt_configured = True

    cfg.runtime_mode = (env.get("OBSIDIAN_RUNTIME_MODE") or DEFAULT_RUNTIME_MODE).strip()
    cfg.tool_profile = (env.get("MCP_TOOL_PROFILE") or DEFAULT_TOOL_PROFILE).strip()
    cfg.write_mode = (env.get("MCP_WRITE_MODE") or DEFAULT_WRITE_MODE).strip()

    raw_clients = (env.get("OBSIDIAN_BRIDGE_OAUTH_CLIENTS_FILE") or cfg.oauth_clients_file).strip()
    cfg.oauth_clients_file = raw_clients or cfg.oauth_clients_file

    try:
        timeout = float(env.get("OBSIDIAN_BRIDGE_REQUEST_TIMEOUT_SECONDS") or cfg.request_timeout_seconds)
        cfg.request_timeout_seconds = max(1.0, min(300.0, timeout))
    except (TypeError, ValueError):
        cfg.request_timeout_seconds = 60.0
    try:
        payload = int(env.get("OBSIDIAN_BRIDGE_MAX_PAYLOAD_BYTES") or cfg.max_payload_bytes)
        cfg.max_payload_bytes = max(1024, min(16_777_216, payload))
    except (TypeError, ValueError):
        cfg.max_payload_bytes = 1_048_576

    cfg.upstream_repo = (env.get("OBSIDIAN_BRIDGE_UPSTREAM_REPO") or UPSTREAM_REPO).strip()
    cfg.upstream_tag = (env.get("OBSIDIAN_BRIDGE_UPSTREAM_TAG") or UPSTREAM_TAG).strip()
    cfg.upstream_commit = (env.get("OBSIDIAN_BRIDGE_UPSTREAM_COMMIT") or UPSTREAM_COMMIT).strip()
    return cfg
