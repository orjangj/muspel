"""A note as a snapshot held it: `issue show --at` prints it, `issue restore` writes it back."""

from pathlib import Path

from muspel import files, snapshot
from muspel.errors import MuspelError
from muspel.model import split_frontmatter
from muspel.ops import ID_REF, resolve_note

NO_SNAPSHOTS = "this realm keeps no snapshots; run `muspel realm init` to start them"


def _require(tree):
    if not snapshot.enabled(tree.root):
        raise MuspelError(NO_SNAPSHOTS)


def _lookup(tree, arg, cwd):
    """(the live note or None, its reference). A note that is gone is named by its reference."""
    try:
        note = resolve_note(tree, arg, cwd)
    except MuspelError:
        if not ID_REF.match(arg):
            raise
        return None, arg
    return note, note.ref


def _issues_glob(ref):
    project, number = ref.split(":")
    return f"projects/{project}/issues/{number}-*.md"


def _path_at(tree, ref, sha):
    """The path of the note ref in the snapshot sha, following transfers back to the reference it had then."""
    older = snapshot.transfers(tree.root)
    seen = set()
    while ref and ref not in seen:
        seen.add(ref)
        project, number = ref.split(":")
        for path in snapshot.files_at(tree.root, sha, f"projects/{project}/issues/"):
            if Path(path).parent.as_posix() == f"projects/{project}/issues" and Path(path).name.startswith(
                f"{number}-"
            ):
                return path
        ref = older.get(ref)
    return None


def _text_at(tree, ref, sha, shown):
    path = _path_at(tree, ref, sha)
    if path is None:
        raise MuspelError(f"{shown} is not in snapshot {sha[:7]}")
    return path, snapshot.blob(tree.root, sha, path).decode()


def show_at(tree, arg, when, cwd):
    """(path, snapshot, date, text) of the note as the snapshot `when` held it."""
    _require(tree)
    _, ref = _lookup(tree, arg, cwd)
    sha = snapshot.resolve(tree.root, when)
    path, text = _text_at(tree, ref, sha, ref)
    return tree.root / path, sha, snapshot.date(tree.root, sha), text


def restore(tree, arg, when, cwd):
    """Write a note back as the snapshot `when` held it, and return its path. A live note gets its old body under
    its current frontmatter; a deleted note comes back whole, with its evidence folders; a merged one is refused."""
    _require(tree)
    note, ref = _lookup(tree, arg, cwd)
    if note is not None:
        if when is None:
            raise MuspelError(f"{ref} exists; give --at <snapshot|date> to bring back an earlier text")
        sha = snapshot.resolve(tree.root, when)
        _, old = _text_at(tree, ref, sha, ref)
        front, _ = split_frontmatter(note.path.read_text(encoding="utf-8"))
        files.write_text(note.path, f"---\n{front}---\n{split_frontmatter(old)[1]}")
        files.add_trailer(f"Restored-from: {sha}")
        return note.path
    removed = snapshot.removal(tree.root, _issues_glob(ref))
    if removed is None:
        raise MuspelError(f"{ref} is in no snapshot of this realm")
    target = snapshot.trailers(tree.root, removed).get("Merged-into")
    if target:
        day = snapshot.date(tree.root, removed)
        raise MuspelError(f"{ref} was merged into {target} on {day}; its text is there")
    sha = snapshot.resolve(tree.root, when or f"{removed}^")
    path, text = _text_at(tree, ref, sha, ref)
    files.write_text(tree.root / path, text)
    project, number = ref.split(":")
    for evidence in snapshot.files_at(tree.root, sha, f"projects/{project}/evidence/"):
        if Path(evidence).parts[3].startswith(f"{number}-"):
            files.write_bytes(tree.root / evidence, snapshot.blob(tree.root, sha, evidence))
    files.add_trailer(f"Restored-from: {sha}")
    return tree.root / path
