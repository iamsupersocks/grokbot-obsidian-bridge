"""Local onboarding health without printing secrets."""

from __future__ import annotations

import argparse
import json
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .constants import (
    DEFAULT_RUNTIME_MODE,
    DEFAULT_TOOL_PROFILE,
    DEFAULT_WRITE_MODE,
    INSECURE_PLACEHOLDERS,
    MIN_SECRET_LEN,
    UPSTREAM_COMMIT,
    UPSTREAM_TAG,
)
from .installer import validate_endpoint
from .installer import MIN_NODE_VERSION, node_version
from .upstream import UpstreamPinError, verify_upstream_pin

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("'\"")
    return values


def check_python() -> Check:
    version = sys.version_info
    if version >= (3, 11):
        return Check("python", True, f"{version.major}.{version.minor} meets 3.11+")
    return Check("python", False, f"{version.major}.{version.minor} is below 3.11")


def check_node() -> Check:
    version = node_version()
    if version is not None and version >= MIN_NODE_VERSION:
        return Check("node", True, ".".join(str(item) for item in version) + " meets 22.7.5+")
    return Check("node", False, "Node.js 22.7.5+ is required")


def check_venv(root: Path) -> Check:
    python = root / ".venv" / "bin" / "python"
    return Check(
        "venv",
        python.is_file(),
        "local bridge venv is present" if python.is_file() else "local bridge venv is missing",
    )


def check_env_file(root: Path) -> list[Check]:
    path = root / ".env.local"
    if not path.is_file():
        return [Check("env-file", False, "local env file is missing")]
    mode = stat.S_IMODE(path.stat().st_mode)
    checks = [
        Check(
            "env-mode",
            mode == 0o600,
            "local env file mode is 600" if mode == 0o600 else "local env file mode must be 600",
        )
    ]
    values = _parse_env_file(path)
    owner = values.get("OBSIDIAN_BRIDGE_SECRET", "")
    if not owner:
        checks.append(Check("owner-code", False, "owner code is missing"))
    elif owner.strip().lower() in INSECURE_PLACEHOLDERS or len(owner) < MIN_SECRET_LEN:
        checks.append(Check("owner-code", False, "owner code is not ready"))
    else:
        checks.append(Check("owner-code", True, "owner code is present"))

    upstream_secret = values.get("OBSIDIAN_BRIDGE_UPSTREAM_JWT_SECRET", "")
    upstream_auth_ok = (
        len(upstream_secret) >= MIN_SECRET_LEN
        and upstream_secret.strip().lower() not in INSECURE_PLACEHOLDERS
        and upstream_secret != owner
    )
    checks.append(
        Check(
            "upstream-auth",
            upstream_auth_ok,
            "distinct internal JWT secret is present"
            if upstream_auth_ok
            else "set a distinct internal JWT secret of at least 32 characters",
        )
    )

    public_base = values.get("OBSIDIAN_BRIDGE_PUBLIC_BASE_URL", "").strip().rstrip("/")
    parsed = urlsplit(public_base)
    public_ok = (
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and parsed.hostname != "mcp.example.com"
        and parsed.path in {"", "/"}
        and not parsed.username
        and not parsed.password
    )
    checks.append(
        Check(
            "public-base",
            public_ok,
            "public base uses https without a path" if public_ok else "public base must be an https origin",
        )
    )
    vault = Path(values.get("OBSIDIAN_VAULT", "")).expanduser()
    vault_ok = vault.is_dir()
    checks.append(
        Check(
            "vault",
            vault_ok,
            "vault directory is present" if vault_ok else "set an existing vault directory",
        )
    )
    checks.append(
        Check(
            "runtime-defaults",
            values.get("OBSIDIAN_RUNTIME_MODE") == DEFAULT_RUNTIME_MODE
            and values.get("MCP_TOOL_PROFILE") == DEFAULT_TOOL_PROFILE
            and values.get("MCP_WRITE_MODE") == DEFAULT_WRITE_MODE,
            "defaults are standard + headless-readonly + readonly",
        )
    )
    checks.append(
        Check(
            "upstream-pin",
            values.get("OBSIDIAN_BRIDGE_UPSTREAM_TAG") == UPSTREAM_TAG
            and values.get("OBSIDIAN_BRIDGE_UPSTREAM_COMMIT") == UPSTREAM_COMMIT,
            f"env pin is {UPSTREAM_TAG}",
        )
    )
    return checks


