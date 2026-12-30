"""Commands that change the tree: new issues, repo links, pruning; and the JSON list."""

import json
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

from muspel import files, upstream
from muspel.files import Touched
from muspel.model import (
    BLOCKED,
    DRAFT,
    EPIC,
    EVIDENCE,
    FIELDS,
    PLANS,
    RANKED_TYPES,
    SHARED,
    TYPES,
    Epic,
    Issue,
    as_list,
    dump_frontmatter,
    is_note_ref,
    is_one_line,
    json_value,
    link_target,
    new_meta,
    parse_date,
    parse_note,
    split_frontmatter,
)
from muspel.render import (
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
from muspel.repo import checkout_remote, checkout_repo, checkout_top, ignored, remote_id
from muspel.scoring import DERIVED
from muspel.tree import (
    EVIDENCE_DIR,
    PROJECT_FILE,
    PROJECT_KEYS,
    MuspelError,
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
    """Rewrite a project's frontmatter from meta, keeping the keys muspel does not know as they were written."""
    path = tree.project_dir(project) / PROJECT_FILE
    old, rest = split_frontmatter(path.read_text())
    front = project_frontmatter(meta["description"], meta["repos"], meta.get("uses", ()), meta.get("next_id"))
    foreign = _foreign_lines(old or "", PROJECT_KEYS)
    files.write_text(path, front.removesuffix("---\n") + "".join(foreign) + "---\n" + rest)


def _foreign_lines(front, known):
    """The lines of frontmatter keys not in known, each with the indented block below it."""
    lines, keep = [], False
    for line in front.splitlines(keepends=True):
        if not line[:1].isspace():
            keep = ":" in line and line.partition(":")[0].strip() not in known
        if keep:
            lines.append(line)
    return lines


def edit_project(tree, project, description):
    """Replace a project's description; its repos and the roadmap text stay."""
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


NEEDS_EVIDENCE = (
    f"a bug needs --evidence, one or more of {', '.join(EVIDENCE)}; "
    "write a hypothesis as a draft instead, without --type"
)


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
    evidence=(),
):
    """kind: a type or subtype, or empty for a draft. scores: inputs of the realm's scoring model, by name. A score
    the model refuses writes no note. due: the date the work is due, YYYY-MM-DD. evidence: the levels a bug has,
    which it needs; other types take none."""
    _require_one_line("title", title)
    if due and parse_date(due) is None:
        raise MuspelError(f"due '{due}' must be a date, YYYY-MM-DD")
    tree.require_project(project)
    kind, subtype = _type_and_subtype(kind)
    if plan not in PLANS:
        raise MuspelError(f"plan '{plan}' must be one of {PLANS}")
    takes_evidence = bool(kind) and TYPES[kind].evidence
    if takes_evidence and not evidence:
        raise MuspelError(NEEDS_EVIDENCE)
    if evidence and not takes_evidence:
        raise MuspelError("evidence is for bugs only")
    folder = tree.project_dir(project) / "issues"
    number, path, created = _new_place(tree, project, folder, title, today)
    meta = new_meta(
        id=number,
        type=kind,
        subtype=subtype,
        status="open",
        since=today.isoformat(),
        created=created,
        evidence=list(evidence),
        plan=plan,
        due=due or "",
        parent=_field_value(tree, _parent_path(tree, parent, cwd or tree.root), folder) if parent else "",
        blocked_by=[_blocker(tree, b, folder, cwd or tree.root) for b in blocked_by],
    )
    # a draft without a type has no template: its text is left to the writer
    body = template_body(tree, project, kind, template=template, cwd=cwd) if kind or template else ""
    if scores:
        _check_new_score(tree, project, title, path, meta, body, today, scores)
        meta["score"] = _score_block(tree.config.model, {}, scores)
    folder.mkdir(parents=True, exist_ok=True)
    text = f"# {title}\n\n{body.rstrip()}\n" if body.strip() else f"# {title}\n"
    files.write_text(path, f"{dump_frontmatter(meta)}\n{text}")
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
    folders: list = field(default_factory=list)  # the note's evidence folders, deleted with it
    files: list = field(default_factory=list)  # the files in them that git does not ignore


LINK = re.compile(r"\]\(([^)#\s]+)")


def prune(tree, today, dry_run=False, touched=None):
    """Delete closed notes past retention_days. Lists the notes that link to each one."""
    expired = [i.path for i in tree.issues() if i.expired(today, tree.config.retention_days)]
    if not expired:
        return []
    notes = {i.path.resolve(): i for i in tree.issues() if i.path in expired}
    targets = {p.resolve(): Pruned(p) for p in expired}
    for path, item in targets.items():
        item.folders = _evidence_folders(tree, notes[path]) if path in notes else []
        item.files = _folder_files(tree, item.folders)
    for md in sorted(tree.root.rglob("*.md")):
        if md.resolve() in targets or md.name == "HISTORY.md":
            continue
        for target in LINK.findall(md.read_text()):
            if "://" in target:
                continue
            resolved = (md.parent / target).resolve()
            for path, item in targets.items():
                owned = [path, *item.folders]
                if _inside(md, item.folders) or not any(resolved == o or resolved.is_relative_to(o) for o in owned):
                    continue
                if md not in item.linked_from:
                    item.linked_from.append(md)
    if not dry_run:
        for item in targets.values():
            files.remove(item.path)
            for folder in item.folders:
                files.remove(folder)
            if touched is not None:
                touched.remove(item.path)
                for path in item.files:
                    touched.remove(path)
    return list(targets.values())


def _inside(path, folders):
    return any(Path(path).resolve().is_relative_to(folder) for folder in folders)


def _folder_files(tree, folders):
    """The files in the folders that git does not ignore."""
    found = [p.resolve() for folder in folders for p in sorted(folder.rglob("*")) if p.is_file()]
    skip = ignored(tree.root, found)
    return [p for p in found if p not in skip]


def _links_into(tree, folders, exclude):
    """The markdown files of the realm, other than exclude and those in the folders, that link into a folder."""
    found = []
    for md in sorted(tree.root.rglob("*.md")):
        if md.resolve() == exclude or md.name in GENERATED or _inside(md, folders):
            continue
        links = (t for t in LINK.findall(md.read_text()) if "://" not in t)
        if any(_inside(md.parent / t, folders) for t in links):
            found.append(md)
    return found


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


def section_key(plan):
    """Where a plan's section comes in a list: now, next, backlog, then notes with no plan."""
    return PLANS.index(plan) if plan in PLANS else len(PLANS)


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
    issues.sort(key=lambda i: (i.project, section_key(i.plan), rank_key(i, notes.by_path)))
    return issue_rows(tree, issues, notes)


REF = re.compile(r"^(?:[a-z0-9][a-z0-9_-]*:)?(?:now|next|backlog):\d+$")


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


def resolve_issue(tree, arg, cwd):
    """An issue from a reference (`api:now:1`, `now:2`) or a note path, relative to cwd."""
    if not REF.match(arg) and ID_REF.match(arg):
        return _ref_of_kind(tree, arg, Issue, "an issue")
    path = resolve_ref(tree, arg) if REF.match(arg) else (Path(cwd) / arg).resolve()
    for issue in tree.issues():
        if issue.path.resolve() == path:
            return issue
    raise MuspelError(f"'{arg}' is not an issue note in {tree.root}")


def _note_path(tree, arg, cwd):
    """The path of an issue note, from a reference or a path relative to cwd."""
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
    return arg if "://" in arg else _field_value(tree, _note_path(tree, arg, cwd), base_dir)


def _field_value(tree, target, base_dir):
    """How a `parent` or `blocked_by` field names the note at target: its ref, or while it has no id its path
    relative to base_dir, until `forge` numbers it."""
    return _ref_of(tree, target) or _relative(target, base_dir)


def _rebased_value(tree, note, value, base_dir):
    """A `parent` or `blocked_by` value of note, for its file moved to base_dir: a URL or ref as it is, a path as the
    ref of the note it names (or its path from base_dir while that note has no id)."""
    target = note.link_target(value)
    return value if target is None or is_note_ref(value) else _field_value(tree, target, base_dir)


def _ref_of(tree, path):
    """The ref of the note at path, or empty while it has none."""
    path = Path(path).resolve()
    return next((ref for ref, p in tree.refs().items() if p == path), "")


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


def resolve_note(tree, arg, cwd):
    """An issue of any type, epics and drafts included, from an id (`api:3`), a rank (`api:now:1`, `now:2`,
    `api:epics:1`, `api:drafts:1`) or a note path, relative to cwd."""
    if ID_REF.match(arg):
        return _ref_note(tree, arg)
    ranked = REF.match(arg) or EPIC_REF.match(arg) or DRAFT_REF.match(arg)
    path = resolve_ref(tree, arg) if ranked else (Path(cwd) / arg).resolve()
    for note in [*tree.issues(), *tree.epics()]:
        if note.path.resolve() == path:
            return note
    raise MuspelError(f"'{arg}' is not an issue note in {tree.root}")


def _parent_path(tree, arg, cwd):
    """The note a `parent` names: an epic, or an issue (which check warns about for issues), from a reference or a
    path relative to cwd."""
    if EPIC_REF.match(arg):
        return resolve_epic(tree, arg, cwd).path
    if REF.match(arg):
        return resolve_issue(tree, arg, cwd).path
    if ID_REF.match(arg):
        return _ref_note(tree, arg).path
    path = (Path(cwd) / arg).resolve()
    if any(n.path.resolve() == path for n in [*tree.epics(), *tree.issues()]):
        return path
    raise MuspelError(f"'{arg}' is not an epic or issue note in {tree.root}")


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
    return [n for n in [*tree.issues(), *tree.epics()] if n.project == project]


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
        files.write_text(path, f"---\nid: {number}\n{front}\n---\n{rest}")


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


def list_upstream(tree, dry_run=False, touched=None):
    """Rewrite each note's `upstream` written as one URL or empty, as before it was a list, as a list. Returns the
    paths it rewrote, or would."""
    paths = []
    for note in [*tree.issues(), *tree.epics()]:
        value = note.meta.get("upstream")
        if "upstream" in note.meta and not isinstance(value, list) and isinstance(value, (str, type(None))):
            paths.append(note.path)
            if not dry_run:
                set_fields(note.path, {"upstream": as_list("upstream", value)})
                if touched is not None:
                    touched.write(note.path)
    return paths


def ref_fields(tree, dry_run=False, touched=None):
    """Rewrite each `parent` and `blocked_by` value written as a path to a note, as before refs, as that note's ref.
    A path to a note with no id stays until `forge` numbers it. Returns the paths it rewrote, or would."""
    refs = {path: ref for ref, path in tree.refs().items()}
    paths = []
    for note in tree.issues():

        def as_ref(value, note=note):
            return value if not value or is_note_ref(value) else refs.get(note.link_target(value)) or value

        updates = {}
        if as_ref(note.parent) != note.parent:
            updates["parent"] = as_ref(note.parent)
        blocked_by = [as_ref(b) for b in note.blocked_by]
        if blocked_by != note.blocked_by:
            updates["blocked_by"] = blocked_by
        if updates:
            paths.append(note.path)
            if not dry_run:
                set_fields(note.path, updates)
                if touched is not None:
                    touched.write(note.path)
    return paths


@dataclass
class Repaired:
    path: Path  # the note whose link was repaired
    old: str  # the link target as written
    new: str  # the target it now has


NUMBERED_NAME = re.compile(r"^(\d+)-")


def _repaired_target(folder, target, root):
    """The target a link written in folder should have: when target is a note file inside root that is gone and
    exactly one file in its folder starts with the same `<id>-`, that file from folder; else None."""
    if "://" in target or target.startswith(("/", "mailto:")) or not target.endswith(".md"):
        return None
    resolved = (folder / target).resolve()
    number = NUMBERED_NAME.match(resolved.name)
    if not number or not resolved.is_relative_to(root) or resolved.exists() or not resolved.parent.is_dir():
        return None
    matches = list(resolved.parent.glob(f"{number.group(1)}-*.md"))
    return _relative(matches[0], folder) if len(matches) == 1 else None


def repair_links(tree, dry_run=False, touched=None):
    """Repair each link in a note's text to a note file that is gone, as after a rename, when exactly one file in
    the target's folder has the same `<id>-` name prefix. Links in code, URLs and links that leave the realm stay.
    Returns each repair, made or, with dry_run, due."""
    from muspel.check import CODE

    root, repaired = tree.root.resolve(), []
    for path in [n.path for n in [*tree.issues(), *tree.epics()]]:
        text, fixed = path.read_text(), {}

        def swap(match, path=path, fixed=fixed):
            new = _repaired_target(path.parent, match.group(1), root)
            if new is None or (path.parent / new.partition("#")[0]).resolve() == path.resolve():
                return match.group(0)  # a note never links to itself; that link stays reported
            fixed.setdefault(match.group(1), new)
            return f"]({new}"

        parts, last = [], 0
        for code in CODE.finditer(text):
            parts += [LINK.sub(swap, text[last : code.start()]), code.group(0)]
            last = code.end()
        parts.append(LINK.sub(swap, text[last:]))
        repaired += [Repaired(path, old, new) for old, new in fixed.items()]
        if fixed and not dry_run:
            files.write_text(path, "".join(parts))
            if touched is not None:
                touched.write(path)
    return repaired


def close_epic(epic, today, wontfix=False):
    if not epic.is_open:
        raise MuspelError(f"{epic.path.name} is already {epic.status}")
    set_fields(epic.path, {"status": "wontfix" if wontfix else "done", "since": today.isoformat()})
    if not wontfix:
        _add_outcome(epic.path)


def reopen_epic(epic, today):
    if epic.is_open:
        raise MuspelError(f"{epic.path.name} is already open")
    set_fields(epic.path, {"status": "open", "since": today.isoformat()})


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
    files.write_text(path, f"{dump_frontmatter(meta)}\n# {title}\n\n{body}\n")
    _take_ids(tree, project, number + 1)
    return path


def edit_epic(epic, due=None, scores=None):
    """Change an epic's due date, '' to clear it, and its score inputs, by name; an empty value clears one."""
    from muspel.check import validate_epic

    updates = {}
    if due is not None:
        updates["due"] = due
    if scores:
        updates["score"] = _score_block(epic.model, epic.score, scores)
    if not updates:
        raise MuspelError("nothing to change; see `muspel issue edit --help`")
    added = [e for e in validate_epic(replace(epic, meta={**epic.meta, **updates})) if e not in validate_epic(epic)]
    if added:
        raise MuspelError("; ".join(added))
    set_fields(epic.path, updates)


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
        (n for n in shown if isinstance(n, Issue)), key=lambda i: (section_key(i.plan), rank_key(i, notes.by_path))
    )
    return [{"kind": "issue", **row} for row in issue_rows(tree, issues, notes)]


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
    files.write_text(issue.path, dump_frontmatter(meta) + rest)
    if touched is not None:
        touched.write(issue.path)
    return issue.path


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
    files.write_text(path, "---\n" + "\n".join(lines) + "\n---\n" + rest)


