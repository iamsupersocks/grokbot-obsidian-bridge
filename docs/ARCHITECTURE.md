# Architecture

```text
Grok Bot / Codex / Cursor
  │  HTTPS + OAuth 2.1 discovery, DCR, PKCE, refresh
  ▼
operator TLS terminator
  │  forwards to loopback only
  ▼
this reverse proxy
  │  owner approval, signed tokens, header stripping
  │  distinct short-lived internal JWT
  ▼
Optimike Obsidian MCP v3.0.0 on loopback Streamable HTTP
  │  standard + headless-readonly
  ▼
operator-managed vault copy
```

The public process is intentionally small. It is an authorization server
and a Streamable HTTP reverse proxy. It does not implement Obsidian
tools and it does not vendor Optimike.

## Request path

1. Unauthenticated `/mcp` returns `401` with
   `WWW-Authenticate` pointing at protected-resource metadata.
2. The client reads `/.well-known/oauth-protected-resource` and
   `/.well-known/oauth-authorization-server`.
3. `POST /register` issues a public client with explicit redirect URIs.
4. `GET /authorize` requires `response_type=code`, `S256` PKCE, and a
   `resource` equal to the MCP URL. It redirects to `/oauth/approve`.
5. The owner enters the private owner code. The proxy issues a short
   authorization code, then access and refresh tokens.
6. Authenticated `GET|POST|DELETE /mcp` is forwarded to
   `http://127.0.0.1:3010/mcp`. Client `Authorization`, cookies, and
   forwarding headers are removed. The proxy creates a short-lived internal
   JWT signed with a separate local secret for Optimike. `mcp-session-id` is
   preserved.
7. `/mcp/full` and any non-standard suffix are refused.

## Fail-closed defaults

| Knob | Default | If changed |
| --- | --- | --- |
| `OBSIDIAN_RUNTIME_MODE` | `headless-readonly` | refuse to serve |
| `MCP_TOOL_PROFILE` | `standard` | refuse to serve |
| `MCP_WRITE_MODE` | `readonly` | refuse to serve |
| bind host | `127.0.0.1` | refuse to serve |
| upstream | loopback `/mcp` | refuse to serve |
| upstream authentication | distinct JWT secret | refuse to serve |

## Deliberate limits

- one owner, not a multi-user identity provider
- no generic tunnel or mesh gateway in front of Optimike
- no vault create/open/mutate helpers in the installer
- TLS and process supervision stay with the operator
