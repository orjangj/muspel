"""Generate roadmaps and history from the issue notes, and resolve references to their rows."""

import datetime
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from muspel.model import PLANS, SHARED, TYPES, Issue
from muspel.tree import BEGIN, END, PROJECT_FILE, MuspelError
from muspel.upstream import closed_urls

JSON_VERSION = 6


def json_header(root):
    """The keys every `--json` document starts with: its version and the realm's absolute path, which a note's
    relative `path` is joined to."""
    return {"version": JSON_VERSION, "realm": str(root)}


SECTION_TITLES = {
    "drafts": "Drafts",
    "now": "Now",
    "next": "Next",
    "backlog": "Backlog",
    "epics": "Epics",
    "todos": "Todos",
}
TODOS = "todos"
EPICS = "epics"
DRAFTS = "drafts"
# A roadmap row: rank, then an optional `<project>:<id>` cell (rows written before ids have none), then the link.
ROW = re.compile(r"^\| (\d+) \| (?:[a-z0-9][a-z0-9_-]*:\d+ \| | \| )?\[([^\]]*)\]\(([^)]+)\)")
MOVE_SECTIONS = ["drafts", *PLANS, "todos"]


def text_table(headers, rows, width=None, cut=-1):
    """Rows under a header, columns padded to their widest cell, two spaces apart. With width, column cut (the
    last by default) is narrowed so each line fits, and a cell cut short ends in an ellipsis."""
    widths = [max(len(str(cell)) for cell in column) for column in zip(headers, *rows, strict=True)]
    cut %= len(widths)
    if width is not None:
        others = sum(w + 2 for i, w in enumerate(widths) if i != cut)
        widths[cut] = min(widths[cut], max(width - others, 1))
    lines = []
    for row in [headers, *rows]:
        cells = [str(cell) for cell in row]
        if len(cells[cut]) > widths[cut]:
            cells[cut] = cells[cut][: widths[cut] - 1] + "\u2026"
        padded = [cell.ljust(w) for cell, w in zip(cells[:-1], widths[:-1], strict=True)]
        lines.append("  ".join([*padded, cells[-1]]).rstrip())
    return "\n".join(lines)


def link_text(blockers, blocks=None):
    """The LINKS cell of a list: `blocked by api:1, #12` for open blockers, `blocks api:4` for the issue that
    raises a blocker's priority, both joined by `; `."""
    parts = [f"blocked by {', '.join(blockers)}"] if blockers else []
    return "; ".join([*parts, *([f"blocks {blocks}"] if blocks else [])])


def link(path, base):
    return Path(os.path.relpath(path, base)).as_posix()


MD_LINK = re.compile(r"\]\(([^)\s]+)\)")


def rebase_links(text, source_dir, base):
    """text with each relative markdown link target, written from source_dir, rewritten to be read from base.
    URLs, mail links, absolute paths and bare anchors stay as they are."""

    def swap(match):
        target = match.group(1)
        if ":" in target or target.startswith(("#", "/")):
            return match.group(0)
        path, hash_, anchor = target.partition("#")
        return f"]({link((Path(source_dir) / path).resolve(), base)}{hash_}{anchor})"

    return MD_LINK.sub(swap, text)


def upstream_label(url):
    """A short link to an upstream issue: `#12` for a number (GitHub, Bitbucket), else the last part (`API-18`)."""
    if not url:
        return ""
    tail = url.rstrip("/").rsplit("/", 1)[-1]
    return f"[#{tail}]({url})" if tail.isdigit() else f"[{tail}]({url})"


# Any generated block, whatever its BEGIN text says: a marker written by an older version still counts.
BLOCK = re.compile(r"<!-- BEGIN GENERATED\b[^\n]*-->.*?" + re.escape(END), re.S)


def generated_block(text):
    """The first generated block of text, markers included; None when it has none."""
    match = BLOCK.search(text)
    return match.group(0) if match else None


def list_priority(priority, effective=None):
    """A priority as the issue list shows it: `3`, empty for a draft, or `5^` when a blocked issue raises it to 5."""
    if effective is not None:
        return f"{effective:g}^"
    return "" if priority is None else f"{priority:g}"


