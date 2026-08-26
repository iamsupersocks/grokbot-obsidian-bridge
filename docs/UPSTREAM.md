# Upstream attribution

This repository is a thin public bridge. It does not copy Optimike
Obsidian MCP into git.

- Project: [optimikelabs/optimike-obsidian-mcp](https://github.com/optimikelabs/optimike-obsidian-mcp)
- Tag: `v3.0.0`
- Commit: `0a40387206a19deb6430f9b61b81fc7a07704717`
- License: Apache License 2.0
- Copyright: Casey Hand and Optimike contributors

The installer clones that exact tag into `.runtime/upstream` (gitignored)
and refuses to continue if `HEAD` does not match the pinned commit.
Operators keep the Apache-2.0 license with that checkout.

Unqualified `/mcp` on Optimike 3.0.0 already selects the `standard`
profile. This bridge still refuses `/mcp/full` so a client cannot widen
the surface through the public URL.

Do not vendor, rewrite, or relicense the upstream tree here.
