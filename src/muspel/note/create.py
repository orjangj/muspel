"""Write a new note: an issue or an epic, with the project's next id, a file name from its title and the
body of its template."""

import re
from pathlib import Path

from muspel import files, frontmatter
from muspel.check import validate_epic, validate_issue
from muspel.errors import MuspelError
from muspel.model import (
    EPIC,
    PLANS,
    TYPES,
    Epic,
    Issue,
    new_meta,
    parse_date,
)
from muspel.note.edit import (
    NEEDS_EVIDENCE,
    blocker,
    refuse_added,
    require_one_line,
    score_block,
    set_note_fields,
    type_and_subtype,
)
from muspel.note.refs import project_notes, resolve_note
from muspel.projects import set_fields
from muspel.repo import checkout_repo
from muspel.tree import (
    PROJECT_FILE,
)

BUILTIN_TEMPLATES = {
    "bug": ["Symptom", "Trigger", "Mechanism", "Fix direction", "Scope", "Open questions", "Verification"],
    "feature": ["Problem", "Proposal", "Scope", "Open questions", "Done when"],
    "task": ["Goal", "Steps", "Done when"],
}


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
    front, rest = frontmatter.split(text)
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
        return _strip_template(Path(template).read_text(encoding="utf-8"))
    repo_template = _repo_template(tree, project, kind, cwd)
    if repo_template is not None:
        return _strip_template(repo_template.read_text(encoding="utf-8"))
    configured = (tree.config.templates or {}).get(kind)
    if configured:
        path = tree.root / configured
        if not path.is_file():
            raise MuspelError(f"muspel.toml: template {configured} does not exist")
        return _strip_template(path.read_text(encoding="utf-8"))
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
    evidence=(),
):
    """kind: a type or subtype, or empty for a draft. scores: inputs of the realm's scoring model, by name. A score
    the model refuses writes no note. due: the date the work is due, YYYY-MM-DD. evidence: the levels a bug has,
    which it needs; other types take none."""
    require_one_line("title", title)
    if due and parse_date(due) is None:
        raise MuspelError(f"due '{due}' must be a date, YYYY-MM-DD")
    tree.require_project(project)
    kind, subtype = type_and_subtype(kind)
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
        parent=resolve_note(tree, parent, cwd or tree.root).ref if parent else "",
        blocked_by=[blocker(tree, b, cwd or tree.root) for b in blocked_by],
    )
    # a draft without a type has no template: its text is left to the writer
    body = template_body(tree, project, kind, template=template, cwd=cwd) if kind or template else ""
    if scores:
        _check_new_score(tree, project, title, path, meta, body, today, scores)
        meta["score"] = score_block(tree.config.model, {}, scores)
    text = f"# {title}\n\n{body.rstrip()}\n" if body.strip() else f"# {title}\n"
    files.write_text(path, f"{frontmatter.dump(meta)}\n{text}")
    take_ids(tree, project, number + 1)
    return path


def _new_place(tree, project, folder, title, today):
    """(id, path, created) of a new note in folder: the next id of the project."""
    number = next_id(tree, project)
    return number, _new_note_path(folder, title, number), today.isoformat()


def _check_new_score(tree, project, title, path, meta, body, today, scores):
    """Raise on the errors the score adds to the new note, before anything is written."""

    def errors(score):
        meta_with = {**meta, "score": score}
        issue = Issue(path=path, project=project, title=title, meta=meta_with, body=body, model=tree.config.model)
        return validate_issue(issue, tree, today)[0]

    refuse_added(errors(""), errors(score_block(tree.config.model, {}, scores)))


def _new_note_path(folder, title, number):
    return free_path(folder / f"{number}-{slugify(title)}.md")


def free_path(path):
    """path, or the first of path-2, path-3, ... that does not exist."""
    free, n = path, 1
    while free.exists():
        n += 1
        free = path.with_name(f"{path.stem}-{n}{path.suffix}")
    return free


def next_id(tree, project):
    """The number the project's next note gets: its stored next_id, or past its highest id when that is higher."""
    stored = tree.project_meta(project).get("next_id") or 1
    return max(stored, max((n.id for n in project_notes(tree, project) if n.id), default=0) + 1)


def take_ids(tree, project, next_id):
    set_fields(tree.project_dir(project) / PROJECT_FILE, {"next_id": next_id})


def set_id(path, number):
    set_note_fields(path, {"id": number})


def new_epic(tree, project, title, today, due="", scores=None):
    """scores: the epic's score inputs, by name."""
    tree.require_project(project)
    folder = tree.project_dir(project) / "issues"
    number, path, created = _new_place(tree, project, folder, title, today)
    score = score_block(TYPES[EPIC].model, {}, scores or {})
    meta = new_meta(
        id=number, type=EPIC, status="open", since=today.isoformat(), created=created, due=due or "", score=score
    )
    refuse_added((), validate_epic(Epic(path=path, project=project, title=title, meta=meta, body="", today=today)))
    body = "## Goal\n\n## Done when"
    files.write_text(path, f"{frontmatter.dump(meta)}\n# {title}\n\n{body}\n")
    take_ids(tree, project, number + 1)
    return path


def new_note(tree, project, kind, title, today, **options):
    """A new epic for kind epic, which takes only due and scores, or else a new issue (new_issue)."""
    if kind == EPIC:
        if options.get("parent") or options.get("blocked_by") or options.get("template"):
            raise MuspelError(
                "an epic has no parent, blockers or template; leave out --parent, --blocked-by and --template"
            )
        return new_epic(tree, project, title, today, due=options.get("due") or "", scores=options.get("scores"))
    return new_issue(tree, project, kind, title, today=today, **options)
