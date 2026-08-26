"""Pin and verify the public Optimike checkout. Never vendor it into git."""

from __future__ import annotations

import subprocess
from pathlib import Path

from .constants import UPSTREAM_COMMIT, UPSTREAM_REPO, UPSTREAM_TAG


class UpstreamPinError(RuntimeError):
    """The local checkout is not the published v3.0.0 commit."""


def git(args: list[str], cwd: Path | None = None) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "git failed").strip()
        raise UpstreamPinError(detail)
    return result.stdout.strip()


def verify_upstream_pin(
    checkout: Path,
    *,
    expected_tag: str = UPSTREAM_TAG,
    expected_commit: str = UPSTREAM_COMMIT,
) -> str:
    if not (checkout / ".git").exists() and not (checkout / ".git").is_file():
        raise UpstreamPinError("checkout is not a git repository")
    head = git(["rev-parse", "HEAD"], cwd=checkout)
    if head != expected_commit:
        raise UpstreamPinError("HEAD is not the pinned upstream commit")
    tag = git(["rev-parse", f"{expected_tag}^{{commit}}"], cwd=checkout)
    if tag != expected_commit:
        raise UpstreamPinError("tag does not resolve to the pinned commit")
    return head


def pin_upstream(
    dest: Path,
    *,
    repo: str = UPSTREAM_REPO,
    tag: str = UPSTREAM_TAG,
    commit: str = UPSTREAM_COMMIT,
) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and any(dest.iterdir()):
        verify_upstream_pin(dest, expected_tag=tag, expected_commit=commit)
        return commit
    git(["clone", "--branch", tag, "--single-branch", "--depth", "1", repo, str(dest)])
    return verify_upstream_pin(dest, expected_tag=tag, expected_commit=commit)
