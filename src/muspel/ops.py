"""Commands that change the tree: new issues, repo links, pruning; and the JSON list."""

import datetime
import json
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

from muspel import upstream
from muspel.model import (
    BLOCKED,
    DRAFT,
    EPIC,
    FIELDS,
    PLANS,
    RANKED_TYPES,
    SHARED,
    TYPES,
    Epic,
    Issue,
    Todo,
    dump_frontmatter,
    is_one_line,
    json_value,
    new_meta,
    parse_date,
    parse_note,
    split_frontmatter,
)
from muspel.render import (
    draft_key,
    epic_children,
    epic_key,
    epic_progress,
    json_header,
    note_index,
    open_blockers,
    rank_key,
    rebase_links,
    resolve_ref,
)
from muspel.repo import checkout_remote, checkout_repo, checkout_top, remote_id
from muspel.scoring import DERIVED
from muspel.tree import (
    PROJECT_FILE,
    MuspelError,
    file_target,
    find_path_link,
    project_frontmatter,
    read_user_config,
    remove_path_link,
    set_path_link,
)

BUILTIN_TEMPLATES = {
    "bug": ["Symptom", "Trigger", "Mechanism", "Fix direction", "Scope", "Open questions", "Verification"],
    "feature": ["Problem", "Proposal", "Scope", "Open questions", "Done when"],
    "task": ["Goal", "Steps", "Done when"],
}
SUBTYPE_TO_TYPE = {sub: kind for kind in RANKED_TYPES for sub in TYPES[kind].subtypes}


def _write_project_meta(tree, project, meta):
    path = tree.project_dir(project) / PROJECT_FILE
    _, rest = split_frontmatter(path.read_text())
    front = project_frontmatter(
        meta["description"], meta["repos"], meta["trackers"], meta.get("uses", ()), meta.get("next_id")
    )
    path.write_text(front + rest)


def edit_project(tree, project, description):
    """Replace a project's description; its repos, trackers and the roadmap text stay."""
    tree.require_project(project)
    if not description.strip():
        raise MuspelError("the description must not be empty")
    meta = tree.project_meta(project)
    _write_project_meta(tree, project, {**meta, "description": description.strip()})


@dataclass
class LinkPlan:
    """What linking a folder would write: a repo name in the tree, or a path link on this machine."""

    repo: str = None
    folder: Path = None
    top: Path = None


def plan_link(tree, project, target, config_home=None):
    """Check a link without writing anything; raises MuspelError for a link that cannot be made."""
    target = Path(target).expanduser().resolve()
    if not target.is_dir():
        raise MuspelError(f"{target} is not a folder")
    top = checkout_top(target)
    url = checkout_remote(top) if top else None
    if url is None:
        if config_home is None:
            raise MuspelError(f"{target} has no remote; a link by path needs the user config")
        folder = top or target
        current = read_user_config(config_home).links.get(folder)
        if current and current != (tree.root, project):
            raise MuspelError(f"{folder} is already linked to project '{current[1]}' in {current[0]}")
        return LinkPlan(folder=folder)
    repo = remote_id(url)
    if repo is None:
        raise MuspelError(f"remote '{url}' of {top} is a local path, not a repository host")
    for other in tree.projects():
        if other != project and repo in tree.project_meta(other)["repos"]:
            raise MuspelError(f"{repo} is already linked to project '{other}'")
    return LinkPlan(repo=repo, top=top)


def apply_link(tree, project, plan, config_home=None):
    """Write a checked link; returns what was linked."""
    if plan.folder is not None:
        set_path_link(plan.folder, tree.root, project, config_home=config_home)
        return f"{plan.folder} (path link, this machine only)"
    meta = tree.project_meta(project)
    if plan.repo not in meta["repos"]:
        meta["repos"] = meta["repos"] + [plan.repo]
        _write_project_meta(tree, project, meta)
    if config_home is not None:
        remove_path_link(plan.top, config_home=config_home)
    return plan.repo


def link_repo(tree, project, target, config_home=None):
    """Link a checkout or folder to a project. A checkout with a remote is stored in the tree as its repo name; a
    folder with no remote is linked on this machine only (needs config_home). Returns what was linked."""
    tree.require_project(project)
    return apply_link(tree, project, plan_link(tree, project, target, config_home), config_home)


def which_project(tree, cwd, config_home=None):
    """The project of the checkout or folder at cwd: by repo name in the tree, then by a link on this machine."""
    _, repo = checkout_repo(cwd)
    if repo is not None:
        for project in tree.projects():
            if repo in tree.project_meta(project)["repos"]:
                return project
    if config_home is not None:
        link = find_path_link(cwd, read_user_config(config_home).links)
        if link and link[1] == tree.root and link[2] in tree.projects():
            return link[2]
    return None


def path_links(tree, config_home):
    """{project: [folder, ...]} linked to this tree on this machine."""
    result = {}
    for folder, (root, project) in sorted(read_user_config(config_home).links.items()):
        if root == tree.root:
            result.setdefault(project, []).append(str(folder))
    return result


SLUG_MAX = 80
# Words that need the next one: a name cut after them reads as half a phrase.
STOP_WORDS = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with"}


def slugify(title):
    """The title as a file name: lowercase words joined by `-`, cut at the last whole word within SLUG_MAX, without
    stop words left at the end of a cut name."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    if len(slug) > SLUG_MAX:
        cut = slug[: SLUG_MAX + 1].rfind("-")
        words = (slug[:cut] if cut > 0 else slug[:SLUG_MAX]).split("-")
        while len(words) > 1 and words[-1] in STOP_WORDS:
            words.pop()
        slug = "-".join(words)
    return slug or "issue"


def _strip_template(text):
    front, rest = split_frontmatter(text)
    return rest.lstrip("\n") if front is not None else text


def _repo_template(tree, project, kind, cwd):
    if cwd is None:
        return None
    top, repo = checkout_repo(cwd)
    if repo is None or repo not in tree.project_meta(project)["repos"]:
        return None
    folder = top / ".github" / "ISSUE_TEMPLATE"
    if not folder.is_dir():
        return None
    for path in sorted(folder.glob("*.md")):
        if kind in path.stem.lower():
            return path
    return None


def template_body(tree, project, kind, template=None, cwd=None):
    """--template, then the linked repo's .github/ISSUE_TEMPLATE/, then [templates] in muspel.toml, then built-in."""
    if template is not None:
        return _strip_template(Path(template).read_text())
    repo_template = _repo_template(tree, project, kind, cwd)
    if repo_template is not None:
        return _strip_template(repo_template.read_text())
    configured = (tree.config.templates or {}).get(kind)
    if configured:
        path = tree.root / configured
        if not path.is_file():
            raise MuspelError(f"muspel.toml: template {configured} does not exist")
        return _strip_template(path.read_text())
    return "".join(f"## {heading}\n\n" for heading in BUILTIN_TEMPLATES[kind])


