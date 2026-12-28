"""Boundaries and participants: what a realm declares about who provides and who consumes what.

A boundary is a file in `projects/shared/boundaries/`. A participant is a repo, a project, a shared participant
(`projects/shared/participants/<name>.md`) or a project's own participant
(`projects/<project>/participants/<name>.md`, named `<project>:<name>`). A project participant extends the shared
participant of the same name, when there is one.
"""

from dataclasses import dataclass, field
from pathlib import Path

from muspel.model import SHARED, unknown_key
from muspel.repo import canonical_id
from muspel.tree import parse_repos

CLASSES = ("code", "protocol", "service", "ui", "data")
BOUNDARY_KEYS = ("class", "providers", "consumers", "spec")
PARTICIPANT_KEYS = ("repos",)
SIDES = (("providers", "provider"), ("consumers", "consumer"))


@dataclass
class Boundary:
    name: str
    path: Path
    cls: str | None
    providers: list = field(default_factory=list)
    consumers: list = field(default_factory=list)
    problems: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


@dataclass
class Participant:
    id: str  # `name` when shared, `<project>:<name>` when a project's own
    name: str
    project: str | None  # None when shared
    path: Path
    repos: list = field(default_factory=list)
    problems: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


@dataclass
class Graph:
    boundaries: list
    participants: dict  # id -> Participant
    projects: list
    repos: dict  # repo URL -> the project or participant id it is listed in; None for a repo only `uses` names
    misplaced: list  # boundary files outside projects/shared
    uses: dict = field(default_factory=dict)  # project -> the repo URLs under its `uses`
    claimed: list = field(default_factory=list)  # (participant file, repo URL, owner id): a repo listed twice


def _files(folder):
    return sorted(folder.glob("*.md")) if folder.is_dir() else []


def _side(meta, key, problems):
    value = meta.get(key)
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        problems.append(f"{key} '{value}' must be a list, like [api]")
        return []
    return [str(item) for item in value]


def _boundary(tree, path):
    meta, _, _ = tree._parse(path)
    meta = dict(meta or {})
    problems = [meta.pop("__error__")] if "__error__" in meta else []
    warnings = [unknown_key(k, BOUNDARY_KEYS) for k in meta if k not in BOUNDARY_KEYS]
    cls = meta.get("class")
    if cls in (None, ""):
        problems.append(f"no class; give one of {', '.join(CLASSES)}")
    elif cls not in CLASSES:
        problems.append(f'class "{cls}" is not one of {", ".join(CLASSES)}')
    providers = _side(meta, "providers", problems)
    consumers = _side(meta, "consumers", problems)
    return Boundary(path.stem, path, cls, providers, consumers, problems, warnings)


def _participant(tree, path, project):
    meta, _, _ = tree._parse(path)
    meta = dict(meta or {})
    problems = [meta.pop("__error__")] if "__error__" in meta else []
    keys = PARTICIPANT_KEYS if project else ()
    warnings = [unknown_key(k, keys) for k in meta if k not in keys]
    repos = []
    if project:
        repos, repo_problems, repo_warnings = parse_repos(meta.get("repos"))
        problems += repo_problems
        warnings += repo_warnings
    pid = f"{project}:{path.stem}" if project else path.stem
    return Participant(pid, path.stem, project, path, repos, problems, warnings)


def load(tree):
    """The realm's graph declarations, read from the project folders."""
    projects = [p for p in tree.projects() if p != SHARED]
    repos, uses = {}, {}
    for project in projects:
        meta = tree.project_meta(project)
        for url in meta["repos"]:
            repos.setdefault(url, project)
        uses[project] = meta["uses"]
    participants, claimed = {}, []
    for project in tree.projects():
        own = None if project == SHARED else project
        for path in _files(tree.project_dir(project) / "participants"):
            participant = _participant(tree, path, own)
            participants[participant.id] = participant
            for url in participant.repos:
                if url in repos:
                    claimed.append((participant.path, url, repos[url]))
                repos.setdefault(url, participant.id)
    for urls in uses.values():
        for url in urls:
            repos.setdefault(url, None)
    shared = tree.project_dir(SHARED) / "boundaries"
    boundaries = [_boundary(tree, path) for path in _files(shared)]
    misplaced = [p for name in projects for p in _files(tree.project_dir(name) / "boundaries")]
    return Graph(boundaries, participants, projects, repos, misplaced, uses, claimed)


def resolve(name, graph):
    """(id, problem) of a name in a boundary: a project, a shared participant, a `<project>:<name>`, a repo URL or
    a repo's short name, the last part of its URL. A project or participant comes before a short repo name, so the
    project `api` is not taken for its repo `github.com/acme/api`."""
    if ":" in name:
        return (name, None) if name in graph.participants else (None, "unknown")
    if "/" in name:
        url = canonical_id(name)
        return (url, None) if url in graph.repos else (None, "unknown")
    if name in graph.projects or name in graph.participants:
        return name, None
    matches = sorted(url for url in graph.repos if url.rsplit("/", 1)[-1] == name)
    if len(matches) == 1:
        return matches[0], None
    if matches:
        return None, f'repo "{name}" matches {" and ".join(matches)}; use the URL'
    return None, "unknown"


def _sibling_gaps(boundary, graph):
    """W3: a boundary provided by projects P and Q and consumed by `P:x` but not by `Q:x`."""
    providers = sorted({p for p in boundary.providers if p in graph.projects})
    consumers = set(boundary.consumers)
    gaps = []
    for consumer in sorted(consumers):
        project, sep, name = consumer.partition(":")
        if not sep or project not in providers:
            continue
        missing = [q for q in providers if q != project and f"{q}:{name}" not in consumers]
        for other in missing:
            gaps.append(f"{' and '.join(providers)} provide it; {consumer} consumes it, {other}:{name} does not")
    return gaps


def findings(graph):
    """(path, level, message) for every problem in the declarations."""
    found = []
    named = set()
    for boundary in graph.boundaries:
        found += [(boundary.path, "error", p) for p in boundary.problems]
        found += [(boundary.path, "warning", w) for w in boundary.warnings]
        for key, word in SIDES:
            for name in getattr(boundary, key):
                pid, problem = resolve(name, graph)
                if problem == "unknown":
                    found.append((boundary.path, "error", f'{word} "{name}" is not a repo, project or participant'))
                elif problem:
                    found.append((boundary.path, "error", problem))
                else:
                    named.add(pid)
        for key, _ in SIDES:
            if not getattr(boundary, key):
                found.append((boundary.path, "warning", f"no {key}"))
        found += [(boundary.path, "warning", gap) for gap in _sibling_gaps(boundary, graph)]
    extended = {p.name for p in graph.participants.values() if p.project and p.id in named}
    for participant in graph.participants.values():
        found += [(participant.path, "error", p) for p in participant.problems]
        found += [(participant.path, "warning", w) for w in participant.warnings]
        if participant.project is None and participant.name in graph.projects:
            found.append((participant.path, "error", f'"{participant.name}" is also a project'))
        elif participant.id not in named and participant.id not in extended:
            found.append((participant.path, "warning", "on no boundary"))
    found += [
        (path, "warning", f"repo {url} is also listed by {owner}, which owns it in the graph")
        for path, url, owner in graph.claimed
    ]
    found += [
        (path, "warning", f"boundaries live in projects/{SHARED}/boundaries/; this file is not read")
        for path in graph.misplaced
    ]
    return found
