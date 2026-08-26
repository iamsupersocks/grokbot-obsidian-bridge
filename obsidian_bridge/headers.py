"""Hop-by-hop and secret header policy for the Streamable HTTP proxy."""

from __future__ import annotations

from typing import Iterable, Mapping

HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)

INBOUND_STRIP = frozenset(
    {
        "authorization",
        "cookie",
        "cookie2",
        "forwarded",
        "proxy-authorization",
        "x-api-key",
        "x-auth-token",
        "x-forwarded-for",
        "x-forwarded-host",
        "x-forwarded-proto",
        "x-owner-secret",
        "x-real-ip",
    }
)

OUTBOUND_STRIP = frozenset(
    {
        "set-cookie",
        "set-cookie2",
        "www-authenticate",
        "proxy-authenticate",
        "server",
        "x-powered-by",
        "x-optimike-internal",
    }
)

FORWARDED_REQUEST_ALLOW = frozenset(
    {
        "accept",
        "accept-encoding",
        "cache-control",
        "content-type",
        "mcp-protocol-version",
        "mcp-session-id",
        "last-event-id",
    }
)

FORWARDED_RESPONSE_ALLOW = frozenset(
    {
        "cache-control",
        "content-type",
        "mcp-protocol-version",
        "mcp-session-id",
        "retry-after",
    }
)


def _normalized_items(headers: Mapping[str, str] | Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    if isinstance(headers, Mapping):
        return [(str(key), str(value)) for key, value in headers.items()]
    return [(str(key), str(value)) for key, value in headers]


def strip_inbound(headers: Mapping[str, str] | Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """Headers the loopback Optimike backend is allowed to see."""
    kept: list[tuple[str, str]] = []
    for key, value in _normalized_items(headers):
        name = key.lower()
        if name in HOP_BY_HOP or name in INBOUND_STRIP:
            continue
        if name.startswith("x-forwarded-") or name.startswith("x-real-"):
            continue
        if name not in FORWARDED_REQUEST_ALLOW:
            continue
        kept.append((key, value))
    return kept


def strip_outbound(headers: Mapping[str, str] | Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """Headers the public client is allowed to see from upstream."""
    kept: list[tuple[str, str]] = []
    for key, value in _normalized_items(headers):
        name = key.lower()
        if name in HOP_BY_HOP or name in OUTBOUND_STRIP:
            continue
        if name not in FORWARDED_RESPONSE_ALLOW:
            continue
        kept.append((key, value))
    return kept