def new_issue(
    tree,
    project,
    kind,
    title,
    today,
    template=None,
    cwd=None,
    blocked_by=(),
    parent=None,
    scores=None,
    due=None,
    plan="backlog",
):
    """kind: a type or subtype, or empty for a draft. scores: inputs of the realm's scoring model, by name. A score
    the model refuses writes no note. due: the date the work is due, YYYY-MM-DD."""
    _require_one_line("title", title)
    if due and parse_date(due) is None:
        raise MuspelError(f"due '{due}' must be a date, YYYY-MM-DD")
    tree.require_project(project)
    kind, subtype = _type_and_subtype(kind)
    if plan not in PLANS:
        raise MuspelError(f"plan '{plan}' must be one of {PLANS}")
    folder = tree.project_dir(project) / "issues"
    number, path, created = _new_place(tree, project, folder, title, today)
    meta = new_meta(
        id=number,
        type=kind,
        subtype=subtype,
        status="open",
        since=today.isoformat(),
        created=created,
        evidence=["assumed"] if kind and TYPES[kind].evidence else [],
        plan=plan,
        due=due or "",
        parent=_relative(_parent_path(tree, parent, cwd or tree.root), folder) if parent else "",
        blocked_by=[_blocker(tree, b, folder, cwd or tree.root) for b in blocked_by],
    )
    # a draft without a type has no template: its text is left to the writer
    body = template_body(tree, project, kind, template=template, cwd=cwd) if kind or template else ""
    if scores:
        _check_new_score(tree, project, title, path, meta, body, today, scores)
        meta["score"] = _score_block(tree.config.model, {}, scores)
    folder.mkdir(parents=True, exist_ok=True)
    text = f"# {title}\n\n{body.rstrip()}\n" if body.strip() else f"# {title}\n"
    path.write_text(f"{dump_frontmatter(meta)}\n{text}")
    _take_ids(tree, project, number + 1)
    return path


def _type_and_subtype(kind):
    """(type, subtype) for a type or subtype name; ("", "") for none, which makes a draft."""
    if not kind:
        return "", ""
    if kind in RANKED_TYPES:
        return kind, ""
    if kind in SUBTYPE_TO_TYPE:
        return SUBTYPE_TO_TYPE[kind], kind
    raise MuspelError(f"type '{kind}' must be one of {RANKED_TYPES} or {list(SUBTYPE_TO_TYPE)}")


def _new_place(tree, project, folder, title, today):
    """(id, path, created) of a new note in folder: the next id of the project."""
    number = _next_id(tree, project)
    return number, _new_note_path(folder, title, number), today.isoformat()


def _score_block(model, current, scores):
    """The score block after setting scores over current: the model's non-empty inputs, in its order, or ""."""
    score = dict(current)
    for name, value in scores.items():
        if name == DERIVED and value not in (None, ""):
            raise MuspelError(f"{name} comes from the due date; set it with --due YYYY-MM-DD")
        if name == DERIVED:
            continue
        if name not in model.inputs:
            raise MuspelError(f"{model.name} has no input '{name}'; its inputs are {', '.join(model.inputs)}")
        score[name] = value
    return {k: score[k] for k in model.inputs if score.get(k) not in (None, "")} or ""


def _check_new_score(tree, project, title, path, meta, body, today, scores):
    """Raise on the errors the score adds to the new note, before anything is written."""
    from muspel.check import validate_issue

    def errors(score):
        meta_with = {**meta, "score": score}
        issue = Issue(path=path, project=project, title=title, meta=meta_with, body=body, model=tree.config.model)
        return validate_issue(issue, tree, today)[0]

    before = set(errors(""))
    added = [e for e in errors(_score_block(tree.config.model, {}, scores)) if e not in before]
    if added:
        raise MuspelError("; ".join(added))


@dataclass
class Pruned:
    path: Path
    linked_from: list = field(default_factory=list)


LINK = re.compile(r"\]\(([^)#\s]+)")


@dataclass
class Touched:
    """The files a command wrote and removed, as absolute paths in the order first touched."""

    written: list = field(default_factory=list)
    removed: list = field(default_factory=list)

    def write(self, path):
        path = Path(path).resolve()
        if path not in self.written:
            self.written.append(path)

    def remove(self, path):
        path = Path(path).resolve()
        if path in self.written:
            self.written.remove(path)
        if path not in self.removed:
            self.removed.append(path)

    def to_json(self):
        return {"written": [str(p) for p in self.written], "removed": [str(p) for p in self.removed]}


def prune(tree, today, dry_run=False, touched=None):
    """Delete closed notes past retention_days. Lists the notes that link to each one."""
    expired = [i.path for i in tree.issues() if i.expired(today, tree.config.retention_days)]
    if not expired:
        return []
    targets = {p.resolve(): Pruned(p) for p in expired}
    for md in sorted(tree.root.rglob("*.md")):
        if md.resolve() in targets or md.name == "HISTORY.md":
            continue
        for target in LINK.findall(md.read_text()):
            if "://" in target:
                continue
            resolved = (md.parent / target).resolve()
            if resolved in targets and md not in targets[resolved].linked_from:
                targets[resolved].linked_from.append(md)
    if not dry_run:
        for path in expired:
            path.unlink()
            if touched is not None:
                touched.remove(path)
    return list(targets.values())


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
    todos: list
    epics: list
    drafts: list
    by_path: dict  # a NoteIndex of the issues and todos
    refs: dict  # {resolved path: `<project>:<id>`} of every note that has an id


def load_notes(tree):
    epics = tree.epics()
    issues, todos = tree.issues(epics=epics), tree.todos(epics=epics)
    drafts = tree.drafts(issues=issues, epics=epics)
    refs = {n.path.resolve(): n.ref for n in [*issues, *todos, *epics] if n.ref}
    return Notes(issues, todos, epics, drafts, note_index(tree, [*issues, *todos]), refs)