def _field_lines(key, value):
    return dump_frontmatter({key: value}).splitlines()[1:-1]


def close_issue(issue, today, wontfix=False):
    if not issue.is_open:
        raise MuspelError(f"{issue.path.name} is already {issue.status}")
    if not issue.meta.get("type") and not wontfix:
        note = issue.ref or issue.path
        raise MuspelError(
            f"{issue.path.name} has no type; set one with `muspel issue edit {note} --type <type>` first, "
            "or close it with --wontfix"
        )
    set_fields(issue.path, {"status": "wontfix" if wontfix else "done", "since": today.isoformat()})
    if not wontfix:
        _add_outcome(issue.path)


def _add_outcome(path):
    """Add an empty `## Outcome` section to the note at path, unless it has one."""
    if not re.search(r"^## Outcome\s*$", path.read_text(), re.M):
        files.write_text(path, path.read_text().rstrip("\n") + "\n\n## Outcome\n\n")


def reopen_issue(issue, today):
    if issue.is_open:
        raise MuspelError(f"{issue.path.name} is already open")
    updates = {"status": "open", "since": today.isoformat()}
    if issue.plan not in ("now", "next", "backlog"):
        updates["plan"] = "backlog"
    set_fields(issue.path, updates)


def _relative(target, base_dir):
    return Path(os.path.relpath(target, base_dir)).as_posix()


