"""Walk the graph of boundaries and participants: what a change reaches, and what a participant relies on.

Edges come from the boundary files (each provider to each consumer) and from each project's `uses` (the used repo
to the project, a `code` edge named after the repo). A part hop goes from a repo to the project or participant
whose `repos` list it. `consumers` walks provider to consumer and part to whole; `providers` walks the other way.
A change goes on through `code` edges and part hops and stops after the first edge of another class.
"""

from dataclasses import dataclass

from muspel.boundaries import findings, load, resolve
from muspel.tree import MuspelError

CONSUMERS, PROVIDERS = "consumers", "providers"


@dataclass(frozen=True)
class Hop:
    kind: str  # "edge" or "part"
    source_id: str  # provider, or the part
    target_id: str  # consumer, or the whole
    boundary: str | None = None
    cls: str | None = None
    origin: str | None = None  # "boundary" or "uses"

    def ends(self, direction):
        """(from, to) of the hop in the walk's direction."""
        if direction == CONSUMERS:
            return self.source_id, self.target_id
        return self.target_id, self.source_id

    def key(self):
        return self.boundary if self.kind == "edge" else ""

    def to_json(self):
        if self.kind == "part":
            return {"hop": "part", "part": self.source_id, "whole": self.target_id}
        return {
            "hop": "edge",
            "boundary": self.boundary,
            "class": self.cls,
            "provider": self.source_id,
            "consumer": self.target_id,
            "source": self.origin,
        }


def short_name(url):
    return url.rsplit("/", 1)[-1]


def hops(graph):
    """Every hop the realm declares; a name that does not resolve is left out, as `forge --check` reports it."""
    found = []
    for boundary in graph.boundaries:
        providers = [pid for pid, _ in (resolve(n, graph) for n in boundary.providers) if pid]
        consumers = [pid for pid, _ in (resolve(n, graph) for n in boundary.consumers) if pid]
        for provider in providers:
            for consumer in consumers:
                found.append(Hop("edge", provider, consumer, boundary.name, boundary.cls, "boundary"))
    for project, urls in graph.uses.items():
        for url in urls:
            found.append(Hop("edge", url, project, short_name(url), "code", "uses"))
    for url, owner in graph.repos.items():
        if owner is not None:
            found.append(Hop("part", url, owner))
    return found


@dataclass
class Walk:
    start: list
    direction: str
    depth_limit: int | None
    reached: list  # (participant, depth, paths, also_via): paths lists of Hop, also_via (from, boundary) pairs


def carries(hop):
    """A part hop or a `code` edge: the far side builds in what changed, so the change goes on from there."""
    return hop.kind == "part" or hop.cls == "code"


def may_take(hop, crossed, direction):
    """Whether a path that has `crossed` its one boundary of another class than `code` may take the hop. Read in
    the change's direction, a path is code edges and part hops, then at most one other boundary, then part hops: a
    change stops at the participants that rely on it. `providers` walks the same paths from the other end."""
    if not crossed:
        return True
    return hop.kind == "part" or (direction == PROVIDERS and carries(hop))


def crosses(hop, crossed, direction):
    if direction == CONSUMERS:
        return crossed or not carries(hop)
    return crossed or hop.kind == "edge"


