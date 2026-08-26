"""CLI: python -m obsidian_bridge serve|doctor|install."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .config import ConfigError, load_config
from .doctor import main as doctor_main
from .installer import main as install_main
from .server import serve


def _load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def _serve(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Serve the local OAuth reverse proxy")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--env-file", type=Path, default=Path(".env.local"))
    args = parser.parse_args(argv)
    _load_env_file(args.env_file)
    config = load_config()
    if args.host:
        config.bind_host = args.host
    if args.port:
        config.bind_port = args.port
    try:
        server = serve(config)
    except ConfigError as exc:
        print(f"obsidian-bridge: refuse to start ({exc})", file=sys.stderr)
        return 2
    print(f"obsidian-bridge: listening on {config.bind_host}:{server.server_address[1]}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[0] if argv else "serve"
    rest = argv[1:] if argv else []
    if command in {"-h", "--help"}:
        print("usage: python -m obsidian_bridge [serve|doctor|install]")
        return 0
    if command == "doctor":
        return doctor_main(rest)
    if command == "install":
        return install_main(rest)
    if command == "serve":
        return _serve(rest)
    print(f"unknown command: {command}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