LIST_MODES = ("replace", "append", "remove")


def edit_issue(tree, issue, today, updates=None, parent=None, lists=None, mode="replace", cwd=None, scores=None):
    """Change frontmatter fields. Validates the result first; writes nothing when the edit adds an error.
    lists: values for list keys (upstream, blocked_by, evidence, projects), by key; mode says whether they replace
    each list (an empty list clears it), are appended to it or are removed from it. scores: inputs of the tree's
    scoring model, by name; an empty value clears one."""
    from muspel.check import validate_issue

    updates = dict(updates or {})
    lists = dict(lists or {})
    if mode != "replace" and not lists:
        raise MuspelError(f"--{mode} needs a list option: --upstream, --blocked-by, --evidence or --projects")
    if "blocked_by" in lists:
        lists["blocked_by"] = [_blocker(tree, b, issue.path.parent, cwd or tree.root) for b in lists["blocked_by"]]
    for key, values in lists.items():
        updates[key] = _edit_list(key, as_list(key, issue.meta.get(key)), values, mode)
    if "type" in updates:
        new_type, subtype = _type_and_subtype(updates["type"])
        updates["type"] = new_type
        updates.setdefault("subtype", subtype)
        if "evidence" not in updates:
            if TYPES[new_type].evidence and not issue.evidence:
                raise MuspelError(NEEDS_EVIDENCE)
            elif not TYPES[new_type].evidence and issue.evidence:
                updates["evidence"] = []
    if "plan" in updates and not issue.is_open:
        raise MuspelError(f"{issue.path.name} is {issue.status}; reopen it first")
    model = tree.config.model
    if scores:
        updates["score"] = _score_block(model, issue.score, scores)
    if parent is not None:
        target = _parent_path(tree, parent, cwd or tree.root)
        if target == issue.path.resolve():
            raise MuspelError("an issue cannot be its own parent")
        updates["parent"] = _field_value(tree, target, issue.path.parent)
    if not updates:
        raise MuspelError("nothing to change; see `muspel issue edit --help`")
    before = set(validate_issue(issue, tree, today)[0])
    meta = {**issue.meta, **updates}
    changed = replace(issue, meta=meta, errors=[], warnings=[])
    if changed.is_draft and not issue.is_draft and changed.plan != "backlog":
        cleared = ", ".join(changed.missing)
        raise MuspelError(
            f"clearing {cleared} makes this issue a draft, and a draft stays in the backlog; "
            f"move it there first: `muspel issue edit {issue.ref or issue.path.name} --plan backlog`"
        )
    added = [e for e in validate_issue(changed, tree, today)[0] if e not in before]
    if added:
        raise MuspelError("; ".join(added))
    set_fields(issue.path, updates)


