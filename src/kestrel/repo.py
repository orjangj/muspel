"""Git checkouts and the remote that names them."""

import re
import subprocess
from pathlib import Path

from kestrel.errors import KestrelError

# git@host:path, or scheme://[user@]host[:port]/path
SCP_REMOTE = re.compile(r"^[^@/\s]+@([^:/\s]+):(.+)$")
URL_REMOTE = re.compile(r"^(?:ssh|https?|git)://(?:[^@/]+@)?([^:/]+)(?::\d+)?/(.+)$")
REPO_ID = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+/[^/\s]+(?:/[^/\s]+)*$")


def _git(path, *args):
    result = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def ssh_hostname(host):
    """The real host behind an SSH alias, as `ssh -G` reads it from the SSH config; host itself on any failure."""
    try:
        result = subprocess.run(["ssh", "-G", host], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return host
    for line in result.stdout.splitlines() if result.returncode == 0 else []:
        key, _, value = line.partition(" ")
        if key == "hostname" and value:
            return value
    return host


def remote_id(url, resolve_host=None):
    """The name kestrel stores for a remote, `host/path` (`github.com/acme/api`); None for a local remote.
    resolve_host maps an SSH host (an alias from the SSH config) to the real one."""
    url = url.strip()
    scp = SCP_REMOTE.match(url)
    match = scp or URL_REMOTE.match(url)
    if not match:
        return None
    host, path = match.group(1), match.group(2).strip("/")
    if resolve_host and (scp or url.startswith("ssh://")):
        real = resolve_host(host).lower()
        # `Host github.com` with `HostName ssh.github.com` is a port setting, not an alias: keep github.com.
        if not real.endswith("." + host.lower()):
            host = real
    host = host.lower()
    path = path.removesuffix(".git").strip("/")
    if not path:
        return None
    return f"{host}/{path}"


def is_repo_id(repo):
    """Whether a `repos` entry has the stored form `host/path`, with a dotted host."""
    return isinstance(repo, str) and bool(REPO_ID.match(repo))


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
    return top, remote_id(url, resolve_host=ssh_hostname) if url else None