def list_json(
    tree,
    project=None,
    plan=None,
    status=None,
    include_closed=False,
    parent=None,
    sort="rank",
    types=None,
    notes=None,
):
    """Open issues, or all with include_closed, or those with one status. parent: an epic's path; only its issues.
    types: types or subtypes; only issues of one of them. notes: the realm's notes when the caller has loaded them."""
    notes = notes or load_notes(tree)
    issues = list(notes.issues) if parent is None else epic_children(parent, notes.issues)
    if project:
        tree.require_project(project)
        issues = [i for i in issues if i.project == project or (i.project == SHARED and project in i.projects)]
    if plan:
        issues = [i for i in issues if i.plan == plan and i.is_open]
    issues = _with_status(issues, status, include_closed, notes.by_path)
    if types:
        issues = [i for i in issues if i.type in types or i.meta.get("subtype") in types]
    section = {plan: n for n, plan in enumerate(PLANS)}
    issues.sort(key=lambda i: (i.project, section.get(i.plan, len(PLANS)), rank_key(i, notes.by_path)))
    return issues_json(tree, issues, sort=sort, notes=notes)


REF = re.compile(r"^(?:[a-z0-9][a-z0-9_-]*:)?(?:now|next|backlog):\d+$")


def _with_status(notes, status, include_closed, by_path):
    """The notes with status, where `blocked` means open with an open blocker; with no status, the open ones, or
    all with include_closed."""
    if status == BLOCKED:
        return [n for n in notes if n.is_open and open_blockers(n, by_path)]
    if status == DRAFT:
        return [n for n in notes if getattr(n, "is_draft", False)]
    if status:
        return [n for n in notes if n.status == status]
    return notes if include_closed else [n for n in notes if n.is_open]


def notes_json(tree, project=None, status=None, include_closed=False, sort="rank", types=None):
    """Epics, issues and todos in one document, each list as its own `list` command gives it, with the issues by
    project, section and rank; drafts are among the issues and epics. sort: a key of SORTS, applied to each list.
    types: only issues of these types or subtypes, and no epics or todos."""
    notes = load_notes(tree)
    kwargs = {"project": project, "status": status, "include_closed": include_closed, "notes": notes}
    section = {plan: n for n, plan in enumerate(PLANS)}
    issues = json.loads(list_json(tree, **kwargs, types=types))["issues"]
    issues.sort(key=lambda row: (row["project"], section.get(row.get("plan"), len(PLANS))))
    data = {
        **json_header(tree.root),
        "epics": [] if types else json.loads(epics_json(tree, **kwargs))["epics"],
        "issues": issues,
        "todos": [] if types else json.loads(todos_json(tree, **kwargs))["todos"],
    }
    for kind in ("epics", "issues", "todos"):
        data[kind] = _sorted(data[kind], sort)
    return json.dumps(data, indent=2)


def resolve_issue(tree, arg, cwd):
    """An issue from a reference (`api:now:1`, `now:2`) or a note path, relative to cwd."""
    if not REF.match(arg) and ID_REF.match(arg):
        return _ref_of_kind(tree, arg, Issue, "an issue")
    path = resolve_ref(tree, arg) if REF.match(arg) else (Path(cwd) / arg).resolve()
    for issue in tree.issues():
        if issue.path.resolve() == path:
            return issue
    raise MuspelError(f"'{arg}' is not an issue note in {tree.root}")


TODO_REF = re.compile(r"^(?:[a-z0-9][a-z0-9_-]*:)?todos:\d+$")


def resolve_todo(tree, arg, cwd):
    """A todo from a reference (`api:todos:1`, `todos:2`) or a note path, relative to cwd."""
    if not TODO_REF.match(arg) and ID_REF.match(arg):
        return _ref_of_kind(tree, arg, Todo, "a todo")
    path = resolve_ref(tree, arg) if TODO_REF.match(arg) else (Path(cwd) / arg).resolve()
    for todo in tree.todos():
        if todo.path.resolve() == path:
            return todo
    raise MuspelError(f"'{arg}' is not a todo note in {tree.root}")


def _note_path(tree, arg, cwd):
    """The path of an issue or todo note, from a reference or a path relative to cwd."""
    if TODO_REF.match(arg):
        return resolve_todo(tree, arg, cwd).path
    if REF.match(arg):
        return resolve_issue(tree, arg, cwd).path
    if ID_REF.match(arg):
        return _ref_note(tree, arg).path
    path = (Path(cwd) / arg).resolve()
    if not path.is_file():
        raise MuspelError(f"'{arg}' is not a note in {tree.root}")
    return path


def _require_one_line(name, text):
    if not is_one_line(text):
        raise MuspelError(f"{name} must be one line without control characters: {text!r}")


def _blocker(tree, arg, base_dir, cwd):
    _require_one_line("blocked_by", arg)
    return arg if "://" in arg else _relative(_note_path(tree, arg, cwd), base_dir)


DRAFT_REF = re.compile(r"^(?:[a-z0-9][a-z0-9_-]*:)?drafts:\d+$")


def resolve_draft(tree, arg, cwd):
    """A draft, an issue or epic that is one, from a reference (`api:3`, `api:drafts:1`) or a note path, relative
    to cwd."""
    if not DRAFT_REF.match(arg) and ID_REF.match(arg):
        note = _ref_note(tree, arg)
        path = note.path.resolve() if note is not None else None
    else:
        path = resolve_ref(tree, arg) if DRAFT_REF.match(arg) else (Path(cwd) / arg).resolve()
    for draft in tree.drafts():
        if draft.path.resolve() == path:
            return draft
    raise MuspelError(f"'{arg}' is not a draft in {tree.root}: it has a type and a full score, or is closed")


def drafts_json(tree, project=None, notes=None):
    """The drafts, by project, in the order they were written: issue rows under `issues`, epic rows under
    `epics`."""
    notes = notes or load_notes(tree)
    drafts = list(notes.drafts)
    if project:
        tree.require_project(project)
        drafts = [e for e in drafts if e.project == project]
    drafts.sort(key=draft_key)
    children = [*notes.issues, *notes.todos]
    epics = [e.to_json(tree.root, *epic_progress(e, children)) for e in drafts if isinstance(e, Epic)]
    issues = json.loads(issues_json(tree, [d for d in drafts if isinstance(d, Issue)], notes=notes))["issues"]
    return json.dumps({**json_header(tree.root), "epics": epics, "issues": issues}, indent=2)