def _edit_list(key, current, values, mode):
    """The list key holds after an edit: values in place of current, appended once each, or removed. Removing a
    value the list does not hold is an error naming the values it does."""
    if mode == "replace":
        return list(dict.fromkeys(values))
    if mode == "append":
        return current + [v for v in dict.fromkeys(values) if v not in current]
    missing = [v for v in values if v not in current]
    if missing:
        held = ", ".join(map(str, current)) or "nothing"
        raise MuspelError(f"{key} does not hold {', '.join(map(str, missing))}; it holds {held}")
    return [v for v in current if v not in values]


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


LABELLED_LINK = re.compile(r"\[([^\]]*)\]\(([^)#\s]+)")


def _relabel(text, source_dir, target, old_ref, ref):
    """Rename the label of each link to target that reads old_ref, the note's reference before a transfer, to ref."""

    def swap(match):
        label, link = match.groups()
        if label != old_ref or "://" in link or (source_dir / link).resolve() != target:
            return match.group(0)
        return f"[{ref}]({link}"

    return LABELLED_LINK.sub(swap, text)


def _move_note(tree, old, new, touched=None, ref=None):
    """Move the note at old to new: rewrite links to it across the tree, repoint parent and blocked_by fields that
    name it (see _repoint), and rewrite its own relative links for its new folder. Frontmatter paths of the moved
    note itself are left to the caller. With touched, record every file written and the one removed."""
    touched = touched if touched is not None else Touched()
    _repoint(tree, old, new, touched, ref)

    # The moved note's own relative links now start from a different folder.
    text = old.read_text()
    text = LINK.sub(
        lambda m: (
            m.group(0) if "://" in m.group(1) else f"]({_relative((old.parent / m.group(1)).resolve(), new.parent)}"
        ),
        text,
    )
    new.parent.mkdir(parents=True, exist_ok=True)
    files.write_text(new, text)
    files.remove(old)
    touched.write(new)
    touched.remove(old)


