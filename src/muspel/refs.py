"""Naming and finding notes: a note's ref (`api:3`), a rank on a roadmap as last generated (`api:now:1`, `now:2`),
or a path, resolved to the note. Reads the realm; changes nothing."""

import re
from pathlib import Path

from muspel.errors import MuspelError
from muspel.model import NOTE_REF, PLANS, Epic, Issue
from muspel.render import DRAFTS, EPICS, ROW, SECTION_TITLES, generated_block

RANK_REF = re.compile(r"^(?:[a-z0-9][a-z0-9_-]*:)?(?:now|next|backlog|epics|drafts):\d+$")


KIND_NAMES = {None: "an issue note", Issue: "an issue note", Epic: "an epic note"}


def resolve_note(tree, arg, cwd, kind=None):
    """An issue of any type, epics and drafts included, from an id (`api:3`), a rank (`api:now:1`, `now:2`,
    `api:epics:1`, `api:drafts:1`) or a note path, relative to cwd. kind: Issue or Epic, to accept only that kind."""
    if NOTE_REF.match(arg):
        note = note_by_ref(tree, arg)
    else:
        path = resolve_ref(tree, arg) if RANK_REF.match(arg) else (Path(cwd) / arg).resolve()
        note = next((n for n in [*tree.issues(), *tree.epics()] if n.path.resolve() == path), None)
    if note is None or (kind and not isinstance(note, kind)):
        raise MuspelError(f"'{arg}' is not {KIND_NAMES[kind]} in {tree.root}")
    return note


def note_by_ref(tree, arg):
    """The note a `<project>:<id>` reference names."""
    project, number = NOTE_REF.match(arg).groups()
    tree.require_project(project)
    for note in project_notes(tree, project):
        if note.id == int(number):
            return note
    raise MuspelError(f"no note {arg}")


def ref_of(tree, path):
    """The ref of the note at path, or empty while it has none."""
    path = Path(path).resolve()
    return next((ref for ref, p in tree.refs().items() if p == path), "")


def project_notes(tree, project):
    return [n for n in [*tree.issues(), *tree.epics()] if n.project == project]


def resolve_ref(tree, ref):
    """`<project>:<drafts|now|next|backlog|epics>:<n>` or `<now|next|epics>:<n>`, read from the roadmap as
    last generated."""
    parts = ref.split(":")
    if len(parts) == 3:
        project, plan, rank = parts
        tree.require_project(project)
        plans = [DRAFTS, *PLANS, EPICS]
    elif len(parts) == 2:
        project = None
        plan, rank = parts
        plans = ["now", "next", EPICS]
    else:
        raise MuspelError(
            f"reference '{ref}' must be <project>:<drafts|now|next|backlog|epics>:<n> or <now|next|epics>:<n>"
        )
    if plan not in plans or not rank.isdigit():
        raise MuspelError(f"reference '{ref}': section must be one of {plans} and the rank a number")
    rows = roadmap_rows(tree, project, plan)
    if not 1 <= int(rank) <= len(rows):
        raise MuspelError(f"reference '{ref}': {SECTION_TITLES[plan]} has {len(rows)} rows")
    return rows[int(rank) - 1]


def roadmap_rows(tree, project, plan):
    """Note paths of a roadmap section, in rank order, as last generated. project None is the global roadmap."""
    roadmap = tree.root / "ROADMAP.md" if project is None else tree.project_dir(project) / "ROADMAP.md"
    text = generated_block(roadmap.read_text(encoding="utf-8")) if roadmap.is_file() else None
    if text is None:
        raise MuspelError(f"{roadmap.relative_to(tree.root)} is not generated yet; run `muspel forge`")
    match = re.search(rf"^## {SECTION_TITLES[plan]}(?: \(\d+\))?\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    rows = [ROW.match(line) for line in (match.group(1) if match else "").splitlines()]
    return [(roadmap.parent / r.group(3)).resolve() for r in rows if r]
