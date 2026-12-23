"""Move a realm to the layout where every note is an issue.

    PYTHONPATH=src python3 scripts/migrate_realm.py ~/notes

Each step is safe to run again on a realm it has already moved:

1. Epics move from `projects/<p>/epics/` into `projects/<p>/issues/` with `type: epic`. Links, parents and
   blockers that name an epic follow it, and an epics folder left empty is removed.
2. Drafts move from `projects/<p>/drafts/` into `projects/<p>/issues/` as open issues with no type, planned in
   the backlog, open since the day they were written. Links and blockers follow them, as for epics.
3. Every issue and epic gets every key of `muspel.model.FIELDS`, in that order, with the empty value where it had
   none. A key muspel does not know stays, after the others. Comments in the frontmatter are not kept.

This script is not a muspel command: it moves the realms that exist before the first release, and goes once
they have moved.
"""

import sys
from pathlib import Path

from muspel.model import EPIC, FIELDS, dump_frontmatter, new_meta, split_frontmatter
from muspel.ops import Touched, _move_note
from muspel.tree import Tree


def _with_every_field(meta):
    """meta with every key of FIELDS in order, then any other key it holds."""
    known = new_meta(**{k: meta[k] for k in FIELDS if k in meta})
    return known | {k: v for k, v in meta.items() if k not in FIELDS}


def _move_folder(tree, kind, old_files, fields, touched):
    """Move the notes of old_files from each project's kind folder into its issues folder, with fields(meta) set
    over their frontmatter, and remove a kind folder left empty."""
    for old in old_files:
        new = old.parent.parent / "issues" / old.name
        if new.exists():
            raise SystemExit(f"{new.relative_to(tree.root)} exists; rename one of the two notes first")
        _move_note(tree, old, new, touched)
        meta = tree._parse(new)[0] or {}
        _rewrite_frontmatter(new, {**meta, **fields(meta)})
    for name in tree.projects():
        folder = tree.project_dir(name) / kind
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()


def _draft_fields(meta):
    """A draft held only an id and its created date: it becomes open since then, in the backlog, with no type."""
    created = str(meta.get("created") or "")
    return {"type": "", "status": "open", "since": created, "created": created, "plan": "backlog"}


def _rewrite_frontmatter(path, meta):
    """Write meta with every field into the note at path; leave the file alone when nothing changes."""
    front, rest = split_frontmatter(path.read_text())
    text = dump_frontmatter(_with_every_field(meta)) + rest
    if front is not None and text != path.read_text():
        path.write_text(text)


def migrate(root):
    tree = Tree(root)
    touched = Touched()
    _move_folder(tree, "epics", tree.old_epic_files(), lambda meta: {"type": EPIC}, touched)
    _move_folder(tree, "drafts", tree.old_draft_files(), _draft_fields, touched)
    tree = Tree(root)
    for note in [*tree.issues(), *tree.epics()]:
        _rewrite_frontmatter(note.path, {k: v for k, v in note.meta.items() if k != "__error__"})


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    migrate(Path(sys.argv[1]).expanduser())