def priority_text(priority, effective=None, source=""):
    """A priority as the roadmap shows it: `3`, or `1.2 (5 from api:4)` when it is raised by the issue source; empty
    for a draft, which has none."""
    own = "" if priority is None else f"{priority:g}"
    return own if effective is None else f"{own} ({effective:g} from {source})"


def _priority_cell(issue, by_path):
    raised = by_path.raised.get(issue.path.resolve())
    if raised is None:
        return priority_text(issue.priority)
    return priority_text(issue.priority, raised.priority, raised.source.ref or raised.source.title)


def _parent_cell(issue, by_path, base):
    if not issue.parent:
        return ""
    target = (issue.path.parent / issue.parent).resolve()
    parent = by_path.get(target)
    return f"[{parent.title if parent else target.stem}]({link(target, base)})"


def _projects_cell(issue):
    if issue.project != SHARED:
        return issue.project
    return ", ".join(issue.projects) or "-"


def _table(issues, base, by_path, with_projects=False):
    if not issues:
        return "_None._"
    head = (
        ["#", "ID", "Issue"] + (["Projects"] if with_projects else []) + ["Type", "Evidence", "P", "Parent", "Upstream"]
    )
    head.append("Blocked by")
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    ranked = sorted(issues, key=lambda i: rank_key(i, by_path))
    for rank, issue in enumerate(ranked, 1):
        cells = [str(rank), issue.ref, f"[{issue.title}]({link(issue.path, base)})"]
        if with_projects:
            cells.append(_projects_cell(issue))
        cells += [
            issue.type,
            ", ".join(issue.evidence),
            _priority_cell(issue, by_path),
            _parent_cell(issue, by_path, base),
            upstream_label(issue.upstream),
            _blocker_cell(issue, open_blockers(issue, by_path), by_path, base),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _sections(issues, plans, base, by_path, with_projects=False):
    parts = []
    for plan in plans:
        chosen = [i for i in issues if i.is_open and not i.is_draft and i.plan == plan]
        parts.append(f"## {SECTION_TITLES[plan]}\n\n{_table(chosen, base, by_path, with_projects)}")
    return "\n\n".join(parts)


def _belongs_to(issue, project):
    return issue.project == project or (issue.project == SHARED and project in issue.projects)


class NoteIndex(dict):
    """Notes by resolved path, with the URLs that `muspel forge --fetch` last read as closed."""

    def __init__(self, notes, closed=frozenset()):
        super().__init__((n.path.resolve(), n) for n in notes)
        self.closed_urls = closed
        self._inherited = None

    @property
    def raised(self):
        """The open issues that rank above their own priority as blockers, by resolved path: see raised_priorities."""
        return self._inheritance()[0]

    @property
    def heights(self):
        """How long the chain of open issues waiting for each blocker is, by resolved path: see _heights."""
        return self._inheritance()[1]

    def _inheritance(self):
        if self._inherited is None:
            self._inherited = raised_priorities(self)
        return self._inherited


@dataclass(frozen=True)
class Raised:
    priority: float
    source: object  # the open issue whose own priority it is, at the end of the chain of waiters


PLAN_ORDER = {plan: n for n, plan in enumerate(PLANS)}


def raised_priorities(by_path):
    """Priority inheritance among the open issues of by_path: an open issue that blocks another open issue, directly
    or through a chain, ranks at the highest priority among those waiting for it. Only a waiter planned in the same
    section or an earlier one counts, so work planned later does not reorder work planned now. {resolved path:
    Raised} for the issues raised above their own priority, and the heights of the blockers (see _heights); a
    cycle in blocked_by is cut where it closes."""
    waiters = {}
    for waiter in by_path.values():
        if not (isinstance(waiter, Issue) and waiter.is_open):
            continue
        for blocker in waiter.blocked_by:
            target = None if "://" in blocker else (waiter.path.parent / blocker).resolve()
            note = by_path.get(target)
            if not (isinstance(note, Issue) and note.is_open and target != waiter.path.resolve()):
                continue
            if PLAN_ORDER.get(waiter.plan, len(PLANS)) <= PLAN_ORDER.get(note.plan, len(PLANS)):
                waiters.setdefault(target, []).append(waiter)

    def highest(path, seen):
        top = None
        for waiter in waiters.get(path, ()):
            here = waiter.path.resolve()
            if here in seen:
                continue
            own = Raised(waiter.priority, waiter) if waiter.priority is not None else None
            for candidate in (own, highest(here, seen | {here})):
                if candidate and (top is None or candidate.priority > top.priority):
                    top = candidate
        return top

    raised = {}
    for path in waiters:
        top = highest(path, {path})
        own = by_path[path].priority
        if top is not None and (own is None or top.priority > own):
            raised[path] = top
    return raised, _heights(waiters)


def _heights(waiters):
    """{resolved path: the length of the longest chain of open issues waiting for it}, for the paths something
    waits for. A blocker's height is above that of each issue waiting for it, so ranking the higher first among
    equal priorities puts a blocker before its waiter. A cycle is cut where it closes."""
    heights = {}

    def height(path, seen):
        if path in heights:
            return heights[path]
        best = 0
        for waiter in waiters.get(path, ()):
            here = waiter.path.resolve()
            if here not in seen:
                best = max(best, 1 + height(here, seen | {here}))
        heights[path] = best
        return best

    for path in waiters:
        height(path, {path})
    return heights


def effective_priority(issue, by_path):
    """The priority the issue ranks by: its own, or the higher one it inherits as a blocker."""
    raised = by_path.raised.get(issue.path.resolve())
    return issue.priority if raised is None else raised.priority


def rank_key(issue, by_path):
    """The sort key of the issue within its section: effective priority, higher first; among equal ones, a blocker
    before the issues waiting for it; then the issue's own tiebreaks."""
    key = issue.sort_key(priority=effective_priority(issue, by_path))
    return (*key[:2], -by_path.heights.get(issue.path.resolve(), 0), *key[2:])


def note_index(tree, notes):
    return NoteIndex(notes, closed_urls(tree.root))


def open_blockers(todo, by_path):
    """The blockers of an issue or todo that are still open: a URL unless the cache read it as closed, a note while
    it is open or missing."""
    result = []
    for blocker in todo.blocked_by:
        if "://" in blocker:
            if blocker not in by_path.closed_urls:
                result.append(blocker)
            continue
        note = by_path.get((todo.path.parent / blocker).resolve())
        if note is None or note.is_open:
            result.append(blocker)
    return result


def unblocked_by(tree, path):
    """Open issues and todos that list the note at path in blocked_by and have no open blocker left, sorted by
    project and title. Call after the note at path is closed."""
    notes = [*tree.issues(), *tree.todos()]
    by_path = note_index(tree, notes)
    target = Path(path).resolve()
    waiting = [
        n
        for n in notes
        if n.is_open and any("://" not in b and (n.path.parent / b).resolve() == target for b in n.blocked_by)
    ]
    return sorted((n for n in waiting if not open_blockers(n, by_path)), key=lambda n: (n.project, n.title))


def _blocker_cell(todo, blockers, by_path, base):
    cells = []
    for blocker in blockers:
        if "://" in blocker:
            tail = blocker.rstrip("/").rsplit("/", 1)[-1]
            cells.append(upstream_label(blocker) if tail.isdigit() else f"[{blocker}]({blocker})")
            continue
        target = (todo.path.parent / blocker).resolve()
        note = by_path.get(target)
        cells.append(f"[{note.title if note else target.stem}]({link(target, base)})")
    return ", ".join(cells)


def _todo_key(todo, by_path):
    return (bool(open_blockers(todo, by_path)), todo.due is None, todo.due or datetime.date.min, todo.title)


def _todos_section(todos, base, by_path, with_projects=False):
    chosen = sorted((c for c in todos if c.is_open), key=lambda c: _todo_key(c, by_path))
    if not chosen:
        return ""
    head = ["#", "ID", "Todo"] + (["Project"] if with_projects else []) + ["Due", "Parent", "Blocked by"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for rank, todo in enumerate(chosen, 1):
        cells = [str(rank), todo.ref, f"[{todo.title}]({link(todo.path, base)})"]
        if with_projects:
            cells.append(todo.project)
        cells += [
            todo.due.isoformat() if todo.due else "",
            _parent_cell(todo, by_path, base),
            _blocker_cell(todo, open_blockers(todo, by_path), by_path, base),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n\n## Todos\n\n" + "\n".join(lines)


def epic_children(epic_path, notes):
    """The notes among notes whose parent is the epic at epic_path."""
    target = Path(epic_path).resolve()
    return [n for n in notes if n.parent and (n.path.parent / n.parent).resolve() == target]


def epic_progress(epic, notes):
    """(done, total) over the issues and todos whose parent is the epic; a closed child counts as done."""
    children = epic_children(epic.path, notes)
    return sum(1 for n in children if not n.is_open), len(children)


def epic_key(epic):
    """Epics rank among themselves: higher priority first; then the earlier due date, then title."""
    p = epic.priority
    return (p is None, -(p or 0), epic.due is None, epic.due or datetime.date.min, epic.title)


def _epics_section(epics, base, notes, with_projects=False):
    chosen = sorted((e for e in epics if e.is_open and not e.is_draft), key=epic_key)
    if not chosen:
        return ""
    head = ["#", "ID", "Epic"] + (["Project"] if with_projects else []) + ["P", "Due", "Done"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for rank, epic in enumerate(chosen, 1):
        cells = [str(rank), epic.ref, f"[{epic.title}]({link(epic.path, base)})"]
        if with_projects:
            cells.append(epic.project)
        done, total = epic_progress(epic, notes)
        cells += [priority_text(epic.priority), epic.due.isoformat() if epic.due else "", f"{done}/{total}"]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n\n## Epics\n\n" + "\n".join(lines)


def draft_key(draft):
    """Drafts are not ranked: by project, then in the order they were written. A draft is an issue or epic."""
    return (draft.project, draft.created or datetime.date.max, draft.id or 0, draft.path.name)


def _drafts_section(drafts, base):
    """`## Drafts (<count>)` and its table, in the order written; first in a project roadmap."""
    chosen = sorted(drafts, key=draft_key)
    lines = ["| # | ID | Draft | Type | Missing | Created |", "|---|---|---|---|---|---|"]
    for rank, draft in enumerate(chosen, 1):
        created = draft.created.isoformat() if draft.created else ""
        cells = [str(rank), draft.ref, f"[{draft.title}]({link(draft.path, base)})", draft.type]
        lines.append("| " + " | ".join([*cells, ", ".join(draft.missing), created]) + " |")
    table = "\n".join(lines) if chosen else "_None._"
    return f"## {SECTION_TITLES[DRAFTS]} ({len(chosen)})\n\n{table}\n\n"


def project_block(tree, project, issues, by_path, todos=(), epics=(), drafts=()):
    base = tree.project_dir(project)
    sections = _drafts_section([e for e in drafts if e.project == project], base) + _sections(
        [i for i in issues if _belongs_to(i, project)], PLANS, base, by_path
    )
    own_epics = [e for e in epics if e.project == project]
    return (
        sections
        + _epics_section(own_epics, base, [*issues, *todos])
        + _todos_section([c for c in todos if c.project == project], base, by_path)
    )


def global_block(tree, issues, by_path, todos=(), epics=(), drafts=()):
    parts = [
        _sections(issues, ["now", "next"], tree.root, by_path, with_projects=True)
        + _epics_section(epics, tree.root, [*issues, *todos], with_projects=True)
        + _todos_section(todos, tree.root, by_path, with_projects=True)
    ]
    rows = ["| Project | Drafts | Now | Next | Backlog | Description |", "|---|---|---|---|---|---|"]
    for name in tree.projects():
        own = [i for i in issues if i.project == name and i.is_open and not i.is_draft]
        counts = [str(sum(1 for e in drafts if e.project == name))]
        counts += [str(sum(1 for i in own if i.plan == plan)) for plan in PLANS]
        description = tree.project_meta(name)["description"]
        rows.append(
            f"| [{name}]({link(tree.project_dir(name) / 'ROADMAP.md', tree.root)}) | "
            + " | ".join(counts)
            + f" | {description} |"
        )
    parts.append("## Projects\n\n" + "\n".join(rows))
    return "\n\n".join(parts)


@dataclass
class Entry:
    issue: object


@dataclass
class EpicGroup:
    epic: object  # Issue, a Path when the epic note is missing, or None for "No epic"
    done: int = 0
    total: int = 0
    entries: list = field(default_factory=list)

    @property
    def title(self):
        if self.epic is None:
            return "No epic"
        return self.epic.stem if isinstance(self.epic, Path) else self.epic.title


@dataclass
class ProjectGroup:
    project: str
    epics: list = field(default_factory=list)


@dataclass
class History:
    since: datetime.date | None
    until: datetime.date | None
    groups: list

    @property
    def issues(self):
        return [e.issue for g in self.groups for sub in g.epics for e in sub.entries]

    def to_json(self, root):
        issues = []
        for g in self.groups:
            for sub in g.epics:
                for e in sub.entries:
                    issues.append({**e.issue.to_json(root), "epic": None if sub.epic is None else sub.title})
        return json.dumps(
            {
                **json_header(root),
                "since": self.since.isoformat() if self.since else None,
                "until": self.until.isoformat() if self.until else None,
                "issues": issues,
            },
            indent=2,
        )


def history(tree, project=None, since=None, until=None, include_wontfix=False, issues=None):
    issues = tree.issues() if issues is None else issues
    by_path = {n.path.resolve(): n for n in [*issues, *tree.epics()]}
    statuses = {"done", "wontfix"} if include_wontfix else {"done"}

    def wanted(issue):
        if issue.status not in statuses or issue.since is None:
            return False
        if (since and issue.since < since) or (until and issue.since > until):
            return False
        return project is None or _belongs_to(issue, project)

    chosen = [i for i in issues if wanted(i)]
    children = {}
    for issue in issues:
        if issue.parent:
            children.setdefault((issue.path.parent / issue.parent).resolve(), []).append(issue)

    groups = []
    names = sorted({i.project for i in chosen}, key=lambda n: (n == SHARED, n))
    for name in names:
        epics = {}
        for issue in (i for i in chosen if i.project == name):
            key = (issue.path.parent / issue.parent).resolve() if issue.parent else None
            if key not in epics:
                kids = children.get(key, [])
                epic = None if key is None else by_path.get(key, key)
                epics[key] = EpicGroup(epic, done=sum(1 for k in kids if k.status == "done"), total=len(kids))
            epics[key].entries.append(Entry(issue))
        ordered = sorted(epics.values(), key=lambda g: (g.epic is None, g.title))
        for group in ordered:
            group.entries.sort(key=lambda e: (e.issue.since, e.issue.title), reverse=True)
        groups.append(ProjectGroup(name, ordered))
    return History(since, until, groups)


def _plural(count, word):
    return f"{count} {word}{'' if count == 1 else 's'}"


def _period(result):
    if result.since and result.until:
        return f"{result.since} to {result.until}."
    if result.since:
        return f"Since {result.since}."
    if result.until:
        return f"Until {result.until}."
    return "All time."


def history_markdown(result, base, title="History", period=None):
    """period: the sentence that opens the summary, in place of the dates of result."""
    issues = result.issues
    done = [i for i in issues if i.status == "done"]
    counts = [_plural(sum(1 for i in done if i.type == t), t) for t in TYPES if any(i.type == t for i in done)]
    summary = f"{len(done)} done: {', '.join(counts)}." if done else "Nothing done."
    wontfix = len(issues) - len(done)
    if wontfix:
        summary += f" {wontfix} won't fix."
    lines = [f"# {title}", "", f"{period or _period(result)} {summary}"]
    for group in result.groups:
        lines += ["", f"## {group.project}"]
        for sub in group.epics:
            if sub.epic is None and len(group.epics) == 1:
                lines.append("")
            else:
                heading = sub.title if sub.epic is None else f"{sub.title} ({sub.done} of {sub.total} done)"
                lines += ["", f"### {heading}", ""]
            for entry in sub.entries:
                issue = entry.issue
                line = f"- {issue.since} [{issue.title}]({link(issue.path, base)})"
                if issue.upstream:
                    line += f" ({upstream_label(issue.upstream)})"
                if issue.status == "wontfix":
                    line += " (won't fix)"
                lines.append(line)
                outcome = rebase_links(issue.outcome, issue.path.parent, base)
                lines += [f"  {text}" if text else "" for text in outcome.splitlines()]
    return "\n".join(lines) + "\n"


@dataclass
class Move:
    """A row of a project roadmap that changed: `new`, a `section:rank`, or how it left (done, wontfix, removed)."""

    project: str
    title: str
    path: Path
    before: str
    after: str

    def format(self):
        return f'{self.project}: "{self.title}" {self.before} -> {self.after}'

    def to_json(self, root):
        path = self.path.relative_to(root) if self.path.is_relative_to(root) else self.path
        return {"project": self.project, "title": self.title, "path": str(path), "from": self.before, "to": self.after}


@dataclass
class Generated:
    changed: list  # files whose content differs from what generate writes
    deleted: list  # expired notes removed by --prune or on_expiry = "delete"
    moves: list = field(default_factory=list)  # Move, for each project roadmap that had a generated block
    numbered: list = field(default_factory=list)  # Numbered, for each note that got an id or a new file name
    renamed: object = None  # Touched: the notes numbering wrote and removed
    linked_from: dict = field(default_factory=dict)  # deleted note: the files that link to it


def _rows(text, folder):
    """{note path: (title, section, rank)} of a roadmap's generated block; None when it has no block."""
    block = generated_block(text)
    if block is None:
        return None
    rows = {}
    for section in MOVE_SECTIONS:
        match = re.search(rf"^## {SECTION_TITLES[section]}(?: \(\d+\))?\n(.*?)(?=^## |\Z)", block, re.M | re.S)
        for line in (match.group(1) if match else "").splitlines():
            row = ROW.match(line)
            if row:
                rows[(folder / row.group(3)).resolve()] = (row.group(2), section, int(row.group(1)))
    return rows


def _increasing(sequence):
    """Indexes of one longest strictly increasing subsequence."""
    tails, links, ends = [], [None] * len(sequence), []
    for i, value in enumerate(sequence):
        lo, hi = 0, len(tails)
        while lo < hi:
            mid = (lo + hi) // 2
            if tails[mid] < value:
                lo = mid + 1
            else:
                hi = mid
        if lo == len(tails):
            tails.append(value)
            ends.append(i)
        else:
            tails[lo], ends[lo] = value, i
        links[i] = ends[lo - 1] if lo else None
    result, i = [], ends[-1] if ends else None
    while i is not None:
        result.append(i)
        i = links[i]
    return set(result)


def _moves(project, old, new, notes):
    """The rows that entered, left, changed section, or changed order against the rows around them. A row pushed
    down by another row's arrival is not a move."""
    moves = []
    for path, (title, section, rank) in new.items():
        if path not in old:
            moves.append(Move(project, title, path, "new", f"{section}:{rank}"))
        elif old[path][1] != section:
            moves.append(Move(project, title, path, f"{old[path][1]}:{old[path][2]}", f"{section}:{rank}"))
    for path, (title, section, rank) in old.items():
        if path not in new:
            note = notes.get(path)
            after = note.status if note is not None and not note.is_open else "removed"
            moves.append(Move(project, title, path, f"{section}:{rank}", after))
    for section in MOVE_SECTIONS:
        kept = sorted(
            (p for p, row in new.items() if row[1] == section and p in old and old[p][1] == section),
            key=lambda p: new[p][2],
        )
        stayed = _increasing([old[p][2] for p in kept])
        for i, path in enumerate(kept):
            if i not in stayed:
                moves.append(
                    Move(project, new[path][0], path, f"{section}:{old[path][2]}", f"{section}:{new[path][2]}")
                )
    order = {s: n for n, s in enumerate(MOVE_SECTIONS)}

    def where(move):
        target = move.after if ":" in move.after else move.before
        section, rank = target.split(":")
        return (order[section], int(rank), move.title)

    return sorted(moves, key=where)


def generate(tree, today, check=False, prune=False):
    """Number the notes that need it, then rewrite every roadmap and HISTORY.md. With prune, or with
    on_expiry = "delete", also delete closed notes past retention_days. With check, write and delete nothing;
    report what would change."""
    from muspel.ops import Touched, number_notes
    from muspel.ops import prune as expired_notes

    renamed = Touched()
    numbered = number_notes(tree, dry_run=check, touched=renamed)
    issues = tree.issues()
    deleted, linked_from = [], {}
    if prune or tree.config.on_expiry == "delete":
        for item in expired_notes(tree, today, dry_run=True):
            deleted.append(item.path)
            linked_from[item.path] = item.linked_from
        issues = [i for i in issues if i.path not in deleted]
    todos = tree.todos()
    epics = tree.epics()
    drafts = tree.drafts(issues=issues, epics=epics)
    by_path = note_index(tree, [*issues, *todos, *epics])
    since = today - datetime.timedelta(days=tree.config.retention_days)
    window = f"Closed in the last {_plural(tree.config.retention_days, 'day')}."  # a date here would change daily

    def current(path):
        return path.read_text() if path.exists() else ""

    outputs = {}
    for name in tree.projects():
        folder = tree.project_dir(name)
        roadmap = folder / "ROADMAP.md"
        outputs[roadmap] = project_roadmap(tree, name, project_block(tree, name, issues, by_path, todos, epics, drafts))
        result = history(tree, project=name, since=since, issues=issues)
        outputs[folder / "HISTORY.md"] = "<!-- Generated by muspel; edit the issue notes, not this file -->\n" + (
            history_markdown(result, folder, title=f"{name} history", period=window)
        )
    roadmap = tree.root / "ROADMAP.md"
    outputs[roadmap] = f"# Roadmap\n\n{BEGIN}\n{global_block(tree, issues, by_path, todos, epics, drafts)}\n{END}\n"

    changed = [path for path, text in outputs.items() if current(path) != text]
    notes = {n.path.resolve(): n for n in [*tree.issues(), *todos]}
    moves = []
    for name in tree.projects():
        roadmap = tree.project_dir(name) / "ROADMAP.md"
        old = _rows(current(roadmap), roadmap.parent) if roadmap.exists() else {}
        if old is not None and not check:  # a note numbering renamed keeps its row
            renames = {n.old: n.new for n in numbered}
            old = {renames.get(path, path): row for path, row in old.items()}
        if old is not None and roadmap in changed:
            moves += _moves(name, old, _rows(outputs[roadmap], roadmap.parent), notes)
    if not check:
        for path in deleted:
            path.unlink()
        for path in changed:
            path.write_text(outputs[path])
    return Generated(changed, deleted, moves, numbered, renamed, linked_from)


def project_roadmap(tree, name, content):
    """A project's ROADMAP.md, generated whole: the project's own text lives in PROJECT.md."""
    description = tree.project_meta(name)["description"].strip().rstrip(".")
    intro = f"{description}. " if description else ""
    return f"# {name} roadmap\n\n{intro}See [{PROJECT_FILE}]({PROJECT_FILE}).\n\n{BEGIN}\n{content}\n{END}\n"


def roadmap_rows(tree, project, plan):
    """Note paths of a roadmap section, in rank order, as last generated. project None is the global roadmap."""
    roadmap = tree.root / "ROADMAP.md" if project is None else tree.project_dir(project) / "ROADMAP.md"
    text = generated_block(roadmap.read_text()) if roadmap.is_file() else None
    if text is None:
        raise MuspelError(f"{roadmap.relative_to(tree.root)} is not generated yet; run `muspel forge`")
    match = re.search(rf"^## {SECTION_TITLES[plan]}(?: \(\d+\))?\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    rows = [ROW.match(line) for line in (match.group(1) if match else "").splitlines()]
    return [(roadmap.parent / r.group(3)).resolve() for r in rows if r]


def resolve_ref(tree, ref):
    """`<project>:<now|next|backlog|epics|todos>:<n>` or `<now|next|epics|todos>:<n>`, read from the roadmap as
    last generated."""
    parts = ref.split(":")
    if len(parts) == 3:
        project, plan, rank = parts
        tree.require_project(project)
        plans = [DRAFTS, *PLANS, EPICS, TODOS]
    elif len(parts) == 2:
        project = None
        plan, rank = parts
        plans = ["now", "next", EPICS, TODOS]
    else:
        raise MuspelError(
            f"reference '{ref}' must be <project>:<now|next|backlog|epics|todos>:<n> or <now|next|epics|todos>:<n>"
        )
    if plan not in plans or not rank.isdigit():
        raise MuspelError(f"reference '{ref}': section must be one of {plans} and the rank a number")
    rows = roadmap_rows(tree, project, plan)
    if not 1 <= int(rank) <= len(rows):
        raise MuspelError(f"reference '{ref}': {SECTION_TITLES[plan]} has {len(rows)} rows")
    return rows[int(rank) - 1]
