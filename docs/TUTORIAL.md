# Tutorial

This walkthrough uses only fictional placeholders. Replace them locally.
Never commit the replacements.

## 1. Clone and install

```bash
git clone https://github.com/iamsupersocks/grokbot-obsidian-bridge.git && cd grokbot-obsidian-bridge && ./scripts/install.sh --non-interactive
```

The installer:

- creates a local virtualenv and installs the bridge unless you pass `--skip-venv`
- writes `.env.local` with mode 600, a generated owner code, and a distinct
  generated backend JWT secret
- clones public Optimike Obsidian MCP tag `v3.0.0` into `.runtime/upstream`
- verifies commit `0a40387206a19deb6430f9b61b81fc7a07704717`
- installs Optimike dependencies and builds its `dist/` output
- writes `https://mcp.example.com/mcp` into the plugin MCP files

It does not start the proxy, start Optimike, or open a vault.

## 2. Check the checkout

```bash
python3 scripts/doctor.py
```

Doctor checks Python, Node.js, the venv, env permissions, distinct secrets,
the real HTTPS base, vault directory, pinned and built Optimike checkout,
fail-closed defaults, plugin configs, and the fictional overview image.

## 3. Prepare Optimike yourself

Set `OBSIDIAN_VAULT` in `.env.local` to a vault or synchronized read-only
copy you manage, then start the pinned backend with production JWT auth:

```bash
set -a
. ./.env.local
set +a
cd .runtime/upstream
NODE_ENV=production MCP_TRANSPORT_TYPE=http MCP_HTTP_HOST=127.0.0.1 \
MCP_HTTP_PORT=3010 MCP_AUTH_MODE=jwt \
MCP_AUTH_SECRET_KEY="$OBSIDIAN_BRIDGE_UPSTREAM_JWT_SECRET" \
node dist/index.js
```

The backend stays on loopback. It accepts only the short-lived internal JWTs
created by the bridge, never Grok Bot's public bearer token.

## 4. Start the proxy

```bash
.venv/bin/python -m obsidian_bridge serve
```

Put HTTPS in front of `127.0.0.1:8099`. Point Grok Bot, Codex, or Cursor
at `https://mcp.example.com/mcp` with no static headers.

## 5. Approve the first client

The first connection opens `/oauth/approve`. Enter the owner code from
`.env.local` on that page only. The code is not an MCP bearer token.

## Why not copy the vault into the Grok Bot VM?

You can do that if you want a separate, disposable knowledge base and are
comfortable maintaining its synchronization and credentials inside the VM.
It may be the simpler choice for a new standalone bot.

That is not this bridge's objective. The bridge lets Grok Bot use an existing
Obsidian source of truth without turning every bot VM into another vault
host. Copying the vault into each VM creates independent state, sync drift,
duplicate indexes, a larger credential surface, and a new place where private
notes can persist after the bot is rebuilt.

Here the VM remains a lightweight chat client. The operator-managed machine
keeps the vault and Optimike, the default surface stays read-only, and only
OAuth-authenticated MCP requests cross the boundary. Replacing the Grok Bot
VM therefore does not require copying, rebuilding, or reconciling Obsidian.

## Optional: add Composio as a second connector

[Corey Ganim's Grok Bot tip](https://x.com/coreyganim/status/2092559429275447742)
shows the useful pattern: keep this read-only Obsidian bridge, then add
[Composio Connect](https://docs.composio.dev/docs/composio-connect) separately
when the client needs integrations beyond its native catalog.

```text
Grok Bot / Cursor / Codex
        ├── obsidian-bridge ──► your operator-managed vault
        └── Composio ─────────► 1000+ hosted app integrations
```

Composio documents a shared hosted MCP endpoint,
`https://connect.composio.dev/mcp`, backed by 7 meta-tools. Those tools search
the catalog, fetch schemas, execute app actions, manage OAuth connections and
wait for authorization. They also include a remote Python workbench and remote
bash inside Composio's sandbox. This means "1000+ apps through Composio", not
"every MCP runs inside the vault bridge".

### Choose the right client surface

- **Grok Bot:** keep `obsidian-bridge` enabled and add Composio Connect as a
  second MCP connector. Each connection keeps its own authorization boundary.
- **Cursor:** this repository's Cursor plugin installs only
  `obsidian-bridge`. Add Composio Connect separately as another MCP server.
- **Codex:** this repository's Codex plugin installs only `obsidian-bridge`.
  Composio recommends its
  [native agent plugin](https://docs.composio.dev/docs/agent-plugins) when you
  did not deliberately choose MCP; Connect MCP remains available when you did.

Do not add a Composio API key, per-session MCP URL, consumer key or auth header
to this repository. Composio is a hosted third party: connect only the apps and
scopes you need, keep the Obsidian surface read-only, retain human approval for
sensitive or destructive app actions, and treat anything processed by its
remote workbench or bash tool as data sent to Composio's sandbox. Revoke unused
app connections on the Composio side; rotating the Obsidian bridge owner code
does not revoke Composio.
