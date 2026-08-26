"""Pinned public defaults. No operator values live here."""

UPSTREAM_REPO = "https://github.com/optimikelabs/optimike-obsidian-mcp.git"
UPSTREAM_TAG = "v3.0.0"
UPSTREAM_COMMIT = "0a40387206a19deb6430f9b61b81fc7a07704717"  # pragma: allowlist secret
UPSTREAM_LICENSE = "Apache-2.0"

DEFAULT_RUNTIME_MODE = "headless-readonly"
DEFAULT_TOOL_PROFILE = "standard"
DEFAULT_WRITE_MODE = "readonly"
DEFAULT_MCP_PATH = "/mcp"
DEFAULT_BIND_HOST = "127.0.0.1"
DEFAULT_BIND_PORT = 8099
DEFAULT_UPSTREAM_URL = "http://127.0.0.1:3010/mcp"
DEFAULT_SCOPE = "obsidian"
DEFAULT_PUBLIC_BASE = "https://mcp.example.com"

MIN_SECRET_LEN = 32
ACCESS_TTL_SECONDS = 3600
REFRESH_TTL_SECONDS = 30 * 24 * 3600
CODE_TTL_SECONDS = 300
PENDING_TTL_SECONDS = 600

INSECURE_PLACEHOLDERS = frozenset(
    {
        "changeme",
        "change-me",
        "changeme123",
        "replaceme",
        "your_secret_here",
        "secret",
        "obsidian",
        "obsidian-bridge-secret",
        "<generate-a-unique-random-owner-code>",
        "<64-random-hex-characters>",
    }
)

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
ALLOWED_RUNTIME_MODES = frozenset({DEFAULT_RUNTIME_MODE})
ALLOWED_TOOL_PROFILES = frozenset({DEFAULT_TOOL_PROFILE})
ALLOWED_WRITE_MODES = frozenset({DEFAULT_WRITE_MODE})
FORBIDDEN_MCP_SUFFIXES = frozenset({"/full", "/mcp/full"})
