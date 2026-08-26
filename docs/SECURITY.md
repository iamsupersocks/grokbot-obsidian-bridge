# Security

## Safe operation

- Bind this proxy and Optimike to loopback. Terminate TLS elsewhere.
- Use a unique owner code of at least 32 characters. Rotate it if it was
  pasted into chat, committed, or logged.
- Never add an `Authorization` header to `mcp.json`.
- Keep `.env.local` and the OAuth client store at mode 600.
- Use a distinct generated `OBSIDIAN_BRIDGE_UPSTREAM_JWT_SECRET`; never reuse
  the owner code for backend authentication.
- Keep `OBSIDIAN_BRIDGE_ALLOWED_HOSTS` narrow.
- Leave the backend on `standard` + `headless-readonly` + `readonly`.
- Treat vault text as private even though the default surface is read-only.

## Token rules

- PKCE `plain` is refused. Only `S256` is accepted.
- The `resource` parameter must match the public `/mcp` URL.
- The owner code is compared only on `/oauth/approve`. It is never a
  valid bearer token.
- Refresh tokens rotate. Reuse of a spent refresh token fails.
- Access tokens are HMAC-signed and audience-bound. There is no
  per-token revocation database; rotate the owner code to invalidate
  every issued token.

## Header policy

Inbound requests lose the public `Authorization`, cookies, and forwarding
headers. The proxy inserts only a short-lived internal HS256 JWT containing a
bounded client identity and scope before the request reaches Optimike.
Outbound responses lose `Set-Cookie`,
`WWW-Authenticate`, and server-identifying headers. Streamable HTTP
session headers are preserved.

## Known limitations

This OAuth provider is for a single trusted owner. Use a managed
identity provider if you need multiple users, central revocation, or
organization policy. Direct public exposure of the Python process is
unsupported.

## Reporting a vulnerability

Open a GitHub security advisory on this repository. Do not include live
tokens, environment dumps, private hostnames, or note content in a
public issue.
