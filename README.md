# GrokBot ↔ Obsidian Bridge

A small, fail-closed OAuth reverse proxy that lets Grok Bot and other
compatible MCP clients reach a self-hosted Obsidian vault. The public
process terminates owner approval. Authenticated Streamable HTTP is
forwarded only to a loopback Optimike Obsidian MCP backend.

![GrokBot to Obsidian bridge overview](assets/bridge-overview.png)

This repository defaults to the `standard` tool profile and
`headless-readonly` runtime. It contains no real vault, hostname,
credential, private path, or note.

## How it works

1. Clone this repository and run the guided installer.
2. The installer pins public Optimike Obsidian MCP `v3.0.0` and writes a
   mode-600 local environment file. It does not start the proxy, start
   Optimike, or touch a vault.
3. You start Optimike yourself on loopback, then start this proxy on
   loopback, then put HTTPS in front of the proxy.
4. Grok Bot discovers OAuth, registers a client, and waits for owner
   approval. After PKCE exchange it calls `/mcp`. The proxy strips
   client secrets and forwards the session to Optimike.

Optimike source is not vendored here. See `docs/UPSTREAM.md`.

## Requirements

- Python 3.11+
- git
- A public HTTPS hostname that forwards to `127.0.0.1:8099`
- A separately installed Optimike checkout pinned to tag `v3.0.0`
  (`0a40387206a19deb6430f9b61b81fc7a07704717`)
- A vault copy you already manage. This installer never creates, opens,
  or mutates one.

## One command after clone

```bash
./scripts/install.sh --non-interactive
```

The script refuses root and sudo, never pipes a download into a shell,
and never prints the generated owner code. Then inspect health:

```bash
python3 scripts/doctor.py
```

Fill the remaining local placeholders in `.env.local`. Start Optimike
yourself with `headless-readonly`, `standard`, and `readonly`. Start the
proxy only after that:

```bash
python3 -m obsidian_bridge serve
```

`GET /health` should return `{"status":"ok"}`. Do not expose the Python
port directly.

## Configure the plugin

```bash
python3 scripts/configure_plugin.py https://mcp.example.com/mcp
```

The generated `mcp.json` and `.mcp.json` contain only the public URL.
Do not add an `Authorization` header. Grok Bot, Codex, and Cursor use
OAuth discovery and PKCE.

## Security model

- single-owner OAuth 2.1 with DCR, S256 PKCE, and rotating refresh tokens
- owner code is required on the approval page and is never a bearer token
- loopback bind; TLS stays outside this process
- inbound `Authorization`, cookies, and forwarding headers are stripped
  before Optimike sees the request
- `/mcp/full` and non-readonly modes fail closed
- secrets stay in a mode-600 local file and out of git, argv, and stdout

Read `docs/SECURITY.md` and `docs/ARCHITECTURE.md` before exposing the
endpoint.

## Test and audit

```bash
python3 -m unittest discover -s tests -v
python3 src/privacy_scan.py --root .
python3 scripts/audit_git_history.py
```

## License

This bridge is MIT. Optimike Obsidian MCP remains a separate Apache-2.0
project and is not copied into this tree. See `docs/UPSTREAM.md`.