def walk(graph, start, direction, depth_limit=None, boundary=None):
    """Breadth-first from start, along the paths `may_take` allows. Each reached participant gets the shortest path
    through each boundary it is reached by, and the other participants a hop into it comes from. Among paths of one
    length, the one from the first participant by id is shown. From a boundary, the first step follows only its
    edges."""
    out = {}
    for hop in hops(graph):
        source, _ = hop.ends(direction)
        out.setdefault(source, []).append(hop)
    start = list(dict.fromkeys(start))
    # A state is (participant, crossed): a participant reached past the end of one path may be walked on from
    # another that has not crossed yet.
    paths = {(s, False): [] for s in start}
    nodes = {(s, False): {s} for s in start}
    order, frontier, depth = list(paths), list(paths), 0

    def steps(state):
        node, crossed = state
        first = node in start and boundary is not None
        return [
            h
            for h in out.get(node, [])
            if may_take(h, crossed, direction) and (not first or (h.kind == "edge" and h.boundary == boundary))
        ]

    while frontier and (depth_limit is None or depth < depth_limit):
        following = []
        for state in frontier:
            for hop in steps(state):
                _, target = hop.ends(direction)
                after = (target, crosses(hop, state[1], direction))
                if target not in start and after not in paths and target not in nodes[state]:
                    paths[after] = paths[state] + [hop]
                    nodes[after] = nodes[state] | {target}
                    following.append(after)
                    order.append(after)
        frontier, depth = following, depth + 1
    reached = []
    for target in dict.fromkeys(node for node, _ in order[len(start) :]):
        ways, into = {}, []
        for state in order:
            if len(paths[state]) >= (depth_limit or float("inf")) or target in nodes[state]:
                continue
            for hop in steps(state):
                if hop.ends(direction)[1] != target:
                    continue
                node = state[0]
                into.append((node, hop))
                rank = (len(paths[state]) + 1, node)
                if hop.key() not in ways or rank < ways[hop.key()][0]:
                    ways[hop.key()] = (rank, node, paths[state] + [hop])
        shown = [ways[key][2] for key in sorted(ways)]
        chosen = {(ways[key][1], key) for key in ways}
        also = sorted({(node, hop.key()) for node, hop in into} - chosen, key=lambda pair: (pair[1], pair[0]))
        depth = min(len(paths[state]) for state in paths if state[0] == target)
        reached.append((target, depth, shown, also))
    reached.sort(key=lambda row: (row[1], row[0]))
    return Walk(start, direction, depth_limit, reached)


def start_of(tree, graph, name=None, boundary=None, direction=CONSUMERS):
    """(start ids, boundary name or None) for a walk from a participant or a boundary. `consumers` of a project starts
    at the project and its repos: a change in a project is a change in one of them."""
    if boundary is not None:
        match = [b for b in graph.boundaries if b.name == boundary]
        if not match:
            raise MuspelError(f'no boundary "{boundary}"')
        side = match[0].providers if direction == CONSUMERS else match[0].consumers
        return [pid for pid, _ in (resolve(n, graph) for n in side) if pid], boundary
    pid, problem = resolve(name, graph)
    if problem == "unknown":
        raise MuspelError(f'"{name}" is not a repo, project or participant')
    if problem:
        raise MuspelError(problem)
    if pid in graph.projects and direction == CONSUMERS:
        return [pid, *(url for url, owner in graph.repos.items() if owner == pid)], None
    return [pid], None


def describe(pid, graph, root):
    if "/" in pid:
        return {"kind": "repo", "name": short_name(pid), "project": graph.repos.get(pid)}
    if pid in graph.projects:
        return {"kind": "project", "repos": [url for url, owner in graph.repos.items() if owner == pid]}
    participant = graph.participants[pid]
    shared = graph.participants.get(participant.name) if participant.project else None
    return {
        "kind": "declared",
        "project": participant.project,
        "file": str(participant.path.relative_to(root)),
        "extends": str(shared.path.relative_to(root)) if shared else None,
        "repos": participant.repos,
    }


