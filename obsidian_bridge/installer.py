"""Guided local installer. No curl-pipe-shell, no sudo, no vault mutation."""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import stat
import subprocess
import sys
from pathlib import Path

from .constants import (
    DEFAULT_BIND_HOST,
    DEFAULT_MCP_PATH,
    DEFAULT_PUBLIC_BASE,
    DEFAULT_RUNTIME_MODE,
    DEFAULT_TOOL_PROFILE,
    DEFAULT_UPSTREAM_URL,
    DEFAULT_WRITE_MODE,
    UPSTREAM_COMMIT,
    UPSTREAM_REPO,
    UPSTREAM_TAG,
)
from .upstream import UpstreamPinError, pin_upstream

ROOT = Path(__file__).resolve().parents[1]
MIN_NODE_VERSION = (22, 7, 5)


def node_version() -> tuple[int, int, int] | None:
    executable = shutil.which("node")
    if not executable:
        return None
    result = subprocess.run(
        [executable, "--version"], check=False, capture_output=True, text=True
    )
    if result.returncode != 0:
        return None
    raw = result.stdout.strip().lstrip("v").split("-", 1)[0]
    try:
        parts = tuple(int(item) for item in raw.split(".")[:3])
    except ValueError:
        return None
    return parts if len(parts) == 3 else None


def run_checked(args: list[str], *, cwd: Path | None = None) -> None:
    result = subprocess.run(args, cwd=cwd, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"command failed: {args[0]}")


def install_bridge(root: Path) -> None:
    python = root / ".venv" / "bin" / "python"
    run_checked([str(python), "-m", "pip", "install", "-e", str(root)])


def build_upstream(checkout: Path) -> None:
    version = node_version()
    if version is None or version < MIN_NODE_VERSION:
        raise RuntimeError("Node.js 22.7.5+ is required")
    npm = shutil.which("npm")
    if not npm:
        raise RuntimeError("npm is required")
    run_checked([npm, "ci"], cwd=checkout)
    run_checked([npm, "run", "build"], cwd=checkout)
    if not (checkout / "dist" / "index.js").is_file():
        raise RuntimeError("Optimike build did not produce dist/index.js")


def validate_endpoint(value: str) -> str:
    from urllib.parse import urlsplit

    endpoint = value.strip().rstrip("/")
    parsed = urlsplit(endpoint)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("endpoint must be an absolute HTTPS URL")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("endpoint must not contain credentials, a query, or a fragment")
    if parsed.path != DEFAULT_MCP_PATH:
        raise ValueError("endpoint path must be exactly /mcp")
    return endpoint


def configure_plugin(root: Path, endpoint: str) -> None:
    import json

    payload = {
        "mcpServers": {
            "obsidian-bridge": {
                "type": "http",
                "url": validate_endpoint(endpoint),
                "tool_timeout_sec": 240,
            }
        }
    }
    rendered = json.dumps(payload, indent=2) + "\n"
    for name in ("mcp.json", ".mcp.json"):
        (root / name).write_text(rendered, encoding="utf-8")


