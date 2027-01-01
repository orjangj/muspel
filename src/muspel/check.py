"""Validate the issue notes of a tree."""

import re
from dataclasses import dataclass
from pathlib import Path

from muspel.boundaries import findings as graph_findings
from muspel.boundaries import load as load_graph
from muspel.model import (
    EPIC,
    EVIDENCE,
    KEYS,
    PLANS,
    SHARED,
    STATUSES,
    TYPES,
    as_list,
    is_note_ref,
    is_one_line,
    parse_date,
    parse_note,
    section,
    unknown_key,
)
from muspel.render import MD_LINK
from muspel.repo import is_repo_id
from muspel.scoring import DERIVED, OLD_SCORE_KEYS, OLD_SCORE_VALUES
from muspel.tree import CONFIG_FILE, EVIDENCE_DIR, PROJECT_FILE
from muspel.upstream import GITHUB, shape_problem

# A line of a bug's Symptom that names the actual or the expected behaviour: "- Observed: …", "**Expected:** …".
ACTUAL = re.compile(r"^[\s*_-]*(observed|actual)\b", re.I | re.M)
EXPECTED = re.compile(r"^[\s*_-]*expected\b", re.I | re.M)
# A Done when that holds for any epic: "Every child is closed.", "All child issues are done".
CHILDREN_ONLY = re.compile(
    r"(every|all)( child)? (child|children|issues?|notes?)( are| is)? (filed or )?(closed|done)\.?", re.I
)


@dataclass
class Finding:
    path: Path
    level: str  # "error" or "warning"
    message: str

    def format(self, root):
        return f"{self.path.relative_to(root)}: {self.level}: {self.message}"


def _validate(issue, tree, today, projects, repos_of):
    m = issue.meta
    errors, warnings = [], []
    if "__error__" in m:
        errors.append(m["__error__"])
    errors += _title_errors(issue) + _id_errors(issue)
    known = {*KEYS, *OLD_SCORE_KEYS, "__error__"}
    warnings += [unknown_key(k, KEYS) for k in m if k not in known]

    kind = m.get("type")
    errors += _type_errors(m)

    if issue.status not in STATUSES:
        errors.append(f"status '{m.get('status')}' not in {STATUSES}")
    for key in ("since", "created"):
        if parse_date(m.get(key)) is None:
            errors.append(f"{key} '{m.get(key, '')}' must be a date, YYYY-MM-DD")

    score_errors, score_warnings = _score_findings(issue)
    errors += score_errors
    warnings += score_warnings

    if m.get("due") not in (None, "") and issue.due is None:
        errors.append(f"due '{m.get('due')}' must be a date, YYYY-MM-DD")
    elif issue.due and issue.inherited_due and issue.due > issue.inherited_due:
        warnings.append(f"due {issue.due} is after its epic's ({issue.inherited_due}); it is ranked by the epic's date")

    if (issue.is_open and issue.plan not in PLANS) or (issue.plan and issue.plan not in PLANS):
        errors.append(f"plan '{issue.plan}' not in {PLANS}")
    elif issue.is_draft and issue.plan != "backlog":
        errors.append(draft_plan_error(issue))

    project_errors, listed = _projects_errors(issue, projects)
    errors += project_errors
    errors += _parent_errors(issue)

    errors += _upstream_errors(m)
    known = set()
    for name in listed if issue.project == SHARED else [issue.project]:
        known |= {repo for repo in repos_of.get(name, []) if repo.startswith("github.com/")}
    for url in issue.upstream:
        match = GITHUB.match(url)
        repo = f"github.com/{match.group(1)}/{match.group(2)}" if match else None
        if repo and known and repo not in known:
            warnings.append(f"upstream link to {repo}, not a repo this project has or uses ({sorted(known)})")

    errors += _blocker_errors(issue, "issue")
    warnings += _blocked_by_later_plan(issue)
    warnings += _path_warnings(issue)

    if kind:  # a draft without a type says what it is first; its Done when comes with the type
        warnings += _outcome_warnings(issue, "bug" if kind == "bug" else "issue")
    if issue.status == "done" and not issue.outcome:
        warnings.append("done but no ## Outcome section")
    if issue.expired(today, tree.config.retention_days):
        days = tree.config.retention_days
        warnings.append(f"closed more than {days} days ago (expired); `muspel forge --prune` deletes it")
    return errors, warnings