def _repoint(tree, old, new, touched, ref=None, generated=True):
    """Rewrite links to the note at old across the realm to name new instead, and the parent and blocked_by fields
    that name it to hold ref: given, or the ref of the note at new, or at old while new is not written yet. A ref
    that does not change is left as it is; a note with no id is named by its path. generated: also rewrite the
    generated ROADMAP.md and HISTORY.md, so `forge` reads a moved note's old row as its own; a merge passes False,
    so the old row keeps naming the merged note."""
    old_ref = _ref_of(tree, old)
    ref = ref or _ref_of(tree, new) or old_ref
    for md in sorted(tree.root.rglob("*.md")):
        if md.resolve() == old or (not generated and md.name in GENERATED):
            continue
        text = md.read_text()
        rewritten = _rewrite_links(text, md.parent, {old: new})
        if old_ref and ref and old_ref != ref:
            rewritten = _relabel(rewritten, md.parent, new, old_ref, ref)
        if rewritten != text:
            files.write_text(md, rewritten)
            touched.write(md)
    for note in tree.issues():
        if note.path.resolve() == old:
            continue
        name = ref or _relative(new, note.path.parent)
        updates = {}
        if note.parent and note.parent != name and note.link_target(note.parent) == old:
            updates["parent"] = name
        moved = [name if note.link_target(b) == old else b for b in note.blocked_by]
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
    for note in tree.issues():
        named = [n for n in (note.parent, *note.blocked_by) if n]
        if note.path not in found and any(note.link_target(n) == target for n in named):
            found.append(note.path)
    return found


