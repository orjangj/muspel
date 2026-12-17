"""Git checkouts and their GitHub repository names."""

import re
import subprocess
from pathlib import Path

from kestrel.errors import KestrelError

GITHUB_REMOTE = re.compile(
    r"^(?:git@github\.com:|https://github\.com/|ssh://git@github\.com/)"
    r"([^/]+/[^/]+?)(?:\.git)?/?$"
)


def _git(path, *args):
    result = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def parse_github_remote(url):
    match = GITHUB_REMOTE.match(url.strip())
    if not match:
        raise KestrelError(f"remote '{url}' is not a GitHub repository")
    return match.group(1)


def checkout_repo(path):
    """(top-level folder, owner/name) of the git checkout containing path, or (None, None)."""
    top = _git(path, "rev-parse", "--show-toplevel")
    url = _git(path, "remote", "get-url", "origin") if top else None
    if not url:
        return None, None
    try:
        return Path(top), parse_github_remote(url)
    except KestrelError:
        return Path(top), None