def _score_findings(note):
    """(errors, warnings) for the score of an issue or epic: the inputs of its model, set together."""
    m, model, errors, warnings = note.meta, note.model, [], []
    errors += [f"`{k}` is from the old scoring; this realm scores with {model.name}" for k in OLD_SCORE_KEYS if k in m]
    raw = m.get("score")
    score = note.score
    if raw in OLD_SCORE_VALUES:
        errors.append(f"`score: {raw}` is from the old scoring; this realm scores with {model.name}")
    elif raw not in (None, "") and not isinstance(raw, dict):
        errors.append(f"score must hold the inputs of {model.name}, one per line below `score:`")
    else:
        stored = score.get(DERIVED)
        if note.is_open and stored not in (None, "") and stored != note.time_criticality:
            warnings.append(
                f"{DERIVED} {stored} is no longer read: it comes from the due date, which gives "
                f"{note.time_criticality}; set `due` with `muspel issue edit --due`, or drop it with `--score`"
            )
        for key, value in score.items():
            if key == DERIVED:
                continue
            if key not in model.inputs:
                errors.append(f"score has an unknown input '{key}'; {model.name} takes {model.together_text()}")
            elif value not in (None, "") and value not in model.inputs[key]:
                errors.append(f"{key} '{value}' must be {model.allowed_text(key)}")
    return errors, warnings


def _type_errors(m):
    """Errors in a note's type and subtype, and in the fields its type's rules (model.TYPES) leave empty or need."""
    kind = m.get("type")
    if kind in (None, ""):
        if m.get("status") not in ("open", "wontfix"):
            return ["a closed issue needs a type, unless it is closed as wontfix"]
        return [f"subtype '{m.get('subtype')}' needs a type"] if m.get("subtype") else []
    if kind not in TYPES:
        return [f"type '{kind}' not in {list(TYPES)}"]
    rules, errors = TYPES[kind], []
    if m.get("subtype") and m.get("subtype") not in rules.subtypes:
        allowed = list(rules.subtypes) or ["(empty)"]
        errors.append(f"subtype '{m.get('subtype')}' not allowed for {kind}; use {allowed}")
    evidence = m.get("evidence") or []
    if isinstance(evidence, list) and "assumed" in evidence:  # `assumed` was a level once; a hypothesis is a draft
        errors.append(
            "evidence `assumed` is gone: set what was checked with `muspel issue edit --evidence`, "
            f"one or more of {EVIDENCE}"
        )
    elif not isinstance(evidence, list) or any(v not in EVIDENCE for v in evidence):
        errors.append(f"evidence {evidence} must be a list of {EVIDENCE}")
    elif rules.evidence and not evidence:
        errors.append(f"a {kind} needs evidence")
    elif not rules.evidence and evidence:
        errors.append("evidence is for bugs only")
    if not rules.ranked and m.get("plan") not in (None, ""):
        errors.append(f"an {kind} has no plan")
    if not rules.parent and m.get("parent") not in (None, ""):
        errors.append(f"an {kind} has no parent")
    if not rules.blocked_by and m.get("blocked_by") not in (None, "", []):
        errors.append(f"an {kind} waits for nothing; give its children the blockers")
    return errors


def _projects_errors(note, projects):
    """(errors, projects listed) for the projects key: a shared note lists two or more, any other none or its own."""
    listed = note.meta.get("projects")
    if listed is not None and not isinstance(listed, list):
        return ["projects must be a list, like [api, web]"], []
    listed, errors = listed or [], []
    if note.project == SHARED:
        for name in listed:
            if name not in projects or name == SHARED:
                errors.append(f"unknown project '{name}'")
        if len(listed) == 1:
            errors.append(f"lists one project; it belongs in projects/{listed[0]}/issues/")
    elif listed and listed != [note.project]:
        errors.append(
            f"a note in projects/{note.project}/ lists only its own project, not {listed}; "
            f"one for several projects goes in projects/{SHARED}/issues/"
        )
    return errors, listed


def _parent_errors(note):
    """An issue's parent is a note in an issues folder: an epic, or an issue that `forge` warns should be one."""
    if not note.parent:
        return []
    target = note.link_target(note.parent)
    if target is None or not target.is_file():
        return [f"parent '{note.parent}' names no note; give a ref like api:3"]
    if target.parent.name != "issues":
        return [f"parent '{note.parent}' is not an epic note"]
    return []


