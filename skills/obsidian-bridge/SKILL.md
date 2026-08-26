---
name: obsidian-bridge
description: Search and read the user's self-hosted Obsidian vault through the bundled OAuth MCP bridge. Use when the user asks about notes, vault search, or recent documents.
---

# Obsidian vault bridge

This skill talks to the user's own Obsidian vault through the remote MCP
bridge. Grok Bot, Codex, or Cursor is the window; Optimike behind the
loopback proxy is the vault surface.

## How to call

1. Write one brief visible sentence, then call the vault tools exposed by
   the `obsidian-bridge` MCP server.
2. Stay on the default read-only / standard surface. Do not ask the user
   to switch the backend to `full`, `live`, or a write-enabled mode.
3. Return note text faithfully. Never invent a note that the tools did
   not return.
4. Never ask the user to paste credentials, vault paths, or owner codes
   into chat. OAuth and owner approval stay on the host approval page.

## Safety

- Do not request environment variables, cookies, or bearer tokens.
- Do not print raw environment dumps or local filesystem paths.
- Treat vault content as private. Quote only what the user asked for.
- If a tool fails, report the failure instead of fabricating a result.
