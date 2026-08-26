# Tutorial

This walkthrough uses only fictional placeholders. Replace them locally.
Never commit the replacements.

## 1. Clone and install

```bash
git clone https://github.com/iamsupersocks/grokbot-obsidian-bridge.git
cd grokbot-obsidian-bridge
./scripts/install.sh --non-interactive
```

The installer:

- creates a local virtualenv unless you pass `--skip-venv`
- writes `.env.local` with mode 600 and a generated owner code
- clones public Optimike Obsidian MCP tag `v3.0.0` into `.runtime/upstream`
- verifies commit `0a40387206a19deb6430f9b61b81fc7a07704717`
- writes `https://mcp.example.com/mcp` into the plugin MCP files

It does not start the proxy, start Optimike, or open a vault.

## 2. Check the checkout

```bash
python3 scripts/doctor.py
```

Doctor must stay green for Python, env mode, owner code presence, HTTPS
public base, fail-closed defaults, and the fictional overview image.

## 3. Prepare Optimike yourself

Use the pinned checkout under `.runtime/upstream`. Build it with the
upstream README. Bind it to loopback only, keep
`OBSIDIAN_RUNTIME_MODE=headless-readonly`, `MCP_TOOL_PROFILE=standard`,
and `MCP_WRITE_MODE=readonly`, and point it at a vault copy you already
manage. This repository will not start that process for you.

## 4. Start the proxy

```bash
python3 -m obsidian_bridge serve
```

Put HTTPS in front of `127.0.0.1:8099`. Point Grok Bot, Codex, or Cursor
at `https://mcp.example.com/mcp` with no static headers.

## 5. Approve the first client

The first connection opens `/oauth/approve`. Enter the owner code from
`.env.local` on that page only. The code is not an MCP bearer token.
