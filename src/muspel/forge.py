"""What `muspel forge` does: write every roadmap and HISTORY.md from the notes, report the rank moves since the
last run, with prune delete the closed notes past their retention period, and with fetch read the state of the
upstream links into the cache."""

import datetime
import re
from dataclasses import dataclass, field
from pathlib import Path

from muspel import files, links, upstream
from muspel.model import PLANS
from muspel.note.move import GENERATED, evidence_folders, inside
from muspel.render import (
    ROW,
    SECTION_TITLES,
    generated_block,
    global_block,
    history,
    history_markdown,
    note_index,
    open_blockers,
    plural,
    project_block,
    project_roadmap,
)
from muspel.tree import BEGIN, END

MOVE_SECTIONS = ["drafts", *PLANS]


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
    linked_from: dict = field(default_factory=dict)  # deleted note: the files that link to it
    evidence: dict = field(default_factory=dict)  # deleted note: its evidence folders, deleted with it

    @property
    def stale(self):
        """Every file forge writes or deletes, or with check would: nothing when the realm is up to date."""
        return list(dict.fromkeys([*self.changed, *self.deleted]))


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
    """Rewrite every roadmap and HISTORY.md. With prune, or with on_expiry = "delete", also delete closed notes
    past retention_days. With check, write and delete nothing; report what would change."""
    issues = tree.issues()
    deleted, linked_from, evidence = [], {}, {}
    if prune or tree.config.on_expiry == "delete":
        for item in expired_notes(tree, today):
            deleted.append(item.path)
            linked_from[item.path] = item.linked_from
            evidence[item.path] = item.folders
        issues = [i for i in issues if i.path not in deleted]
    epics = tree.epics()
    drafts = tree.drafts(issues=issues, epics=epics)
    by_path = note_index(tree, [*issues, *epics])
    since = today - datetime.timedelta(days=tree.config.retention_days)
    window = f"Closed in the last {plural(tree.config.retention_days, 'day')}."  # a date here would change daily

    def current(path):
        return path.read_text(encoding="utf-8") if path.exists() else ""

    outputs = {}
    for name in tree.projects():
        folder = tree.project_dir(name)
        roadmap = folder / "ROADMAP.md"
        outputs[roadmap] = project_roadmap(tree, name, project_block(tree, name, issues, by_path, epics, drafts))
        result = history(tree, project=name, since=since, issues=issues)
        outputs[folder / "HISTORY.md"] = "<!-- Generated by muspel; edit the issue notes, not this file -->\n" + (
            history_markdown(result, folder, tree.root, title=f"{name} history", period=window)
        )
    roadmap = tree.root / "ROADMAP.md"
    outputs[roadmap] = f"# Roadmap\n\n{BEGIN}\n{global_block(tree, issues, by_path, epics, drafts)}\n{END}\n"

    changed = [path for path, text in outputs.items() if current(path) != text]
    notes = {n.path.resolve(): n for n in tree.issues()}
    moves = []
    for name in tree.projects():
        roadmap = tree.project_dir(name) / "ROADMAP.md"
        old = _rows(current(roadmap), roadmap.parent) if roadmap.exists() else {}
        if old is not None and roadmap in changed:
            moves += _moves(name, old, _rows(outputs[roadmap], roadmap.parent), notes)
    if not check:
        for path in deleted:
            files.remove(path)
            for folder in evidence[path]:
                files.remove(folder)
        for path in changed:
            files.write_text(path, outputs[path])
    return Generated(changed, deleted, moves, linked_from, evidence)


@dataclass
class Pruned:
    path: Path
    linked_from: list = field(default_factory=list)
    folders: list = field(default_factory=list)  # the note's evidence folders, deleted with it


def expired_notes(tree, today):
    """The closed notes past retention_days, each with its evidence folders and the files that link to it."""
    expired = [i.path for i in tree.issues() if i.expired(today, tree.config.retention_days)]
    if not expired:
        return []
    notes = {i.path.resolve(): i for i in tree.issues() if i.path in expired}
    targets = {p.resolve(): Pruned(p) for p in expired}
    for path, item in targets.items():
        item.folders = evidence_folders(tree, notes[path]) if path in notes else []
    for md in links.markdown_files(tree.root, skip=GENERATED):
        if md.resolve() in targets:
            continue
        for _, resolved in links.targets(md.read_text(encoding="utf-8"), md.parent, tree.root):
            for path, item in targets.items():
                owned = [path, *item.folders]
                if inside(md, item.folders) or not any(resolved == o or resolved.is_relative_to(o) for o in owned):
                    continue
                if md not in item.linked_from:
                    item.linked_from.append(md)
    return list(targets.values())


@dataclass
class Fetched:
    read: int = 0
    changed: list = field(default_factory=list)  # (url, new state)
    unknown: dict = field(default_factory=dict)  # url -> reason
    unblocked: list = field(default_factory=list)  # notes
    closed_upstream: list = field(default_factory=list)  # open issues whose upstream links are all closed
    states: dict = field(default_factory=dict)  # url -> state, for every link read

    def to_json(self):
        return {
            "read": self.read,
            "states": self.states,
            "changed": [{"url": url, "state": state} for url, state in self.changed],
            "unknown": self.unknown,
            "unblocked": [n.ref for n in self.unblocked],
            "closed_upstream": [n.ref for n in self.closed_upstream],
        }


def fetch_upstream(tree, today):
    """Read the state of every URL that open notes link to (blocked_by, upstream) into the realm's cache, and report
    what changed. Upstream is only read, and no note changes: a closed blocker stays in blocked_by as history."""
    notes = [n for n in tree.issues() if n.is_open]
    urls = [b for n in notes for b in n.blocked_by if "://" in b]
    urls += [url for n in notes for url in n.upstream]
    cache = upstream.read_cache(tree.root)
    before = note_index(tree, notes)
    fetched = upstream.fetch_states(urls)
    result = Fetched(read=len(fetched.states), unknown=fetched.unknown, states=dict(fetched.states))
    for url, state in fetched.states.items():
        if cache.get(url, {}).get("state", upstream.OPEN) != state:
            result.changed.append((url, state))
        cache[url] = {"state": state, "checked": today.isoformat()}
    linked = set(urls)
    cache = {url: entry for url, entry in cache.items() if url in linked}
    if urls or upstream.read_cache(tree.root):
        upstream.write_cache(tree.root, cache)
    after = note_index(tree, notes)
    result.unblocked = [n for n in notes if open_blockers(n, before) and not open_blockers(n, after)]
    result.closed_upstream = [n for n in notes if n.upstream and set(n.upstream) <= after.closed_urls]
    return result
