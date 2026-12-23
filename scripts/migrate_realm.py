"""Move a realm to the layout where every note is an issue.

    PYTHONPATH=src python3 scripts/migrate_realm.py ~/notes

Each step is safe to run again on a realm it has already moved:

1. Epics move from `projects/<p>/epics/` into `projects/<p>/issues/` with `type: epic`. Links, parents and
   blockers that name an epic follow it, and an epics folder left empty is removed.
2. Every issue and epic gets every key of `muspel.model.FIELDS`, in that order, with the empty value where it had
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


def _move_epics(tree, touched):
    for old in tree.old_epic_files():
        new = old.parent.parent / "issues" / old.name
        if new.exists():
            raise SystemExit(f"{new.relative_to(tree.root)} exists; rename one of the two notes first")
        _move_note(tree, old, new, touched)
        meta, _, _ = tree._parse(new)
        _rewrite_frontmatter(new, {**(meta or {}), "type": EPIC})
    for name in tree.projects():
        folder = tree.project_dir(name) / "epics"
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()


def _rewrite_frontmatter(path, meta):
    """Write meta with every field into the note at path; leave the file alone when nothing changes."""
    front, rest = split_frontmatter(path.read_text())
    text = dump_frontmatter(_with_every_field(meta)) + rest
    if front is not None and text != path.read_text():
        path.write_text(text)


def migrate(root):
    tree = Tree(root)
    touched = Touched()
    _move_epics(tree, touched)
    tree = Tree(root)
    for note in [*tree.issues(), *tree.epics()]:
        _rewrite_frontmatter(note.path, {k: v for k, v in note.meta.items() if k != "__error__"})


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    migrate(Path(sys.argv[1]).expanduser())