def _outcome_warnings(note, kind):
    """Warnings for an open note that does not say what is true when it is done.

    A bug says it in its Symptom (the actual and the expected behaviour) and Trigger (a step that reproduces it);
    an issue or epic in `## Done when`. An epic's Done when must say more than that its children are closed.
    """
    if not note.is_open:
        return []
    if kind == "bug":
        warnings = []
        symptom = section(note.body, "Symptom")
        if not (ACTUAL.search(symptom) and EXPECTED.search(symptom)):
            warnings.append("`## Symptom` does not give the actual and the expected behaviour")
        if not section(note.body, "Trigger"):
            warnings.append("`## Trigger` is empty: give at least one step that reproduces the bug")
        return warnings
    done_when = section(note.body, "Done when")
    if not done_when:
        return ["no `## Done when`: say what is true when it is done"]
    if kind == "epic" and CHILDREN_ONLY.fullmatch(done_when):
        return ["`## Done when` only says every child is closed: say what is true at the end"]
    return []


def _repos_and_uses(meta):
    """The repos an issue of the project may link upstream: its own and the dependency repos it uses."""
    return [*meta["repos"], *meta["uses"]]


def is_url(text):
    return str(text).startswith(("https://", "http://"))


def _dated_errors(note, keys):
    """Errors in the keys, status and dates of an epic."""
    m = note.meta
    errors = [m["__error__"]] if "__error__" in m else []
    errors += _id_errors(note)
    if note.status not in STATUSES:
        errors.append(f"status '{m.get('status')}' not in {STATUSES}")
    for key in ("since", "created"):
        if parse_date(m.get(key)) is None:
            errors.append(f"{key} '{m.get(key, '')}' must be a date, YYYY-MM-DD")
    if m.get("due") not in (None, "") and parse_date(m.get("due")) is None:
        errors.append(f"due '{m.get('due')}' must be a date, YYYY-MM-DD")
    return errors


def _id_errors(note):
    if "id" not in note.meta or note.meta.get("id") in ("", None):
        return []  # forge numbers it; check warns
    if note.id is None:
        return [f"id '{note.meta.get('id')}' must be a whole number, at least 1"]
    return []


def _id_warnings(tree, metas):
    """A note with no id yet, a number used twice in one project, or one the project's counter would hand out
    again."""
    by_project, findings = {}, []
    for note in [*tree.issues(), *tree.epics()]:
        if note.meta.get("id") in (None, ""):
            findings.append(Finding(note.path, "warning", "no id yet; `muspel forge` gives it one"))
        elif note.id:
            by_project.setdefault(note.project, []).append(note)
    for project, notes in by_project.items():
        counts = {}
        for note in notes:
            counts[note.id] = counts.get(note.id, 0) + 1
        next_id = metas[project].get("next_id")
        for note in notes:
            if counts[note.id] > 1:
                findings.append(
                    Finding(note.path, "warning", f"id {note.id} is also used by another note in {project}")
                )
            if next_id and note.id >= next_id:
                message = f"id {note.id} is not below next_id {next_id} in {PROJECT_FILE}; a new note can take it"
                findings.append(Finding(note.path, "warning", message))
    return findings


def _title_errors(note):
    return [] if is_one_line(note.title) else [f"title must be one line without control characters: {note.title!r}"]


DRAFT_HINT = "give it a type and score"


def draft_plan_error(issue):
    """The error for a draft planned in now or next: it has no priority to rank it there."""
    return f"a draft stays in the backlog until it is ranked; set its {', '.join(issue.missing)} first, then plan it"


def _blocked_by_draft(note, drafts):
    """Warnings for an open issue that waits for a draft: the draft needs a type and score before the work
    can go. drafts: the resolved paths of the realm's drafts."""
    if not note.is_open:
        return []
    return [
        Finding(note.path, "warning", f"blocked by '{b}', which is a draft; {DRAFT_HINT}, or drop the blocker")
        for b in note.blocked_by
        if note.link_target(b) in drafts
    ]


def validate_epic(epic, projects=()):
    """Errors in an epic: an issue of type epic, with the fields its rules leave empty. projects: the realm's, for a
    shared epic's projects."""
    errors = _title_errors(epic) + _dated_errors(epic, KEYS) + _type_errors(epic.meta)
    errors += _projects_errors(epic, projects or [epic.project])[0]
    errors += _score_findings(epic)[0]
    return errors + _upstream_errors(epic.meta)


def _upstream_errors(meta):
    """Errors in an issue's or epic's `upstream`: a list of URLs, or one URL as before it was a list. A link on a
    tracker muspel reads has the shape that tracker's reader takes."""
    value = meta.get("upstream")
    if value in (None, ""):
        return []
    if not isinstance(value, (list, str)):
        return [f"upstream '{value}' must be a list of URLs"]
    errors = []
    for url in map(str, as_list("upstream", value)):
        if not is_url(url):
            errors.append(f"upstream '{url}' is not a URL")
        elif shape_problem(url):
            errors.append(f"upstream '{url}' {shape_problem(url)}")
    return errors


