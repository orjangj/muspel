"""Generate roadmaps and history from the issue notes, and resolve references to their rows."""

import datetime
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from muspel import links
from muspel.model import PLANS, SHARED, TYPES, Issue
from muspel.tree import BEGIN, END, PROJECT_FILE
from muspel.upstream import closed_urls

JSON_VERSION = 1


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
}
EPICS = "epics"
DRAFTS = "drafts"
# A roadmap row: rank, the `<project>:<id>` cell, then the link.
ROW = re.compile(r"^\| (\d+) \| [a-z0-9][a-z0-9_-]*:\d+ \| \[([^\]]*)\]\(([^)]+)\)")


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


def upstream_label(urls):
    """A short link to a note's first upstream issue, and how many more it has: `#12 +2`. A number shows as `#12`
    (GitHub, Bitbucket), anything else as the URL's last part (`API-18`)."""
    if not urls:
        return ""
    url = urls[0]
    tail = url.rstrip("/").rsplit("/", 1)[-1]
    label = f"[#{tail}]({url})" if tail.isdigit() else f"[{tail}]({url})"
    return label + (f" +{len(urls) - 1}" if len(urls) > 1 else "")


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
    target = issue.link_target(issue.parent)
    if target is None:
        return issue.parent
    parent = by_path.get(target)
    return f"[{parent.title if parent else target.stem}]({links.relative(target, base)})"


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
        cells = [str(rank), issue.ref, f"[{issue.title}]({links.relative(issue.path, base)})"]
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
            target = waiter.link_target(blocker)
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


def open_blockers(note, by_path):
    """The blockers of an issue that are still open: a URL unless the cache read it as closed, a note while
    it is open or missing."""
    result = []
    for blocker in note.blocked_by:
        if "://" in blocker:
            if blocker not in by_path.closed_urls:
                result.append(blocker)
            continue
        found = by_path.get(note.link_target(blocker))
        if found is None or found.is_open:
            result.append(blocker)
    return result


def unblocked_by(tree, path):
    """Open issues that list the note at path in blocked_by and have no open blocker left, sorted by
    project and title. Call after the note at path is closed."""
    notes = tree.issues()
    by_path = note_index(tree, notes)
    target = Path(path).resolve()
    waiting = [n for n in notes if n.is_open and any(n.link_target(b) == target for b in n.blocked_by)]
    return sorted((n for n in waiting if not open_blockers(n, by_path)), key=lambda n: (n.project, n.title))


def _blocker_cell(note, blockers, by_path, base):
    cells = []
    for blocker in blockers:
        if "://" in blocker:
            tail = blocker.rstrip("/").rsplit("/", 1)[-1]
            cells.append(upstream_label([blocker]) if tail.isdigit() else f"[{blocker}]({blocker})")
            continue
        target = note.link_target(blocker)
        if target is None:
            cells.append(blocker)
            continue
        found = by_path.get(target)
        cells.append(f"[{found.title if found else target.stem}]({links.relative(target, base)})")
    return ", ".join(cells)


def epic_children(epic_path, notes):
    """The notes among notes whose parent is the epic at epic_path."""
    target = Path(epic_path).resolve()
    return [n for n in notes if n.parent and n.link_target(n.parent) == target]


def epic_progress(epic, notes):
    """(done, total) over the issues whose parent is the epic; a closed child counts as done."""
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
        cells = [str(rank), epic.ref, f"[{epic.title}]({links.relative(epic.path, base)})"]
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
        cells = [str(rank), draft.ref, f"[{draft.title}]({links.relative(draft.path, base)})", draft.type]
        lines.append("| " + " | ".join([*cells, ", ".join(draft.missing), created]) + " |")
    table = "\n".join(lines) if chosen else "_None._"
    return f"## {SECTION_TITLES[DRAFTS]} ({len(chosen)})\n\n{table}\n\n"


def project_block(tree, project, issues, by_path, epics=(), drafts=()):
    base = tree.project_dir(project)
    sections = _drafts_section([e for e in drafts if e.project == project], base) + _sections(
        [i for i in issues if _belongs_to(i, project)], PLANS, base, by_path
    )
    own_epics = [e for e in epics if e.project == project]
    return sections + _epics_section(own_epics, base, issues)


def global_block(tree, issues, by_path, epics=(), drafts=()):
    parts = [
        _sections(issues, ["now", "next"], tree.root, by_path, with_projects=True)
        + _epics_section(epics, tree.root, issues, with_projects=True)
    ]
    rows = ["| Project | Drafts | Now | Next | Backlog | Description |", "|---|---|---|---|---|---|"]
    for name in tree.projects():
        own = [i for i in issues if i.project == name and i.is_open and not i.is_draft]
        counts = [str(sum(1 for e in drafts if e.project == name))]
        counts += [str(sum(1 for i in own if i.plan == plan)) for plan in PLANS]
        description = tree.project_meta(name)["description"]
        rows.append(
            f"| [{name}]({links.relative(tree.project_dir(name) / 'ROADMAP.md', tree.root)}) | "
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
            children.setdefault(issue.link_target(issue.parent), []).append(issue)

    groups = []
    names = sorted({i.project for i in chosen}, key=lambda n: (n == SHARED, n))
    for name in names:
        epics = {}
        for issue in (i for i in chosen if i.project == name):
            key = issue.link_target(issue.parent) if issue.parent else None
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


def plural(count, word):
    return f"{count} {word}{'' if count == 1 else 's'}"


def _period(result):
    if result.since and result.until:
        return f"{result.since} to {result.until}."
    if result.since:
        return f"Since {result.since}."
    if result.until:
        return f"Until {result.until}."
    return "All time."


def history_markdown(result, base, root, title="History", period=None):
    """root: the realm, the only links of an outcome rewritten for base; period: the sentence that opens the
    summary, in place of the dates of result."""
    issues = result.issues
    done = [i for i in issues if i.status == "done"]
    counts = [plural(sum(1 for i in done if i.type == t), t) for t in TYPES if any(i.type == t for i in done)]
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
                line = f"- {issue.since} [{issue.title}]({links.relative(issue.path, base)})"
                if issue.upstream:
                    line += f" ({upstream_label(issue.upstream)})"
                if issue.status == "wontfix":
                    line += " (won't fix)"
                lines.append(line)
                outcome = links.rewrite(issue.outcome, issue.path.parent, root, lambda p, label: (p, label), base=base)
                lines += [f"  {text}" if text else "" for text in outcome.splitlines()]
    return "\n".join(lines) + "\n"


def project_roadmap(tree, name, content):
    """A project's ROADMAP.md, generated whole: the project's own text lives in PROJECT.md."""
    description = tree.project_meta(name)["description"].strip().rstrip(".")
    intro = f"{description}. " if description else ""
    return f"# {name} roadmap\n\n{intro}See [{PROJECT_FILE}]({PROJECT_FILE}).\n\n{BEGIN}\n{content}\n{END}\n"