def write_local_env(dest: Path, *, public_base: str, hostname: str) -> None:
    owner = secrets.token_hex(32)
    upstream_jwt = secrets.token_hex(32)
    hosts = ["localhost", "127.0.0.1"]
    if hostname and hostname not in hosts:
        hosts.append(hostname)
    lines = [
        "# Generated locally. Never commit this file.",
        f"OBSIDIAN_BRIDGE_SECRET={owner}",
        f"OBSIDIAN_BRIDGE_PUBLIC_BASE_URL={public_base}",
        f"OBSIDIAN_BRIDGE_ALLOWED_HOSTS={','.join(hosts)}",
        f"OBSIDIAN_BRIDGE_BIND_HOST={DEFAULT_BIND_HOST}",
        f"OBSIDIAN_BRIDGE_UPSTREAM_URL={DEFAULT_UPSTREAM_URL}",
        f"OBSIDIAN_BRIDGE_UPSTREAM_JWT_SECRET={upstream_jwt}",
        f"OBSIDIAN_RUNTIME_MODE={DEFAULT_RUNTIME_MODE}",
        f"MCP_TOOL_PROFILE={DEFAULT_TOOL_PROFILE}",
        f"MCP_WRITE_MODE={DEFAULT_WRITE_MODE}",
        "OBSIDIAN_VAULT=/absolute/path/to/readonly-vault-copy",  # pragma: allowlist secret
        f"OBSIDIAN_BRIDGE_UPSTREAM_REPO={UPSTREAM_REPO}",
        f"OBSIDIAN_BRIDGE_UPSTREAM_TAG={UPSTREAM_TAG}",
        f"OBSIDIAN_BRIDGE_UPSTREAM_COMMIT={UPSTREAM_COMMIT}",
        "OBSIDIAN_BRIDGE_OAUTH_CLIENTS_FILE=.runtime/oauth-clients.json",
        "",
    ]
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(dest, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    os.chmod(dest, stat.S_IRUSR | stat.S_IWUSR)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare a local checkout without starting anything")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--endpoint", default=f"{DEFAULT_PUBLIC_BASE}{DEFAULT_MCP_PATH}")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--skip-upstream", action="store_true")
    parser.add_argument("--skip-venv", action="store_true")
    args = parser.parse_args(argv)

    if os.geteuid() == 0 or os.environ.get("SUDO_USER"):
        print("install: refusing to run as root or under sudo", file=sys.stderr)
        return 2

    try:
        endpoint = validate_endpoint(args.endpoint)
    except ValueError as exc:
        print(f"install: invalid endpoint ({exc})", file=sys.stderr)
        return 2

    from urllib.parse import urlsplit

    parsed = urlsplit(endpoint)
    public_base = f"{parsed.scheme}://{parsed.netloc}"
    hostname = parsed.hostname or ""
    root = args.root.expanduser().resolve()
    env_file = root / ".env.local"
    checkout = root / ".runtime" / "upstream"

    print(f"install: target={root}")
    print(f"install: endpoint={endpoint}")
    print(f"install: upstream pin {UPSTREAM_TAG} {UPSTREAM_COMMIT}")

    if args.dry_run:
        print("dry-run: would create and install into a local venv unless --skip-venv")
        if env_file.is_file():
            print("dry-run: would keep existing local env file and chmod 600")
        else:
            print("dry-run: would write local env file with mode 600 (owner code not printed)")
        if args.skip_upstream:
            print("dry-run: would skip upstream clone")
        else:
            print(f"dry-run: would pin and build {UPSTREAM_REPO} at {UPSTREAM_TAG}")
        print("dry-run: would configure MCP URL files without headers")
        print("dry-run: would not start the proxy, Optimike, or a vault")
        return 0

    if not args.skip_venv:
        import venv

        venv.EnvBuilder(with_pip=True).create(root / ".venv")
        try:
            install_bridge(root)
        except RuntimeError as exc:
            print(f"install: bridge install failed ({exc})", file=sys.stderr)
            return 2
        print("install: created local venv and installed bridge")

    if env_file.is_file():
        os.chmod(env_file, 0o600)
        print("install: keeping existing local env file")
    else:
        write_local_env(env_file, public_base=public_base, hostname=hostname)
        print("install: wrote local env file (owner code not printed)")

    if not args.skip_upstream:
        try:
            pin_upstream(checkout)
            build_upstream(checkout)
        except UpstreamPinError as exc:
            print(f"install: upstream pin failed ({exc})", file=sys.stderr)
            return 2
        except RuntimeError as exc:
            print(f"install: upstream build failed ({exc})", file=sys.stderr)
            return 2
        print("install: upstream pin and build verified")
    else:
        print("install: skipped upstream clone")

    configure_plugin(root, endpoint)
    print("install: configured MCP URL files")
    print("install: done. The proxy, Optimike backend, and vault were not started.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
