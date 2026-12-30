"""Git checkouts and the remote that names them."""

import os
import re
import subprocess
from pathlib import Path

from muspel.errors import MuspelError

# git@host:path, or scheme://[user@]host[:port]/path
SCP_REMOTE = re.compile(r"^[^@/\s]+@([^:/\s]+):(.+)$")
URL_REMOTE = re.compile(r"^(?:ssh|https?|git)://(?:[^@/]+@)?([^:/]+)(?::\d+)?/(.+)$")
# Hosts that serve only SSH, mapped to the web host that names the same repos over HTTPS.
SSH_HOSTS = {
    "ssh.bitbucket.org": "bitbucket.org",
    "altssh.bitbucket.org": "bitbucket.org",
    "ssh.github.com": "github.com",
    "altssh.gitlab.com": "gitlab.com",
}
REPO_ID = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+/[^/\s]+(?:/[^/\s]+)*$")


# The variables that point git at a repo, its index or its objects (from `git rev-parse --local-env-vars`). muspel
# names its repo with -C, and these would override that: git sets GIT_DIR for the commands a hook or
# `git rebase -x` runs in a worktree, and muspel would then read or commit the caller's repo.
REPO_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_IMPLICIT_WORK_TREE",
    "GIT_COMMON_DIR",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_GRAFT_FILE",
    "GIT_SHALLOW_FILE",
    "GIT_NO_REPLACE_OBJECTS",
    "GIT_REPLACE_REF_BASE",
    "GIT_PREFIX",
)


def git_env(**extra):
    """The environment for a git call: the process's, without REPO_VARS, plus extra."""
    return {k: v for k, v in os.environ.items() if k not in REPO_VARS} | extra


def _git(path, *args):
    """git's output, or None when git fails or is not installed; without git every folder is a plain folder."""
    try:
        result = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, env=git_env())
    except OSError:
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def ignored(root, paths):
    """The paths, of those given, that git ignores in the repo holding root. Tracked files are never ignored. Outside
    a git repo, or without git, nothing is."""
    if not paths:
        return set()
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "check-ignore", "--stdin", "-z"],
            input="\0".join(str(p) for p in paths) + "\0",
            capture_output=True,
            text=True,
            env=git_env(),
        )
    except OSError:
        return set()
    if result.returncode != 0:  # 1: none ignored; 128: not a repo
        return set()
    return {Path(p).resolve() for p in result.stdout.split("\0") if p}


def remote_id(url):
    """The name muspel stores for a remote, `host/path` (`github.com/acme/api`); None for a local remote.
    The host is taken as written, so an SSH alias stays the alias; only a host that serves SSH alone
    (`ssh.bitbucket.org`) is read as its web host."""
    url = url.strip()
    match = SCP_REMOTE.match(url) or URL_REMOTE.match(url)
    if not match:
        return None
    host, path = SSH_HOSTS.get(match.group(1).lower(), match.group(1).lower()), match.group(2).strip("/")
    path = path.removesuffix(".git").strip("/")
    if not path:
        return None
    return f"{host}/{path}"


def canonical_id(repo):
    """A stored `host/path` with an SSH-only host replaced by its web host: `ssh.bitbucket.org/a/b` reads as
    `bitbucket.org/a/b`, so a repo linked over SSH matches an HTTPS clone."""
    host, sep, path = str(repo).partition("/")
    return f"{SSH_HOSTS.get(host.lower(), host)}{sep}{path}"


def is_repo_id(repo):
    """Whether a `repos` entry has the stored form `host/path`, with a dotted host."""
    return isinstance(repo, str) and bool(REPO_ID.match(repo))


def checkout_top(path):
    """The top-level folder of the git checkout containing path, or None."""
    top = _git(path, "rev-parse", "--show-toplevel")
    return Path(top) if top else None


def checkout_remote(top):
    """The URL muspel reads: `origin`, else the only remote; None without remotes. Several and no origin: error."""
    names = (_git(top, "remote") or "").split()
    if not names:
        return None
    if "origin" not in names and len(names) > 1:
        raise MuspelError(f"{top} has several remotes ({', '.join(names)}) and no `origin`; muspel reads `origin`")
    return _git(top, "remote", "get-url", "origin" if "origin" in names else names[0])


def checkout_repo(path):
    """(top-level folder, stored repo name) of the git checkout containing path. Either part is None when missing."""
    top = checkout_top(path)
    if top is None:
        return None, None
    try:
        url = checkout_remote(top)
    except MuspelError:
        return top, None
    return top, remote_id(url) if url else None
