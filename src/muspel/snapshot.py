"""The realm's snapshots: a git repo at the realm root, and the commits muspel makes to it.

muspel commits through an index of its own, so a file the user or another session staged is never committed or
unstaged. Only the paths a snapshot commits are brought in line with the new HEAD in the shared index.
"""

import random
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from muspel import files
from muspel.errors import MuspelError
from muspel.repo import git_env

# The author of a snapshot when git has no identity: muspel never writes git config.
FALLBACK_NAME = "muspel"
FALLBACK_EMAIL = "muspel@localhost"


def _run(root, *args, env=None, check=True, input=None):
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, env=env or git_env(), input=input
        )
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


def enabled(root):
    """Whether the realm at root keeps snapshots: it is the top of a git repo that has committed its muspel.toml."""
    root = Path(root)
    return (root / ".git").exists() and is_tracked(root, "muspel.toml")


# Notes a snapshot names in its subject; the rest are counted.
NAMED_NOTES = 3
NOTE_FILE = re.compile(r"^(\d+)-")


def note_ref(path):
    """The reference of the note at path, relative to the realm root: `api:12`; None for any other file."""
    parts = Path(path).parts
    match = NOTE_FILE.match(parts[-1]) if len(parts) == 4 and parts[0] == "projects" and parts[2] == "issues" else None
    return f"{parts[1]}:{match[1]}" if match and parts[-1].endswith(".md") else None


def message(command, paths, body=(), session=None, trailers=()):
    """A snapshot's message: the command and the notes it touched, `issue close: api:12`; body lines, such as the
    command line; trailers, the session last."""
    refs = list(dict.fromkeys(ref for ref in map(note_ref, paths) if ref))
    named = ", ".join(refs[:NAMED_NOTES])
    if len(refs) > NAMED_NOTES:
        named += f" and {len(refs) - NAMED_NOTES} more"
    lines = [f"{command}: {named}" if named else command]
    if body:
        lines += ["", *body]
    trailers = [*trailers, *([f"Session: {session}"] if session else [])]
    if trailers:
        lines += ["", *trailers]
    return "\n".join(lines)


# A session's pending list older than this belongs to a session that ended without saying so; `forge` takes its
# files as edits outside muspel.
PENDING_DAYS = 1


def _pending_dir(root):
    return Path(root) / ".git" / "muspel" / "pending"


def add_pending(root, session, path):
    """Note that session edited path (relative to root) by hand; the end of its turn commits it."""
    folder = _pending_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / session, "a", encoding="utf-8") as out:
        out.write(f"{path}\n")


def _read_paths(path):
    try:
        return list(dict.fromkeys(line for line in path.read_text(encoding="utf-8").splitlines() if line))
    except OSError:
        return []


def commit_pending(root, session, body=()):
    """Commit the files session edited by hand as one snapshot. Returns its SHA, or None.

    The list is moved aside first, so an edit the session records meanwhile starts a new list instead of being
    dropped with this one."""
    folder = _pending_dir(root)
    path = folder / session
    taking = folder / f"{session}.taking"
    if path.exists():
        if taking.exists():
            _append(taking, path)
        else:
            path.rename(taking)
    paths = _read_paths(taking)
    if not paths:
        return None
    sha = commit(root, paths, message("edit", paths, body, session=session))
    taking.unlink()
    return sha


def _append(target, source):
    with open(target, "a", encoding="utf-8") as out:
        out.write(source.read_text(encoding="utf-8"))
    source.unlink()


def _stale(path, now):
    try:
        return now - path.stat().st_mtime >= PENDING_DAYS * 86400
    except OSError:  # a session committed and removed its list meanwhile
        return None


def drop_stale(root, now=None):
    """Remove the pending lists of sessions that ended without saying so, once `forge` has committed their files."""
    now = now or time.time()
    folder = _pending_dir(root)
    for path in folder.iterdir() if folder.is_dir() else []:
        if _stale(path, now):
            path.unlink(missing_ok=True)


