#!/usr/bin/env python3
"""Write the public MCP endpoint into both vendor config files."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from obsidian_bridge.installer import configure_plugin, validate_endpoint


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint", help="Public endpoint, for example https://mcp.example.com/mcp")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    try:
        endpoint = validate_endpoint(args.endpoint)
    except ValueError as exc:
        parser.error(str(exc))
    configure_plugin(args.root.resolve(), endpoint)
    print(f"configured MCP endpoint: {endpoint}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