def _mcp_checks(path: Path, label: str) -> list[Check]:
    if not path.is_file():
        return [Check(f"{label}-file", False, f"{label} is missing")]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        server = data["mcpServers"]["obsidian-bridge"]
        validate_endpoint(str(server["url"]))
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return [Check(f"{label}-url", False, f"{label} endpoint is not a public https /mcp URL")]
    checks = [Check(f"{label}-url", True, f"{label} endpoint is https /mcp")]
    if "headers" in server:
        checks.append(Check(f"{label}-headers", False, f"{label} must not contain a headers block"))
    else:
        checks.append(Check(f"{label}-headers", True, f"{label} has no static headers"))
    return checks


def check_not_vendored(root: Path) -> Check:
    markers = [
        root / "vendor" / "optimike-obsidian-mcp",
        root / "third_party" / "optimike-obsidian-mcp",
        root / "optimike-obsidian-mcp",
    ]
    if any(path.exists() for path in markers):
        return Check("not-vendored", False, "upstream checkout must stay out of git")
    return Check("not-vendored", True, "upstream is not vendored")


def check_upstream_checkout(root: Path) -> list[Check]:
    checkout = root / ".runtime" / "upstream"
    try:
        verify_upstream_pin(checkout)
        pin = Check("upstream-checkout", True, "upstream checkout matches the published pin")
    except (UpstreamPinError, OSError):
        pin = Check("upstream-checkout", False, "pinned upstream checkout is missing or invalid")
    built = (checkout / "dist" / "index.js").is_file()
    return [
        pin,
        Check(
            "upstream-build",
            built,
            "Optimike dist build is present" if built else "Optimike dist build is missing",
        ),
    ]


def check_image(root: Path) -> Check:
    path = root / "assets" / "bridge-overview.png"
    if path.is_file() and path.stat().st_size > 0:
        return Check("overview-image", True, "fictional overview image is present")
    return Check("overview-image", False, "assets/bridge-overview.png is missing")


def run_checks(root: Path) -> list[Check]:
    checks = [check_python(), check_node(), check_venv(root), check_image(root), check_not_vendored(root)]
    checks.extend(check_upstream_checkout(root))
    checks.extend(check_env_file(root))
    checks.extend(_mcp_checks(root / "mcp.json", "mcp.json"))
    checks.extend(_mcp_checks(root / ".mcp.json", ".mcp.json"))
    for relpath in (
        "plugin.json",
        ".grok-plugin/plugin.json",
        ".codex-plugin/plugin.json",
        ".cursor-plugin/plugin.json",
        "skills/obsidian-bridge/SKILL.md",
        "docs/TUTORIAL.md",
        "docs/ARCHITECTURE.md",
        "docs/SECURITY.md",
        "docs/UPSTREAM.md",
    ):
        path = root / relpath
        checks.append(Check(relpath, path.is_file(), "present" if path.is_file() else "missing"))
    return checks


def render(checks: list[Check]) -> str:
    lines = []
    for item in checks:
        mark = "ok" if item.ok else "fail"
        lines.append(f"{mark:4} {item.name}: {item.detail}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    checks = run_checks(args.root.expanduser().resolve())
    print(render(checks))
    failed = sum(1 for item in checks if not item.ok)
    if failed:
        print(f"doctor: {failed} check(s) failed")
        return 1
    print("doctor: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
