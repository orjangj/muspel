"""The realm's snapshots: a git repo at the realm root, and the commits muspel makes to it.

muspel commits through an index of its own, so a file the user or another session staged is never committed or
unstaged. Only the paths a snapshot commits are brought in line with the new HEAD in the shared index.
"""

import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from muspel.errors import MuspelError

# The author of a snapshot when git has no identity: muspel never writes git config.
FALLBACK_NAME = "muspel"
FALLBACK_EMAIL = "muspel@localhost"


def _run(root, *args, env=None, check=True):
    try:
        result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, env=env)
    except OSError as err:
        raise MuspelError(f"git is needed for the realm's snapshots: {err}") from None
    if check and result.returncode != 0:
        raise MuspelError(f"git {args[0]} failed in {root}: {result.stderr.strip()}")
    return result


def _out(root, *args, env=None):
    result = _run(root, *args, env=env, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def repo_top(path):
    """The top folder of the git repo holding path, or None. A path that does not exist yet is looked up from the
    nearest folder above it that does."""
    path = Path(path)
    existing = next(folder for folder in [path, *path.parents] if folder.exists())
    top = _out(existing, "rev-parse", "--show-toplevel")
    return Path(top).resolve() if top else None


def is_tracked(root, name):
    return _run(root, "ls-files", "--error-unmatch", "--", name, check=False).returncode == 0


@dataclass
class RepoInfo:
    branch: str
    remotes: list
    commits: int


def describe(root):
    branch = _out(root, "symbolic-ref", "--short", "-q", "HEAD") or "(detached)"
    remotes = (_out(root, "remote") or "").split()
    count = _out(root, "rev-list", "--count", "HEAD")
    return RepoInfo(branch, remotes, int(count) if count else 0)


def has_tracked_changes(root):
    return bool(_out(root, "status", "--porcelain", "--untracked-files=no"))


def init_repo(root):
    _run(root, "init", "-q")


def _identity_env(root):
    """The environment for a commit: the user's git identity when git has one, muspel's otherwise."""
    env = dict(os.environ)
    for role in ("AUTHOR", "COMMITTER"):
        if not (env.get(f"GIT_{role}_NAME") or _out(root, "config", "user.name")):
            env[f"GIT_{role}_NAME"] = FALLBACK_NAME
        if not (env.get(f"GIT_{role}_EMAIL") or _out(root, "config", "user.email")):
            env[f"GIT_{role}_EMAIL"] = FALLBACK_EMAIL
    return env


def _head(root):
    return _out(root, "rev-parse", "-q", "--verify", "HEAD")


def advance(root, tree, parent, message):
    """Commit tree on top of parent and move the branch to it, only if HEAD is still parent. Returns the new SHA."""
    args = ["commit-tree", tree, "-m", message] + (["-p", parent] if parent else [])
    sha = _run(root, *args, env=_identity_env(root)).stdout.strip()
    ref = _out(root, "symbolic-ref", "-q", "HEAD")
    if not ref:
        raise MuspelError(f"HEAD in {root} is detached; no snapshot taken")
    old = parent or "0" * len(sha)
    result = _run(root, "update-ref", "-m", f"muspel: {message}", ref, sha, old, check=False)
    if result.returncode != 0:
        raise MuspelError(f"the snapshots in {root} moved on while muspel committed; no snapshot taken")
    return sha


def commit(root, paths, message):
    """Commit the current state of paths (files or folders, relative to root) as one snapshot. Returns its SHA, or
    None when the paths hold no change."""
    root = Path(root)
    parent = _head(root)
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        if parent:
            _run(root, "read-tree", parent, env=env)
        _run(root, "add", "-A", "--", *paths, env=env)
        tree = _run(root, "write-tree", env=env).stdout.strip()
    if parent and tree == _out(root, "rev-parse", f"{parent}^{{tree}}"):
        return None
    sha = advance(root, tree, parent, message)
    # The shared index still holds the old HEAD for these paths; bring only them in line.
    _run(root, "reset", "-q", "--", *paths)
    return sha