def claimed(root, now=None):
    """The paths that sessions edited and will commit at the end of their turn."""
    now = now or time.time()
    folder = _pending_dir(root)
    if not folder.is_dir():
        return set()
    return {line for path in folder.iterdir() if _stale(path, now) is False for line in _read_paths(path)}


def unclaimed(root, claimed_paths):
    """Files changed in the working tree that nobody staged and no session claims: edits made outside muspel, such
    as in an editor."""
    out = _run(root, "status", "--porcelain=v1", "-z", "--untracked-files=all").stdout.split("\0")
    paths = []
    entries = iter(out)
    for entry in entries:
        if not entry:
            continue
        staged, path = entry[0], entry[3:]
        if staged == "R":
            next(entries, None)
        if staged in (" ", "?") and path not in claimed_paths and not files.is_temp_file(path):
            paths.append(path)
    return paths


def _identity_env(root):
    """The environment for a commit: the user's git identity when git has one, muspel's otherwise."""
    env = git_env()
    found = _run(root, "config", "--get-regexp", r"^user\.(name|email)$", check=False).stdout
    user = dict(line.split(" ", 1) for line in found.splitlines() if " " in line)  # the last value of a key wins
    for role in ("AUTHOR", "COMMITTER"):
        if not (env.get(f"GIT_{role}_NAME") or user.get("user.name")):
            env[f"GIT_{role}_NAME"] = FALLBACK_NAME
        if not (env.get(f"GIT_{role}_EMAIL") or user.get("user.email")):
            env[f"GIT_{role}_EMAIL"] = FALLBACK_EMAIL
    return env


def _head(root):
    """HEAD and its tree; (None, None) in a repo with no commit yet."""
    result = _run(root, "rev-parse", "-q", "HEAD", "HEAD^{tree}", check=False)
    return tuple(result.stdout.split()) if result.returncode == 0 else (None, None)


class Moved(MuspelError):
    """HEAD moved on while a snapshot was built: another session committed in between."""


def advance(root, tree, parent, message):
    """Commit tree on top of parent and move the branch to it, only if HEAD is still parent. Returns the new SHA."""
    args = ["commit-tree", tree, "-m", message] + (["-p", parent] if parent else [])
    sha = _run(root, *args, env=_identity_env(root)).stdout.strip()
    ref = _out(root, "symbolic-ref", "-q", "HEAD")
    if not ref:
        raise MuspelError(f"HEAD in {root} is detached")
    old = parent or "0" * len(sha)
    result = _run(root, "update-ref", "-m", f"muspel: {message}", ref, sha, old, check=False)
    if result.returncode != 0:
        raise Moved(f"the snapshots in {root} kept moving on while muspel committed")
    return sha


# How often a snapshot is rebuilt on a newer HEAD when other sessions keep committing first, and the longest wait
# before a new attempt. The wait is random, so two sessions that collide do not collide again in step.
ATTEMPTS = 30
RETRY_WAIT = 0.05
# The shared index is locked while another git command writes it; wait this long between tries.
LOCK_WAIT = 0.05


def _addable(root, paths, env):
    """The paths git can add: those that exist or that the private index holds, less the ignored ones."""
    held = [p for p in _run(root, "ls-files", "-z", "--", *paths, env=env).stdout.split("\0") if p]
    kept = [p for p in paths if (root / p).exists() or any(h == p or h.startswith(f"{p}/") for h in held)]
    if not kept:
        return []
    ignored = _run(root, "check-ignore", "-z", "--stdin", env=env, check=False, input="\0".join(kept))
    skip = set(ignored.stdout.split("\0"))
    return [p for p in kept if p not in skip]