EPIC_REF = re.compile(r"^(?:[a-z0-9][a-z0-9_-]*:)?epics:\d+$")


def resolve_epic(tree, arg, cwd):
    """An epic from a reference (`api:epics:1`, `epics:2`) or a note path, relative to cwd."""
    if not EPIC_REF.match(arg) and ID_REF.match(arg):
        return _ref_of_kind(tree, arg, Epic, "an epic")
    path = resolve_ref(tree, arg) if EPIC_REF.match(arg) else (Path(cwd) / arg).resolve()
    for epic in tree.epics():
        if epic.path.resolve() == path:
            return epic
    raise MuspelError(f"'{arg}' is not an epic note in {tree.root}")


def _parent_path(tree, arg, cwd):
    """The note a `parent` names: an epic, or an issue (which check warns about for issues), from a reference or a
    path relative to cwd."""
    if EPIC_REF.match(arg):
        return resolve_epic(tree, arg, cwd).path
    if REF.match(arg):
        return resolve_issue(tree, arg, cwd).path
    if ID_REF.match(arg):
        note = _ref_note(tree, arg)
        if isinstance(note, Todo):
            raise MuspelError(f"{arg} is a todo; a parent is an epic or an issue")
        return note.path
    path = (Path(cwd) / arg).resolve()
    if any(n.path.resolve() == path for n in [*tree.epics(), *tree.issues()]):
        return path
    raise MuspelError(f"'{arg}' is not an epic or issue note in {tree.root}")


def _parent_of_todo(tree, arg, base_dir, cwd):
    return _relative(_parent_path(tree, arg, cwd), base_dir)


def _new_note_path(folder, title, number):
    return _free_path(folder / f"{number}-{slugify(title)}.md")


def _free_path(path):
    """path, or the first of path-2, path-3, ... that does not exist."""
    free, n = path, 1
    while free.exists():
        n += 1
        free = path.with_name(f"{path.stem}-{n}{path.suffix}")
    return free


def _project_notes(tree, project):
    return [n for n in [*tree.issues(), *tree.todos(), *tree.epics()] if n.project == project]


def _next_id(tree, project):
    """The number the project's next note gets: its stored next_id, or past its highest id when that is higher."""
    stored = tree.project_meta(project).get("next_id") or 1
    return max(stored, max((n.id for n in _project_notes(tree, project) if n.id), default=0) + 1)


def _take_ids(tree, project, next_id):
    set_fields(tree.project_dir(project) / PROJECT_FILE, {"next_id": next_id})


def _set_id(path, number):
    """Set a note's id, as its first key when it has none."""
    front, rest = split_frontmatter(path.read_text())
    if any(line.partition(":")[0].strip() == "id" for line in front.splitlines()):
        set_fields(path, {"id": number})
    else:
        path.write_text(f"---\nid: {number}\n{front}\n---\n{rest}")


ID_REF = re.compile(r"^([a-z0-9][a-z0-9_-]*):(\d+)$")


def _ref_note(tree, arg):
    """The note a `<project>:<id>` reference names."""
    project, number = ID_REF.match(arg).groups()
    tree.require_project(project)
    for note in _project_notes(tree, project):
        if note.id == int(number):
            return note
    raise MuspelError(f"no note {arg}")


def _ref_of_kind(tree, arg, cls, kind):
    note = _ref_note(tree, arg)
    if not isinstance(note, cls):
        raise MuspelError(f"{arg} is not {kind}")
    return note


@dataclass
class Numbered:
    ref: str
    old: Path
    new: Path


def number_notes(tree, dry_run=False, touched=None):
    """Give each note without an id the next number of its project, in created order, and start its file name with
    that id. Links, parents and blockers that name a renamed note follow it."""
    numbered = []
    for project in tree.projects():
        notes = _project_notes(tree, project)
        next_id = _next_id(tree, project)
        plan = []
        for note in sorted((n for n in notes if n.id is None), key=lambda n: (str(n.meta.get("created")), n.path.name)):
            plan.append((note, next_id))
            next_id += 1
        for note, number in plan:
            old = note.path.resolve()
            new = _free_path(old.with_name(f"{number}-{old.name}"))
            numbered.append(Numbered(f"{project}:{number}", old, new))
            if not dry_run:
                _set_id(old, number)
                _move_note(tree, old, new, touched)
        if not dry_run and next_id > (tree.project_meta(project).get("next_id") or 1):
            _take_ids(tree, project, next_id)
    return numbered


def _write_todo_fields(tree, todo, updates):
    """Validate a todo with updates applied; write them only when they add no error."""
    from muspel.check import validate_todo

    before = set(validate_todo(todo))
    added = [e for e in validate_todo(replace(todo, meta={**todo.meta, **updates})) if e not in before]
    if added:
        raise MuspelError("; ".join(added))
    set_fields(todo.path, updates)


def new_todo(tree, project, title, today, due="", parent=None, blocked_by=(), cwd=None):
    from muspel.check import validate_todo

    tree.require_project(project)
    cwd = cwd or tree.root
    if due and parse_date(due) is None:
        raise MuspelError(f"due '{due}' must be a date, YYYY-MM-DD")
    folder = tree.project_dir(project) / "todos"
    number = _next_id(tree, project)
    path = _new_note_path(folder, title, number)
    meta = {
        "id": number,
        "status": "open",
        "since": today.isoformat(),
        "created": today.isoformat(),
        "due": due or "",
        "parent": _parent_of_todo(tree, parent, folder, cwd) if parent else "",
        "blocked_by": [_blocker(tree, b, folder, cwd) for b in blocked_by],
    }
    errors = validate_todo(Todo(path=path, project=project, title=title, meta=meta, body=""))
    if errors:
        raise MuspelError("; ".join(errors))
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{dump_frontmatter(meta)}\n# {title}\n\n## Done when\n")
    _take_ids(tree, project, number + 1)
    return path