def delete_note(tree, note, touched=None):
    """Delete a note nothing names, with the evidence folders it owns. Refuses, listing them, while a note or file in
    the realm links to it or into its evidence, or names it in `parent` or `blocked_by`: merge it instead, or fix
    those first. Files in its own evidence folders do not count."""
    folders = _evidence_folders(tree, note)
    named_by = [p for p in referrers(tree, note.path) if not _inside(p, folders)]
    named_by += [p for p in _links_into(tree, folders, note.path.resolve()) if p not in named_by]
    if named_by:
        names = ", ".join(str(p.relative_to(tree.root)) for p in named_by)
        raise MuspelError(f"{note.path.name} is named by {names}; fix those first, or merge it into another note")
    evidence = _folder_files(tree, folders)
    files.remove(note.path)
    for folder in folders:
        files.remove(folder)
    if touched is not None:
        touched.remove(note.path.resolve())
        for path in evidence:
            touched.remove(path)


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
    heading = f"Merged from {note.title} ({today.isoformat()})"
    _link_to_section(new, old, heading_anchor(heading))
    _repoint(tree, old, new, touched, generated=False)
    _, rest = split_frontmatter(old.read_text())
    body = rebase_links(re.sub(r"^\s*# .+\n?", "", rest, count=1), old.parent, new.parent).strip()
    links = ", ".join(map(str, as_list("upstream", note.meta.get("upstream"))))
    section = f"## {heading}\n\n" + (f"Upstream: {links}\n\n" if links else "")
    text = new.read_text().rstrip("\n") + "\n\n" + section + (body + "\n" if body else "")
    files.write_text(new, text)
    blockers = getattr(note, "blocked_by", [])
    if isinstance(other, Issue):
        current = parse_note(new.read_text())[0].get("blocked_by") or []
        carried = [_rebased_value(tree, note, b, new.parent) for b in blockers]
        refs = tree.refs()
        kept = []
        for b in [*current, *carried]:
            if b not in kept and link_target(new, b, refs) not in (new, old):
                kept.append(b)
        if kept != current:
            set_fields(new, {"blocked_by": kept})
    touched.write(new)
    files.remove(old)
    touched.remove(old)
    return new