def walk_json(tree, graph, result, start_json):
    root = tree.root
    ids = list(result.start)
    for target, _, shown, _ in result.reached:
        ids.append(target)
        ids += [i for path in shown for hop in path for i in (hop.source_id, hop.target_id)]
    on_walk = {hop.boundary for _, _, shown, _ in result.reached for path in shown for hop in path if hop.boundary}
    if "boundary" in start_json:
        on_walk.add(start_json["boundary"])
    files = {str(b.path.relative_to(root)) for b in graph.boundaries if b.name in on_walk}
    warnings = [
        {"path": str(path.relative_to(root)), "message": message}
        for path, level, message in findings(graph)
        if level == "warning" and str(path.relative_to(root)) in files
    ]
    return {
        "start": start_json,
        "direction": result.direction,
        "depth_limit": result.depth_limit,
        "participants": {pid: describe(pid, graph, root) for pid in dict.fromkeys(ids)},
        "reached": [
            {
                "participant": target,
                "depth": depth,
                "also_via": [{"participant": node, "boundary": key or None} for node, key in also],
                "paths": [[hop.to_json() for hop in path] for path in shown],
            }
            for target, depth, shown, also in result.reached
        ],
        "warnings": warnings,
    }


def run(tree, name, boundary, direction, depth_limit):
    """The `--json` document of a walk."""
    if depth_limit is not None and depth_limit < 1:
        raise MuspelError("--depth must be at least 1")
    graph = load(tree)
    start, first = start_of(tree, graph, name, boundary, direction)
    result = walk(graph, start, direction, depth_limit, first)
    start_json = {"boundary": boundary} if boundary is not None else {"participant": name}
    return walk_json(tree, graph, result, start_json)


def display(pid, participants):
    """A participant's name in a table: a repo by its short name when no other participant in the document has that
    name, so the repo `github.com/acme/web` of the project `web` shows by its URL."""
    if "/" not in pid:
        return pid
    name = short_name(pid)
    same = [p for p, d in participants.items() if p == name or (d["kind"] == "repo" and d["name"] == name)]
    return name if len(same) == 1 else pid


def path_text(path, direction, participants):
    first = path[0]
    if direction == CONSUMERS:
        start = first["provider"] if first["hop"] == "edge" else first["part"]
    else:
        start = first["consumer"] if first["hop"] == "edge" else first["whole"]
    text = display(start, participants)
    for hop in path:
        if hop["hop"] == "part":
            if direction == CONSUMERS:
                text += f" ⊂ {display(hop['whole'], participants)}"
            else:
                text += f" ⊃ {display(hop['part'], participants)}"
        elif direction == CONSUMERS:
            text += f" ─{hop['boundary']}→ {display(hop['consumer'], participants)}"
        else:
            text += f" ←{hop['boundary']}─ {display(hop['provider'], participants)}"
    return text


def table_rows(doc):
    """One row per path, its DEPTH the number of hops in the path, sorted by depth then participant."""
    participants = doc["participants"]
    rows = []
    for row in doc["reached"]:
        for path in row["paths"]:
            last = path[-1]
            key = last.get("boundary")
            more = sum(1 for way in row["also_via"] if way["boundary"] == key)
            text = path_text(path, doc["direction"], participants) + (f" (+{more})" if more else "")
            rows.append(
                [
                    len(path),
                    display(row["participant"], participants),
                    last["class"] if last["hop"] == "edge" else "part",
                    text,
                ]
            )
    return sorted(rows, key=lambda row: (row[0], row[1]))


def direct_consumers(tree, project=None, repo=None):
    """[(boundary, class, [consumer names])] for the boundaries a project, or else a repo, provides: one hop from
    it, part hops left out. Empty when it provides none."""
    graph = load(tree)
    if project in graph.projects:
        start = [project, *(url for url, owner in graph.repos.items() if owner == project)]
    elif repo in graph.repos:
        start = [repo]
    else:
        return []
    doc = walk_json(tree, graph, walk(graph, start, CONSUMERS, 1), {"participant": project or repo})
    found = {}
    for row in doc["reached"]:
        for path in row["paths"]:
            hop = path[-1]
            if hop["hop"] == "edge":
                found.setdefault((hop["boundary"], hop["class"]), set()).add(
                    display(row["participant"], doc["participants"])
                )
    return [(boundary, cls, sorted(names)) for (boundary, cls), names in sorted(found.items())]