def edit_todo(tree, todo, due=None, parent=None, blocked_by=None, add_blocked_by=(), cwd=None):
    """Change a todo's due date, parent or blockers. '' clears due and parent; an empty blocked_by clears the
    list."""
    cwd = cwd or tree.root
    base = todo.path.parent
    updates = {}
    if due is not None:
        updates["due"] = due
    if parent is not None:
        updates["parent"] = _parent_of_todo(tree, parent, base, cwd) if parent else ""
    if blocked_by is not None or add_blocked_by:
        current = [] if blocked_by is not None else list(todo.blocked_by)
        for arg in [*(blocked_by or []), *add_blocked_by]:
            blocker = _blocker(tree, arg, base, cwd)
            if blocker not in current:
                current.append(blocker)
        updates["blocked_by"] = current
    if not updates:
        raise MuspelError("nothing to change; see `muspel todo edit --help`")
    _write_todo_fields(tree, todo, updates)


def close_todo(todo, today, wontfix=False):
    if not todo.is_open:
        raise MuspelError(f"{todo.path.name} is already {todo.status}")
    set_fields(todo.path, {"status": "wontfix" if wontfix else "done", "since": today.isoformat()})


def reopen_todo(todo, today):
    if todo.is_open:
        raise MuspelError(f"{todo.path.name} is already open")
    set_fields(todo.path, {"status": "open", "since": today.isoformat()})


def new_epic(tree, project, title, today, due="", scores=None):
    """scores: the epic's score inputs, by name."""
    from muspel.check import validate_epic

    tree.require_project(project)
    folder = tree.project_dir(project) / "issues"
    number, path, created = _new_place(tree, project, folder, title, today)
    score = _score_block(TYPES[EPIC].model, {}, scores or {})
    meta = new_meta(
        id=number, type=EPIC, status="open", since=today.isoformat(), created=created, due=due or "", score=score
    )
    errors = validate_epic(Epic(path=path, project=project, title=title, meta=meta, body="", today=today))
    if errors:
        raise MuspelError("; ".join(errors))
    folder.mkdir(parents=True, exist_ok=True)
    body = "## Goal\n\n## Done when"
    path.write_text(f"{dump_frontmatter(meta)}\n# {title}\n\n{body}\n")
    _take_ids(tree, project, number + 1)
    return path


def new_draft(tree, project, title, today):
    """Write a draft: an open issue with no type or score, in the backlog; the text is left to the writer."""
    return new_issue(tree, project, "", title, today)


def convert_draft(tree, draft, kind, today, plan="backlog", scores=None, due="", touched=None):
    """Give a draft the type or subtype kind, or make it an epic, in place: it keeps its id, file, links and text.
    plan, scores and due are set with it; validated before anything is written. Returns its path."""
    touched = touched if touched is not None else Touched()
    if not isinstance(draft, Issue):
        raise MuspelError(f"{draft.ref or draft.path.name} is an epic; score it with `muspel epic edit --score`")
    if kind == EPIC:
        if plan != "backlog":
            raise MuspelError("an epic is not planned; leave out --plan")
        epic_from_issue(tree, draft, today, scores=scores, due=due or None)
    else:
        new_type, subtype = _type_and_subtype(kind)
        if not new_type:
            raise MuspelError(f"give a type: one of {RANKED_TYPES} or {list(SUBTYPE_TO_TYPE)}, or {EPIC}")
        updates = {"type": new_type, "subtype": subtype, "plan": plan}
        if TYPES[new_type].evidence:
            updates["evidence"] = draft.evidence or ["assumed"]
        elif draft.evidence:
            updates["evidence"] = []
        if due:
            updates["due"] = due
        edit_issue(tree, draft, today, updates=updates, scores=scores)
    touched.write(draft.path)
    return draft.path


def edit_epic(epic, due=None, scores=None):
    """Change an epic's due date, '' to clear it, and its score inputs, by name; an empty value clears one."""
    from muspel.check import validate_epic

    updates = {}
    if due is not None:
        updates["due"] = due
    if scores:
        updates["score"] = _score_block(epic.model, epic.score, scores)
    if not updates:
        raise MuspelError("nothing to change; see `muspel epic edit --help`")
    added = [e for e in validate_epic(replace(epic, meta={**epic.meta, **updates})) if e not in validate_epic(epic)]
    if added:
        raise MuspelError("; ".join(added))
    set_fields(epic.path, updates)


def epics_json(tree, project=None, status=None, include_closed=False, children=False, sort="rank", notes=None):
    """Open epics, or all with include_closed, or those with one status. children: add each epic's issues, by
    rank, then its todos, by due date; closed ones only with include_closed."""
    notes = notes or load_notes(tree)
    epics = list(notes.epics)
    if project:
        tree.require_project(project)
        epics = [e for e in epics if e.project == project]
    if status:
        epics = [e for e in epics if e.status == status]
    elif not include_closed:
        epics = [e for e in epics if e.is_open]
    children_of = [*notes.issues, *notes.todos]
    epics.sort(key=lambda e: (e.project, *epic_key(e)))
    rows = [e.to_json(tree.root, *epic_progress(e, children_of)) for e in epics]
    if children:
        for epic, row in zip(epics, rows, strict=True):
            row["children"] = _child_rows(tree, epic, children_of, include_closed)
    return json.dumps({**json_header(tree.root), "epics": _sorted(rows, sort)}, indent=2)


def _child_rows(tree, epic, notes, include_closed):
    by_path = note_index(tree, notes)
    shown = [n for n in epic_children(epic.path, notes) if include_closed or n.is_open]
    section = {plan: n for n, plan in enumerate(PLANS)}
    issues = sorted(
        (n for n in shown if isinstance(n, Issue)),
        key=lambda i: (section.get(i.plan, len(PLANS)), rank_key(i, by_path)),
    )
    todos = sorted((n for n in shown if isinstance(n, Todo)), key=_todo_key)
    return [
        {
            "kind": "issue",
            "ref": i.ref,
            "path": str(i.path.relative_to(tree.root)),
            "title": i.title,
            "status": i.status,
            "blocked": i.is_open and bool(open_blockers(i, by_path)),
            "plan": json_value("plan", i.plan),
            "priority": i.priority,
        }
        for i in issues
    ] + [
        {
            "kind": "todo",
            "ref": c.ref,
            "path": str(c.path.relative_to(tree.root)),
            "title": c.title,
            "status": c.status,
            "blocked": c.is_open and bool(open_blockers(c, by_path)),
            "due": json_value("due", c.meta.get("due")),
        }
        for c in todos
    ]


def _todo_key(todo):
    return (todo.project, todo.due is None, todo.due or datetime.date.min, todo.title)