def _blocker_errors(note, kind):
    """Errors in the blocked_by of an issue: a list of refs like `api:3`, or paths relative to the note as written
    before refs, and URLs."""
    errors = []
    blockers = note.meta.get("blocked_by")
    if blockers not in (None, "") and not isinstance(blockers, list):
        errors.append("blocked_by must be a list of refs or URLs, like [api:3, https://…]")
    for blocker in note.blocked_by:
        if is_url(blocker):
            if shape_problem(blocker):
                errors.append(f"blocked_by '{blocker}' {shape_problem(blocker)}")
            continue
        target = note.link_target(blocker)
        if target == note.path.resolve():
            errors.append(f"this {kind} cannot be blocked by itself")
        elif target is None or not target.is_file():
            errors.append(f"blocked_by '{blocker}' names no note; give a ref like api:3, or a URL")
    return errors


def _path_warnings(note):
    """Warnings for a `parent` or `blocked_by` value written as a path to a note, as before refs: `forge` rewrites
    it as the note's ref."""
    paths = {path: ref for ref, path in note.refs.items()}
    warnings = []
    for key, value in [("parent", note.parent), *(("blocked_by", b) for b in note.blocked_by)]:
        target = note.link_target(value) if value and not is_note_ref(value) else None
        if target is None or not target.is_file():
            continue
        ref = paths.get(target)
        fix = f"write its ref {ref}" if ref else "it has no id yet"
        warnings.append(f"{key} '{value}' is a path; {fix}, or run `muspel forge`, which writes refs")
    return warnings


def _blocked_by_later_plan(issue):
    """Warnings for an open issue whose open issue blockers are planned for a later section."""
    if not (issue.is_open and issue.plan in PLANS):
        return []
    later = PLANS[PLANS.index(issue.plan) + 1 :]
    warnings = []
    for blocker in issue.blocked_by:
        target = issue.link_target(blocker)
        if target is None or not target.is_file() or target.parent.name != "issues":
            continue
        meta = parse_note(target.read_text(encoding="utf-8"))[0] or {}
        if meta.get("status") == "open" and meta.get("plan") in later:
            warnings.append(f"in {issue.plan} but blocked by '{blocker}', planned for {meta['plan']}")
    return warnings


def _cycle_errors(notes):
    """One error on each open issue in a cycle of blocked_by links between open notes: such notes wait for
    each other forever, and no priority can pass along the cycle."""
    by_path = {n.path.resolve(): n for n in notes if n.is_open}
    edges = {
        path: [t for b in n.blocked_by if (t := n.link_target(b)) in by_path and t != path]
        for path, n in by_path.items()
    }
    found, done = [], set()
    for start in edges:
        stack, on_path = [(start, iter(edges[start]))], [start]
        while stack:
            node, children = stack[-1]
            child = next(children, None)
            if child is None:
                stack.pop()
                on_path.pop()
                done.add(node)
            elif child in on_path:
                cycle = on_path[on_path.index(child) :]
                names = " -> ".join(p.name for p in [*cycle, child])
                found += [Finding(by_path[p].path, "error", f"blocked_by forms a cycle: {names}") for p in cycle]
            elif child not in done:
                stack.append((child, iter(edges[child])))
                on_path.append(child)
    return list({(f.path, f.message): f for f in found}.values())


def _issue_parent_warnings(tree):
    """One warning on each issue that other issues name as parent: an issue's parent is an epic."""
    children, epics = {}, {e.path.resolve() for e in tree.epics()}
    for issue in tree.issues():
        if issue.parent:
            target = issue.link_target(issue.parent)
            if target is not None and target.is_file() and target.parent.name == "issues" and target not in epics:
                children[target] = children.get(target, 0) + 1
    return [
        Finding(
            path,
            "warning",
            f"parent of {count} issue{'s' if count != 1 else ''}; an issue's parent is an epic: "
            f"run `muspel issue edit {path.relative_to(tree.root)} --type epic`",
        )
        for path, count in sorted(children.items())
    ]


# Fenced blocks and inline code: a link written there is an example, not a link.
CODE = re.compile(r"^```.*?^```|`[^`\n]*`", re.M | re.S)


