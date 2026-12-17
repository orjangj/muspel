"""Git checkouts and the remote that names them."""

import re
import subprocess
from pathlib import Path

from kestrel.errors import KestrelError

# git@host:path, or scheme://[user@]host[:port]/path
SCP_REMOTE = re.compile(r"^[^@/\s]+@([^:/\s]+):(.+)$")
URL_REMOTE = re.compile(r"^(?:ssh|https?|git)://(?:[^@/]+@)?([^:/]+)(?::\d+)?/(.+)$")
GITHUB_ID = re.compile(r"^[A-Za-z0-9-]+/[^/]+$")


def _git(path, *args):
    result = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def remote_id(url):
    """The name kestrel stores for a remote: `owner/name` on GitHub, `host/path` elsewhere; None for a local one."""
    url = url.strip()
    match = SCP_REMOTE.match(url) or URL_REMOTE.match(url)
    if not match:
        return None
    host, path = match.group(1).lower(), match.group(2).strip("/")
    path = path.removesuffix(".git").strip("/")
    if not path:
        return None
    return path if host == "github.com" else f"{host}/{path}"


def is_github(repo):
    """Whether a stored repo is a GitHub `owner/name`; GitHub owners have no dots, hosts do."""
    return bool(GITHUB_ID.match(repo))


def checkout_top(path):
    """The top-level folder of the git checkout containing path, or None."""
    top = _git(path, "rev-parse", "--show-toplevel")
    return Path(top) if top else None


def checkout_remote(top):
    """The URL kestrel reads: `origin`, else the only remote; None without remotes. Several and no origin: error."""
    names = (_git(top, "remote") or "").split()
    if not names:
        return None
    if "origin" not in names and len(names) > 1:
        raise KestrelError(f"{top} has several remotes ({', '.join(names)}) and no `origin`; kestrel reads `origin`")
    return _git(top, "remote", "get-url", "origin" if "origin" in names else names[0])


def checkout_repo(path):
    """(top-level folder, stored repo name) of the git checkout containing path. Either part is None when missing."""
    top = checkout_top(path)
    if top is None:
        return None, None
    try:
        url = checkout_remote(top)
    except KestrelError:
        return top, None
    return top, remote_id(url) if url else None