def epic_from_issue(tree, issue, today, touched=None, scores=None, due=None):
    """Turn an issue that groups others into an epic, in place: its type becomes epic and the fields an epic leaves
    empty are cleared (subtype, evidence, plan, score, blocked_by). The file stays, so its children and links still
    point at it. scores: the epic's score inputs, by name; due: its due date, when given. Validated before anything
    is written."""
    from muspel.check import validate_epic

    if issue.parent:
        raise MuspelError(f"{issue.path.name} has a parent ({issue.parent}); an epic has none. Clear it first")
    kept = {k: issue.meta[k] for k in FIELDS if k in issue.meta}
    meta = new_meta(
        **kept
        | {"type": EPIC, "subtype": "", "evidence": [], "plan": "", "score": "", "blocked_by": []}
        | {
            "since": (today if issue.is_open else issue.since or today).isoformat(),
            "created": str(issue.meta.get("created") or today.isoformat()),
        }
    )
    if scores or due is not None:
        epic = Epic(path=issue.path, project=issue.project, title=issue.title, meta=meta, body="", today=today)
        before = set(validate_epic(epic))
        meta |= {"score": _score_block(TYPES[EPIC].model, {}, scores or {})} | ({"due": due} if due is not None else {})
        added = [e for e in validate_epic(replace(epic, meta=meta)) if e not in before]
        if added:
            raise MuspelError("; ".join(added))
    _, rest = split_frontmatter(issue.path.read_text())
    issue.path.write_text(dump_frontmatter(meta) + rest)
    if touched is not None:
        touched.write(issue.path)
    return issue.path


def todos_json(tree, project=None, status=None, include_closed=False, parent=None, sort="rank", notes=None):
    """Open todos, or all with include_closed, or those with one status. parent: an epic's path; only its todos."""
    notes = notes or load_notes(tree)
    todos = list(notes.todos) if parent is None else epic_children(parent, notes.todos)
    if project:
        tree.require_project(project)
        todos = [c for c in todos if c.project == project]
    todos = _with_status(todos, status, include_closed, notes.by_path)
    todos.sort(key=_todo_key)
    rows = []
    for c in todos:
        blockers = open_blockers(c, notes.by_path) if c.is_open else []
        rows.append({**c.to_json(tree.root, blockers), "open_blocker_refs": blocker_refs(c, blockers, notes.refs)})
    return json.dumps({**json_header(tree.root), "todos": _sorted(rows, sort)}, indent=2)


def set_fields(path, updates):
    """Set frontmatter keys in place, keeping order, comments and the body. A key's indented block below it is
    replaced with it. Missing keys are appended."""
    front, rest = split_frontmatter(path.read_text())
    if front is None:
        raise MuspelError(f"{path} has no frontmatter")
    lines, seen, replacing = [], set(), False
    for line in front.splitlines():
        if replacing and line[:1].isspace():
            continue  # the old block of a key being replaced
        key = line.partition(":")[0].strip()
        replacing = key in updates and ":" in line and not line[:1].isspace()
        if replacing:
            lines += _field_lines(key, updates[key])
            seen.add(key)
        else:
            lines.append(line)
    for key, value in updates.items():
        if key not in seen:
            lines += _field_lines(key, value)
    path.write_text("---\n" + "\n".join(lines) + "\n---\n" + rest)


def _field_lines(key, value):
    return dump_frontmatter({key: value}).splitlines()[1:-1]


def close_issue(issue, today, wontfix=False):
    if not issue.is_open:
        raise MuspelError(f"{issue.path.name} is already {issue.status}")
    set_fields(issue.path, {"status": "wontfix" if wontfix else "done", "since": today.isoformat()})
    if not wontfix and not re.search(r"^## Outcome\s*$", issue.path.read_text(), re.M):
        issue.path.write_text(issue.path.read_text().rstrip("\n") + "\n\n## Outcome\n\n")


def reopen_issue(issue, today):
    if issue.is_open:
        raise MuspelError(f"{issue.path.name} is already open")
    updates = {"status": "open", "since": today.isoformat()}
    if issue.plan not in ("now", "next", "backlog"):
        updates["plan"] = "backlog"
    set_fields(issue.path, updates)


def move_issue(issue, plan):
    if not issue.is_open:
        raise MuspelError(f"{issue.path.name} is {issue.status}; reopen it first")
    if issue.is_draft and plan != "backlog":
        from muspel.check import draft_plan_error

        raise MuspelError(draft_plan_error(issue))
    set_fields(issue.path, {"plan": plan})


def _relative(target, base_dir):
    return Path(os.path.relpath(target, base_dir)).as_posix()


def edit_issue(
    tree,
    issue,
    today,
    updates=None,
    add_evidence=(),
    parent=None,
    blocked_by=None,
    add_blocked_by=(),
    cwd=None,
    scores=None,
):
    """Change frontmatter fields. Validates the result first; writes nothing when the edit adds an error.
    blocked_by replaces the list (empty clears it); add_blocked_by appends. scores: inputs of the tree's scoring
    model, by name; an empty value clears one."""
    from muspel.check import validate_issue

    updates = dict(updates or {})
    model = tree.config.model
    if scores:
        updates["score"] = _score_block(model, issue.score, scores)
    if blocked_by is not None or add_blocked_by:
        current = [] if blocked_by is not None else list(issue.blocked_by)
        for arg in [*(blocked_by or []), *add_blocked_by]:
            blocker = _blocker(tree, arg, issue.path.parent, cwd or tree.root)
            if blocker not in current:
                current.append(blocker)
        updates["blocked_by"] = current
    if add_evidence:
        current = list(updates.get("evidence", issue.evidence))
        updates["evidence"] = current + [e for e in add_evidence if e not in current]
    if parent is not None:
        target = _parent_path(tree, parent, cwd or tree.root)
        if target == issue.path.resolve():
            raise MuspelError("an issue cannot be its own parent")
        updates["parent"] = _relative(target, issue.path.parent)
    if not updates:
        raise MuspelError("nothing to change; see `muspel issue edit --help`")
    before = set(validate_issue(issue, tree, today)[0])
    meta = {**issue.meta, **updates}
    if "upstream" in updates:
        meta.pop("github", None)  # the old name goes when the new one is set
    changed = replace(issue, meta=meta, errors=[], warnings=[])
    if changed.is_draft and not issue.is_draft and changed.plan != "backlog":
        cleared = ", ".join(changed.missing)
        raise MuspelError(
            f"clearing {cleared} makes this issue a draft, and a draft stays in the backlog; "
            f"move it there first: `muspel issue move {issue.ref or issue.path.name} backlog`"
        )
    added = [e for e in validate_issue(changed, tree, today)[0] if e not in before]
    if added:
        raise MuspelError("; ".join(added))
    set_fields(issue.path, updates)
    if "upstream" in updates and "github" in issue.meta:
        remove_fields(issue.path, ["github"])


