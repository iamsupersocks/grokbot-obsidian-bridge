#!/usr/bin/env bash
# Local guided installer for the GrokBot <-> Obsidian bridge.
# Auditable: no remote pipe-to-shell, no privilege escalation, no process start.
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: scripts/install.sh [options]

Prepare a local checkout: venv, mode-600 .env.local, pinned Optimike
checkout, and MCP URL files. Does not download remote scripts, raise
privileges, start the proxy, start Optimike, or mutate a vault.

Options:
  --dry-run            Print planned steps; write nothing
  --non-interactive    Use defaults / flags; do not prompt
  --endpoint URL       Public MCP URL (default https://mcp.example.com/mcp)
  --root DIR           Target checkout (default: repository root)
  --skip-venv          Skip venv creation
  --skip-upstream      Skip cloning the pinned Optimike tag
  -h, --help           Show this help
EOF
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
TARGET_ROOT="${REPO_ROOT}"
DRY_RUN=0
NON_INTERACTIVE=0
SKIP_VENV=0
SKIP_UPSTREAM=0
ENDPOINT="https://mcp.example.com/mcp"

die() {
  printf 'install: %s\n' "$*" >&2
  exit 1
}

if [[ "${EUID}" -eq 0 ]]; then
  die "refusing to run as root"
fi
if [[ -n "${SUDO_USER:-}" ]]; then
  die "refusing to run under sudo"
fi

uname_s="$(uname -s)"
case "${uname_s}" in
  Linux|Darwin) ;;
  *) die "unsupported operating system: ${uname_s}" ;;
esac

find_python() {
  local candidate
  for candidate in python3 python; do
    if command -v "${candidate}" >/dev/null 2>&1; then
      if "${candidate}" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
        printf '%s\n' "${candidate}"
        return 0
      fi
    fi
  done
  return 1
}

PYTHON="$(find_python)" || die "Python 3.11+ is required"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --non-interactive) NON_INTERACTIVE=1; shift ;;
    --skip-venv) SKIP_VENV=1; shift ;;
    --skip-upstream) SKIP_UPSTREAM=1; shift ;;
    --endpoint)
      [[ $# -ge 2 ]] || die "--endpoint requires a URL"
      ENDPOINT="$2"
      shift 2
      ;;
    --root)
      [[ $# -ge 2 ]] || die "--root requires a directory"
      TARGET_ROOT="$2"
      shift 2
      ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1" ;;
  esac
done

if [[ "${NON_INTERACTIVE}" -eq 0 && -t 0 ]]; then
  printf 'Public MCP endpoint [%s]: ' "${ENDPOINT}"
  read -r reply || true
  if [[ -n "${reply:-}" ]]; then
    ENDPOINT="${reply}"
  fi
fi

args=(--root "${TARGET_ROOT}" --endpoint "${ENDPOINT}")
if [[ "${DRY_RUN}" -eq 1 ]]; then
  args+=(--dry-run)
fi
if [[ "${NON_INTERACTIVE}" -eq 1 ]]; then
  args+=(--non-interactive)
fi
if [[ "${SKIP_VENV}" -eq 1 ]]; then
  args+=(--skip-venv)
fi
if [[ "${SKIP_UPSTREAM}" -eq 1 ]]; then
  args+=(--skip-upstream)
fi

export PYTHONPATH="${REPO_ROOT}${PYTHONPATH:+:${PYTHONPATH}}"
exec "${PYTHON}" -m obsidian_bridge install "${args[@]}"