def _broken_links(note_path, root):
    """Warnings for relative links in a note to files inside the tree that do not exist: notes, evidence and
    references. URLs and links that leave the tree are not checked: muspel stays inside its tree."""
    found = []
    prose = CODE.sub("", note_path.read_text(encoding="utf-8"))
    for target in dict.fromkeys(m.group(1).split("#")[0] for m in MD_LINK.finditer(prose)):
        if not target or "://" in target or target.startswith(("/", "mailto:")):
            continue
        resolved = (note_path.parent / target).resolve()
        if resolved.is_relative_to(root) and not resolved.exists():
            found.append(Finding(note_path, "warning", f"links to {target}, which does not exist"))
    return found


OWNED = re.compile(r"(\d+)-")


def _evidence_warnings(tree, name):
    """Warnings for folders in a project's evidence/ named `<id>-<topic>` whose id is no note of the project. A
    folder without an id holds evidence that no single note owns."""
    folder = tree.project_dir(name) / EVIDENCE_DIR
    if not folder.is_dir():
        return []
    ids = {note.id for note in [*tree.issues(), *tree.epics()] if note.project == name}
    found = []
    for entry in sorted(folder.iterdir()):
        match = OWNED.match(entry.name)
        if entry.is_dir() and match and int(match.group(1)) not in ids:
            message = f"names note {match.group(1)}, which {name} does not have; rename it or delete it"
            found.append(Finding(entry, "warning", message))
    return found


def check_tree(tree, today):
    projects = tree.projects()
    metas = {name: tree.project_meta(name) for name in projects}
    repos_of = {name: meta["repos"] for name, meta in metas.items()}
    linkable = {name: _repos_and_uses(meta) for name, meta in metas.items()}
    findings = []
    for issue in tree.issues():
        errors, warnings = _validate(issue, tree, today, projects, linkable)
        issue.errors, issue.warnings = errors, warnings
        findings += [Finding(issue.path, "error", e) for e in errors]
        findings += [Finding(issue.path, "warning", w) for w in warnings]
    findings += [Finding(p, "warning", "no frontmatter; not an issue yet") for p in tree.unmigrated()]
    findings += _issue_parent_warnings(tree)
    findings += _cycle_errors(tree.issues())
    for epic in tree.epics():
        findings += [Finding(epic.path, "error", e) for e in validate_epic(epic, projects)]
        known = {*KEYS, "__error__"}
        findings += [Finding(epic.path, "warning", unknown_key(k, KEYS)) for k in epic.meta if k not in known]
        findings += [Finding(epic.path, "warning", w) for w in _outcome_warnings(epic, "epic")]
        if epic.status == "done" and not section(epic.body, "Outcome"):
            findings.append(Finding(epic.path, "warning", "done but no ## Outcome section"))
    findings += [
        Finding(p, "error", f"epics live in issues/ as `type: {EPIC}`; move this realm with scripts/migrate_realm.py")
        for p in tree.old_epic_files()
    ]
    findings += [
        Finding(p, "error", "drafts live in issues/ as open issues; move this realm with scripts/migrate_realm.py")
        for p in tree.old_draft_files()
    ]
    findings += [
        Finding(p, "error", "todos are tasks in issues/ now; move this realm with scripts/migrate_realm.py")
        for p in tree.old_todo_files()
    ]
    drafts = {n.path.resolve() for n in tree.drafts()}
    for note in tree.issues():
        findings += _blocked_by_draft(note, drafts)
    findings += _id_warnings(tree, metas)
    root = tree.root.resolve()
    for note in [*tree.issues(), *tree.epics()]:
        findings += _broken_links(note.path, root)
    for name in projects:
        project_file = tree.project_dir(name) / PROJECT_FILE
        findings += _evidence_warnings(tree, name)
        findings += [Finding(project_file, "error", problem) for problem in metas[name]["problems"]]
        findings += [Finding(project_file, "warning", warning) for warning in metas[name]["warnings"]]
        findings += [
            Finding(project_file, "warning", f"repo '{repo}' does not start with a host name like github.com")
            for repo in repos_of[name]
            if not is_repo_id(repo)
        ]
    findings += [Finding(folder, "warning", f"no {PROJECT_FILE}; not a project") for folder in tree.not_projects()]
    findings += [Finding(tree.root / CONFIG_FILE, "error", problem) for problem in tree.config.problems]
    findings += [Finding(path, level, message) for path, level, message in graph_findings(load_graph(tree))]
    return findings


def validate_issue(issue, tree, today):
    """(errors, warnings) for one issue."""
    projects = tree.projects()
    repos_of = {name: _repos_and_uses(tree.project_meta(name)) for name in projects}
    return _validate(issue, tree, today, projects, repos_of)