def heading_anchor(heading):
    """The anchor of a markdown heading, as GitHub and most editors make it: lower case, punctuation dropped, spaces
    as hyphens."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


def _link_to_section(path, target, anchor):
    """Point the links in the note at path to the note file target at `#anchor` in the same note instead, so a link
    to a note merged into it leads to the section that holds the merged text."""

    def swap(match):
        value = match.group(1)
        if "://" in value or value.startswith("#") or (path.parent / value.partition("#")[0]).resolve() != target:
            return match.group(0)
        return f"](#{anchor})"

    files.write_text(path, re.sub(r"\]\(([^)\s]+)\)", swap, path.read_text()))


def retitle(tree, note, title, keep_name=False, touched=None):
    """Set the `# ` heading of an issue or epic to title and, unless keep_name, rename its file to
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
        files.write_text(path, head + rest)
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
    """Move an issue or epic to another project, keeping every link to it and from it working: an epic's children
    follow it."""
    tree.require_project(project)
    if project == issue.project:
        raise MuspelError(f"{issue.path.name} is already in {project}")
    old = issue.path.resolve()
    number = _next_id(tree, project)
    name = issue.path.name.removeprefix(f"{issue.id}-") if issue.id else issue.path.name
    new = _free_path((tree.project_dir(project) / "issues" / f"{number}-{name}").resolve())

    folders = _evidence_folders(tree, issue)
    targets = {f: tree.project_dir(project) / EVIDENCE_DIR / f"{number}-{f.name.partition('-')[2]}" for f in folders}
    taken = [t for t in targets.values() if t.exists()]
    if taken:
        raise MuspelError(f"{taken[0].relative_to(tree.root)} exists; rename it before the transfer")
    _move_note(tree, old, new, touched, ref=f"{project}:{number}")
    for folder, target in targets.items():
        _move_folder(tree, folder, target, touched)
    _set_id(new, number)
    _take_ids(tree, project, number + 1)

    updates = {}
    parent, blocked_by = getattr(issue, "parent", ""), getattr(issue, "blocked_by", [])  # an epic has neither
    if parent:
        updates["parent"] = _rebased_value(tree, issue, parent, new.parent)
    if blocked_by:
        updates["blocked_by"] = [_rebased_value(tree, issue, b, new.parent) for b in blocked_by]
    if project == SHARED:
        updates["projects"] = list(projects or [])
    if updates:
        set_fields(new, updates)
    if project != SHARED:
        remove_fields(new, ["projects"])
    return new


def _evidence_folders(tree, issue):
    """The `<id>-<topic>` folders in the issue's project's evidence/: the evidence the issue owns."""
    folder = tree.project_dir(issue.project) / EVIDENCE_DIR
    if not issue.id or not folder.is_dir():
        return []
    return [
        entry.resolve()
        for entry in sorted(folder.iterdir())
        if entry.is_dir() and entry.name.startswith(f"{issue.id}-")
    ]


def _move_folder(tree, old, new, touched):
    """Move the folder old to new and rewrite every link in the realm into it. Markdown files inside keep their
    links to each other and to the rest of the realm."""
    old, new = old.resolve(), new.resolve()
    inside = [old, *sorted(p.resolve() for p in old.rglob("*"))]
    mapping = {path: new / path.relative_to(old) for path in inside}
    new.parent.mkdir(parents=True, exist_ok=True)
    files.rename(old, new)
    moved_files = [path for path, moved in mapping.items() if moved.is_file()]
    skip = ignored(tree.root, [*moved_files, *(mapping[path] for path in moved_files)])
    for path in moved_files:
        moved = mapping[path]
        if path not in skip:
            touched.remove(path)
        if moved not in skip:
            touched.write(moved)
        if moved.suffix == ".md":
            text = rebase_links(moved.read_text(), path.parent, moved.parent)
            files.write_text(moved, _rewrite_links(text, moved.parent, mapping))
    for md in sorted(tree.root.rglob("*.md")):
        if md.resolve().is_relative_to(new):
            continue
        text = md.read_text()
        rewritten = _rewrite_links(text, md.parent, mapping)
        if rewritten != text:
            files.write_text(md, rewritten)
            touched.write(md)


def remove_fields(path, keys):
    front, rest = split_frontmatter(path.read_text())
    lines = [line for line in front.splitlines() if line.partition(":")[0].strip() not in keys]
    files.write_text(path, "---\n" + "\n".join(lines) + "\n---\n" + rest)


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