def _rewrite_links(text, source_dir, mapping):
    """Rewrite markdown link targets that resolve, from source_dir, to a key of mapping {old abs: new abs}."""

    def swap(match):
        target = match.group(1)
        if "://" in target:
            return match.group(0)
        resolved = (source_dir / target).resolve()
        if resolved in mapping:
            return f"]({_relative(mapping[resolved], source_dir)}"
        return match.group(0)

    return LINK.sub(swap, text)


def _move_note(tree, old, new, touched=None):
    """Move the note at old to new: rewrite links to it across the tree, repoint parent and blocked_by fields that
    name it, and rewrite its own relative links for its new folder. Frontmatter paths of the moved note itself are
    left to the caller. With touched, record every file written and the one removed."""
    touched = touched if touched is not None else Touched()
    _repoint(tree, old, new, touched)

    # The moved note's own relative links now start from a different folder.
    text = old.read_text()
    text = LINK.sub(
        lambda m: (
            m.group(0) if "://" in m.group(1) else f"]({_relative((old.parent / m.group(1)).resolve(), new.parent)}"
        ),
        text,
    )
    new.parent.mkdir(parents=True, exist_ok=True)
    new.write_text(text)
    old.unlink()
    touched.write(new)
    touched.remove(old)


def _repoint(tree, old, new, touched):
    """Rewrite links to the note at old across the realm, and the parent and blocked_by fields that name it, to
    name new instead."""
    for md in sorted(tree.root.rglob("*.md")):
        if md.resolve() == old:
            continue
        text = md.read_text()
        rewritten = _rewrite_links(text, md.parent, {old: new})
        if rewritten != text:
            md.write_text(rewritten)
            touched.write(md)
    for note in [*tree.issues(), *tree.todos()]:
        if note.path.resolve() == old:
            continue
        updates = {}
        if note.parent and (note.path.parent / note.parent).resolve() == old:
            updates["parent"] = _relative(new, note.path.parent)
        moved = [
            _relative(new, note.path.parent) if "://" not in b and (note.path.parent / b).resolve() == old else b
            for b in note.blocked_by
        ]
        if moved != note.blocked_by:
            updates["blocked_by"] = moved
        if updates:
            set_fields(note.path, updates)
            touched.write(note.path)


GENERATED = ("ROADMAP.md", "HISTORY.md")  # written by `forge`, which drops links to deleted notes


def referrers(tree, path):
    """The notes and other markdown files in the realm that name the note at path: a link in their text, or a
    `parent` or `blocked_by` field. Generated files do not count."""
    target = Path(path).resolve()
    found = []
    for md in sorted(tree.root.rglob("*.md")):
        if md.resolve() == target or md.name in GENERATED:
            continue
        links = (t for t in LINK.findall(md.read_text()) if "://" not in t)
        if any((md.parent / t).resolve() == target for t in links):
            found.append(md)
    for note in [*tree.issues(), *tree.todos()]:
        named = [n for n in (note.parent, *note.blocked_by) if n and "://" not in n]
        if note.path not in found and any((note.path.parent / n).resolve() == target for n in named):
            found.append(note.path)
    return found


def delete_note(tree, note, touched=None):
    """Delete a note nothing names. Refuses, listing them, while a note or file in the realm links to it or names it
    in `parent` or `blocked_by`: merge it instead, or fix those first."""
    named_by = referrers(tree, note.path)
    if named_by:
        names = ", ".join(str(p.relative_to(tree.root)) for p in named_by)
        raise MuspelError(f"{note.path.name} is named by {names}; fix those first, or merge it into another note")
    note.path.unlink()
    if touched is not None:
        touched.remove(note.path.resolve())


def merge_note(tree, note, other, today, touched=None):
    """Merge note into other, of the same kind: other keeps its fields and gains note's text under `## Merged from
    <title> (<date>)`, with note's upstream link and blockers; links, parent and blocked_by that name note name
    other; note is removed. Returns other's path."""
    touched = touched if touched is not None else Touched()
    old, new = note.path.resolve(), other.path.resolve()
    if old == new:
        raise MuspelError("a note cannot be merged into itself")
    if type(note) is not type(other) and not getattr(note, "is_draft", False):
        raise MuspelError(f"{note.path.name} and {other.path.name} are different kinds of note; merge like into like")
    _repoint(tree, old, new, touched)
    _, rest = split_frontmatter(old.read_text())
    body = rebase_links(re.sub(r"^\s*# .+\n?", "", rest, count=1), old.parent, new.parent).strip()
    upstream = str(note.meta.get("upstream") or "")
    section = f"## Merged from {note.title} ({today.isoformat()})\n\n" + (
        f"Upstream: {upstream}\n\n" if upstream else ""
    )
    text = new.read_text().rstrip("\n") + "\n\n" + section + (body + "\n" if body else "")
    new.write_text(text)
    blockers = getattr(note, "blocked_by", [])
    if isinstance(other, (Issue, Todo)):
        current = parse_note(new.read_text())[0].get("blocked_by") or []
        carried = [b if "://" in b else _relative((old.parent / b).resolve(), new.parent) for b in blockers]
        kept = []
        for b in [*current, *carried]:
            if b not in kept and ("://" in b or (new.parent / b).resolve() not in (new, old)):
                kept.append(b)
        if kept != current:
            set_fields(new, {"blocked_by": kept})
    touched.write(new)
    old.unlink()
    touched.remove(old)
    return new