def _tree(root, parent, paths):
    """The tree of parent with paths taken from the working tree, and the paths that went in."""
    with tempfile.TemporaryDirectory() as tmp:
        env = git_env(GIT_INDEX_FILE=str(Path(tmp) / "index"))
        if parent:
            _run(root, "read-tree", parent, env=env)
        added = _addable(root, paths, env)
        if added:
            _run(root, "add", "-A", "--", *added, env=env)
        return _run(root, "write-tree", env=env).stdout.strip(), added


def _sync_index(root, paths):
    """Bring the shared index in line with the new HEAD for paths, and only for them; another git command may hold
    its lock for a moment."""
    for _ in range(ATTEMPTS):
        result = _run(root, "reset", "-q", "--", *paths, check=False)
        if result.returncode == 0 or "index.lock" not in result.stderr:
            return
        time.sleep(LOCK_WAIT)


def commit(root, paths, message):
    """Commit the current state of paths (files or folders, relative to root) as one snapshot. Returns its SHA, or
    None when the paths hold no change.

    The tree starts from the latest HEAD and replaces only these paths, so when another session commits first, the
    snapshot is rebuilt on top of its commit and keeps its changes."""
    root = Path(root)
    paths = [str(p) for p in paths]
    for attempt in range(ATTEMPTS):
        parent, parent_tree = _head(root)
        tree, added = _tree(root, parent, paths)
        if tree == parent_tree:
            return None
        try:
            sha = advance(root, tree, parent, message)
        except Moved:
            if attempt == ATTEMPTS - 1:
                raise
            time.sleep(random.uniform(0, RETRY_WAIT))
            continue
        _sync_index(root, added)
        return sha
    return None


def subject(root, sha):
    return _out(root, "log", "-1", "--format=%s", sha)


def maintain(root):
    """Pack the snapshots' loose objects when git finds there are many; a commit through commit-tree never does."""
    _run(root, "gc", "--auto", "--quiet", check=False)


DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def resolve(root, when):
    """The snapshot `when` names: a commit id or a prefix of one, or a date for the last snapshot of that day."""
    if DATE.match(when):
        sha = _out(root, "rev-list", "-1", f"--before={when} 23:59:59", "HEAD")
        if not sha:
            raise MuspelError(f"no snapshot on or before {when}")
        return sha
    sha = _out(root, "rev-parse", "--verify", "-q", f"{when}^{{commit}}")
    if not sha:
        raise MuspelError(f"no snapshot '{when}'")
    return sha


def files_at(root, sha, folder):
    """The files under folder in the snapshot sha, relative to root."""
    return [p for p in _run(root, "ls-tree", "-r", "-z", "--name-only", sha, "--", folder).stdout.split("\0") if p]


def blob(root, sha, path):
    """The bytes of path in the snapshot sha."""
    result = subprocess.run(
        ["git", "-C", str(root), "cat-file", "blob", f"{sha}:{path}"], capture_output=True, env=git_env()
    )
    if result.returncode != 0:
        raise MuspelError(f"{path} is not in snapshot {sha[:7]}")
    return result.stdout


def removal(root, pattern):
    """The last snapshot that deleted a file matching the glob pattern, or None."""
    return _out(root, "log", "-1", "--format=%H", "--diff-filter=D", "--", f":(glob){pattern}") or None


def trailers(root, sha):
    """The trailers of the snapshot sha, by key; the last one wins."""
    text = _out(root, "log", "-1", "--format=%(trailers:only,unfold)", sha) or ""
    return dict(line.split(": ", 1) for line in text.splitlines() if ": " in line)


def date(root, sha):
    return _out(root, "log", "-1", "--format=%cs", sha)


def transfers(root):
    """{new reference: old reference} from the `Transferred:` trailers of every snapshot."""
    text = _out(root, "log", "--format=%(trailers:key=Transferred,valueonly)") or ""
    pairs = [line.split(" -> ", 1) for line in text.splitlines() if " -> " in line]
    return {new.strip(): old.strip() for old, new in pairs}
