"""The rows, JSON and search results of the list commands: notes in rank order with their priority and blockers."""

import json
from dataclasses import dataclass

from muspel.model import (
    BLOCKED,
    DRAFT,
    EPIC,
    PLANS,
    SHARED,
    Issue,
)
from muspel.render import (
    epic_children,
    epic_key,
    epic_progress,
    json_header,
    note_index,
    open_blockers,
    rank_key,
)

SORTS = {
    "rank": None,
    "priority": lambda row: (row.get("priority") is None, -(row.get("priority") or 0)),
    "due": lambda row: (not row.get("due"), str(row.get("due") or "")),
    "created": lambda row: (not row.get("created"), str(row.get("created") or "")),
    "title": lambda row: row["title"].casefold(),
}  # rank: the default order; the others keep it for ties


def _sorted(rows, sort):
    """rows, sorted by a key of SORTS; rank keeps them as they are."""
    return sorted(rows, key=SORTS[sort]) if SORTS[sort] else rows


@dataclass
class Notes:
    """Every note of the realm, loaded once for one command, with the index and refs the JSON builders need."""

    issues: list
    epics: list
    drafts: list
    by_path: dict  # a NoteIndex of the issues
    refs: dict  # {resolved path: `<project>:<id>`} of every note that has an id


def load_notes(tree):
    epics = tree.epics()
    issues = tree.issues(epics=epics)
    drafts = tree.drafts(issues=issues, epics=epics)
    refs = {n.path.resolve(): n.ref for n in [*issues, *epics] if n.ref}
    return Notes(issues, epics, drafts, note_index(tree, issues), refs)


def _dump(tree, rows, sort):
    """The `--json` text of a list: the header and the rows, sorted by a key of SORTS."""
    return json.dumps({**json_header(tree.root), "issues": _sorted(rows, sort)}, indent=2)


def section_key(note):
    """Where a note comes in a list: open notes by section, now, next, backlog, then closed notes and notes with no
    plan. A closed note keeps the plan it had while open, so the plan alone would sort it among the open ones."""
    return PLANS.index(note.plan) if note.is_open and note.plan in PLANS else len(PLANS)


def list_json(tree, sort="rank", **filters):
    """The `--json` text of issue_list_rows."""
    return _dump(tree, issue_list_rows(tree, load_notes(tree), **filters), sort)


def issue_list_rows(tree, notes, project=None, plan=None, status=None, include_closed=False, parent=None, types=None):
    """The rows of open issues, or all with include_closed, or those with one status, by project, section and rank.
    parent: an epic's path; only its issues. types: types or subtypes; only issues of one of them."""
    issues = list(notes.issues) if parent is None else epic_children(parent, notes.issues)
    if project:
        tree.require_project(project)
        issues = [i for i in issues if i.project == project or (i.project == SHARED and project in i.projects)]
    if plan:
        issues = [i for i in issues if i.plan == plan and i.is_open]
    issues = _with_status(issues, status, include_closed, notes.by_path)
    if types:
        issues = [i for i in issues if i.type in types or i.meta.get("subtype") in types]
    issues.sort(key=lambda i: (i.project, section_key(i), rank_key(i, notes.by_path)))
    return issue_rows(tree, issues, notes)


def _with_status(notes, status, include_closed, by_path):
    """The notes with status, where `blocked` means open with an open blocker (an epic has none) and `draft` open
    without a type or full score; with no status, the open ones, or all with include_closed."""
    if status == BLOCKED:
        return [n for n in notes if n.is_open and getattr(n, "blocked_by", ()) and open_blockers(n, by_path)]
    if status == DRAFT:
        return [n for n in notes if getattr(n, "is_draft", False)]
    if status:
        return [n for n in notes if n.status == status]
    return notes if include_closed else [n for n in notes if n.is_open]


def notes_json(tree, project=None, status=None, include_closed=False, sort="rank", types=None):
    """Epics and issues in one `issues` list: per project its epics by cost of delay, then its issues by section
    and rank; drafts among them. sort: a key of SORTS, applied to the whole list. types: only notes of these types
    or subtypes; epics only when `epic` is one of them."""
    notes = load_notes(tree)
    filters = {"project": project, "status": status, "include_closed": include_closed}
    epics = epic_list_rows(tree, notes, **filters) if not types or EPIC in types else []
    issues = issue_list_rows(tree, notes, **filters, types=types)
    return _dump(tree, sorted([*epics, *issues], key=lambda row: row["project"]), sort)


def epics_json(tree, sort="rank", **filters):
    """The `--json` text of epic_list_rows."""
    return _dump(tree, epic_list_rows(tree, load_notes(tree), **filters), sort)


def epic_list_rows(tree, notes, project=None, status=None, include_closed=False, children=False):
    """The rows of open epics, or all with include_closed, or those with one status, by project and cost of delay.
    children: add each epic's issues, by rank; closed ones only with include_closed."""
    epics = list(notes.epics)
    if project:
        tree.require_project(project)
        epics = [e for e in epics if e.project == project]
    epics = _with_status(epics, status, include_closed, notes.by_path)
    epics.sort(key=lambda e: (e.project, *epic_key(e)))
    rows = [_epic_row(tree, e, notes.issues) for e in epics]
    if children:
        for epic, row in zip(epics, rows, strict=True):
            row["children"] = _child_rows(tree, epic, notes, include_closed)
    return rows


def _epic_row(tree, epic, notes):
    """An epic's row with the keys issues_json gives an issue's: an epic has no blockers and is never raised."""
    row = epic.to_json(tree.root, *epic_progress(epic, notes))
    row.update(open_blocker_refs=[], effective_priority=epic.priority, raised_by=None)
    return row


def _child_rows(tree, epic, notes, include_closed):
    """The rows of an epic's issues, by section and rank, each with `kind` first; closed ones with include_closed."""
    shown = [n for n in epic_children(epic.path, notes.issues) if include_closed or n.is_open]
    issues = sorted(
        (n for n in shown if isinstance(n, Issue)), key=lambda i: (section_key(i), rank_key(i, notes.by_path))
    )
    return [{"kind": "issue", **row} for row in issue_rows(tree, issues, notes)]


def search_issues(tree, text):
    needle = text.lower()
    return [i for i in tree.issues() if needle in i.title.lower() or needle in i.body.lower()]


def blocker_refs(note, blockers, refs):
    """How a list names each of note's blockers: a note by its `<project>:<id>` (its file name while it has no id),
    a URL by its last part, `#12` for a number."""
    names = []
    for blocker in blockers:
        if "://" in blocker:
            tail = blocker.rstrip("/").rsplit("/", 1)[-1]
            names.append(f"#{tail}" if tail.isdigit() else tail)
        else:
            target = note.link_target(blocker)
            names.append((refs.get(target) or target.name) if target else blocker)
    return names


def issues_json(tree, issues, sort="rank"):
    """The `--json` text of the rows of issues, as given."""
    return _dump(tree, issue_rows(tree, issues, load_notes(tree)), sort)


def issue_rows(tree, issues, notes):
    """The `--json` rows of issues, with their open blockers and the priority they rank by."""
    by_path, refs = notes.by_path, notes.refs
    rows = []
    for i in issues:
        blockers = open_blockers(i, by_path) if i.is_open else []
        row = i.to_json(tree.root, open_blockers=blockers)
        row["open_blocker_refs"] = blocker_refs(i, blockers, refs)
        raised = by_path.raised.get(i.path.resolve())
        row["effective_priority"] = raised.priority if raised else i.priority
        row["raised_by"] = (raised.source.ref or None) if raised else None
        rows.append(row)
    return rows