def retitle(tree, note, title, keep_name=False, touched=None):
    """Set the `# ` heading of an issue, todo or epic to title and, unless keep_name, rename its file to
    `<id>-<slug of title>.md`, rewriting links, parent and blocked_by that name it. Returns the note's path.
    The same title changes nothing."""
    title = title.strip()
    if not title or not is_one_line(title):
        raise MuspelError("the title must be one line of text")
    path = note.path.resolve()
    if title != note.title:
        text = path.read_text()
        _, rest = split_frontmatter(text)
        head = text[: len(text) - len(rest)]
        heading = re.compile(r"^# .+$", re.M)
        rest = heading.sub(lambda _: f"# {title}", rest, count=1) if heading.search(rest) else f"\n# {title}\n{rest}"
        path.write_text(head + rest)
        if touched is not None:
            touched.write(path)
    if keep_name:
        return path
    name = f"{note.id}-{slugify(title)}.md" if note.id else f"{slugify(title)}.md"
    if name == path.name:
        return path
    new = _free_path(path.parent / name)
    _move_note(tree, path, new, touched)
    return new


def transfer_issue(tree, issue, project, projects=None, touched=None):
    """Move a note to another project, keeping every link to it and from it working."""
    tree.require_project(project)
    if project == issue.project:
        raise MuspelError(f"{issue.path.name} is already in {project}")
    old = issue.path.resolve()
    number = _next_id(tree, project)
    name = issue.path.name.removeprefix(f"{issue.id}-") if issue.id else issue.path.name
    new = _free_path((tree.project_dir(project) / "issues" / f"{number}-{name}").resolve())

    _move_note(tree, old, new, touched)
    _set_id(new, number)
    _take_ids(tree, project, number + 1)

    updates = {}
    if issue.parent:
        updates["parent"] = _relative((old.parent / issue.parent).resolve(), new.parent)
    if issue.blocked_by:
        updates["blocked_by"] = [
            b if "://" in b else _relative((old.parent / b).resolve(), new.parent) for b in issue.blocked_by
        ]
    if project == SHARED:
        updates["projects"] = list(projects or [])
    if updates:
        set_fields(new, updates)
    if project != SHARED:
        remove_fields(new, ["projects"])
    return new


def remove_fields(path, keys):
    front, rest = split_frontmatter(path.read_text())
    lines = [line for line in front.splitlines() if line.partition(":")[0].strip() not in keys]
    path.write_text("---\n" + "\n".join(lines) + "\n---\n" + rest)


def search_issues(tree, text):
    needle = text.lower()
    return [i for i in tree.issues() if needle in i.title.lower() or needle in i.body.lower()]


def github_repos(tree, issue):
    """The github.com trackers of the issue's project, or of the projects a shared issue lists: a repo with
    `tracker: self`, or a tracker on github.com. A repo without `tracker` files nowhere. `gh` files only on
    github.com."""
    projects = [p for p in issue.projects if p in tree.projects()] if issue.project == SHARED else [issue.project]
    metas = [tree.project_meta(p) for p in projects]
    targets = [file_target(meta, repo) for meta in metas for repo in meta["repos"]]
    return list(dict.fromkeys(t for t in targets if t and t.startswith("github.com/")))


def blocker_refs(note, blockers, refs):
    """How a list names each of note's blockers: a note by its `<project>:<id>` (its file name while it has no id),
    a URL by its last part, `#12` for a number."""
    names = []
    for blocker in blockers:
        if "://" in blocker:
            tail = blocker.rstrip("/").rsplit("/", 1)[-1]
            names.append(f"#{tail}" if tail.isdigit() else tail)
        else:
            target = (note.path.parent / blocker).resolve()
            names.append(refs.get(target) or target.name)
    return names


def issues_json(tree, issues, sort="rank", notes=None):
    notes = notes or load_notes(tree)
    by_path, refs = notes.by_path, notes.refs
    rows = []
    for i in issues:
        blockers = open_blockers(i, by_path) if i.is_open else []
        row = i.to_json(tree.root, file_to=github_repos(tree, i), open_blockers=blockers)
        row["open_blocker_refs"] = blocker_refs(i, blockers, refs)
        raised = by_path.raised.get(i.path.resolve())
        row["effective_priority"] = raised.priority if raised else i.priority
        row["raised_by"] = (raised.source.ref or None) if raised else None
        rows.append(row)
    return json.dumps({**json_header(tree.root), "issues": _sorted(rows, sort)}, indent=2)


def projects_json(tree, config_home=None):
    issues = [i for i in tree.issues() if i.is_open]
    drafts = tree.drafts(issues=issues)
    paths = path_links(tree, config_home) if config_home is not None else {}
    rows = []
    for name in tree.projects():
        meta = tree.project_meta(name)
        own = [i for i in issues if i.project == name]
        ranked = [i for i in own if not i.is_draft]
        rows.append(
            {
                "name": name,
                "description": json_value("description", meta["description"]),
                "repos": meta["repos"],
                "trackers": meta["trackers"],
                "paths": paths.get(name, []),
                "open": len(own),
                "drafts": sum(1 for e in drafts if e.project == name),
                **{plan: sum(1 for i in ranked if i.plan == plan) for plan in ("now", "next", "backlog")},
            }
        )
    return json.dumps({**json_header(tree.root), "projects": rows}, indent=2)


@dataclass
class Fetched:
    read: int = 0
    changed: list = field(default_factory=list)  # (url, new state)
    unknown: dict = field(default_factory=dict)  # url -> reason
    unblocked: list = field(default_factory=list)  # notes
    closed_upstream: list = field(default_factory=list)  # open issues whose upstream link is closed

    def to_json(self):
        return {
            "read": self.read,
            "changed": [{"url": url, "state": state} for url, state in self.changed],
            "unknown": self.unknown,
            "unblocked": [n.ref for n in self.unblocked],
            "closed_upstream": [n.ref for n in self.closed_upstream],
        }


def fetch_upstream(tree, today):
    """Read the state of every URL that open notes link to (blocked_by, upstream) into the realm's cache, and report
    what changed. Upstream is only read, and no note changes: a closed blocker stays in blocked_by as history."""
    notes = [n for n in [*tree.issues(), *tree.todos()] if n.is_open]
    urls = [b for n in notes for b in n.blocked_by if "://" in b]
    urls += [i.upstream for i in notes if getattr(i, "upstream", "")]
    cache = upstream.read_cache(tree.root)
    before = note_index(tree, notes)
    fetched = upstream.fetch_states(urls)
    result = Fetched(read=len(fetched.states), unknown=fetched.unknown)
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
    result.closed_upstream = [n for n in notes if getattr(n, "upstream", "") in after.closed_urls]
    return result
