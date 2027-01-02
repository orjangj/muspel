"""Change a note's frontmatter in place: its fields, score, status and type. Every change writes the whole
frontmatter in the format and checks that it adds no error."""

import re
from dataclasses import replace

from muspel import files, frontmatter
from muspel.check import validate_epic, validate_issue
from muspel.errors import MuspelError
from muspel.model import (
    EPIC,
    EVIDENCE,
    FIELDS,
    PLANS,
    RANKED_TYPES,
    SUBTYPE_TO_TYPE,
    TYPES,
    Epic,
    Issue,
    as_list,
    format_meta,
    is_one_line,
    new_meta,
)
from muspel.note.refs import resolve_note
from muspel.scoring import DERIVED


class NothingToChange(MuspelError):
    """An edit that was given no field to change."""


def edit_note(tree, note, today, fields=None, lists=None, mode=None, cwd=None, scores=None):
    """Edit an issue or epic as `issue edit` does. An epic takes only its due date and score; type epic makes an
    issue an epic in place; any other edit changes the issue's fields. fields: type, subtype, due, plan and parent,
    None when not given, parent '' to clear it; lists: the list fields given; mode: how lists change, None for
    replace. Raises NothingToChange when nothing is given."""
    fields = {k: v for k, v in (fields or {}).items() if v is not None}
    lists, scores = lists or {}, scores or {}
    issue_only = [k for k in ("subtype", "parent") if k in fields] + list(lists) + (["list_mode"] if mode else [])
    issue_only += ["plan"] if "plan" in fields else []
    if isinstance(note, Epic):
        if fields.get("type", EPIC) != EPIC:
            raise MuspelError("an epic stays an epic; write a new issue for work of its own")
        if issue_only:
            raise MuspelError("an epic takes only --due, --score and --title")
        return edit_epic(note, due=fields.get("due"), scores=scores)
    if fields.get("type") == EPIC:
        if issue_only:
            option = issue_only[0].replace("_", "-")
            raise MuspelError(f"--type epic takes only --due, --score and --title; leave out --{option}")
        return epic_from_issue(tree, note, today, scores=scores, due=fields.get("due"))
    parent = fields.pop("parent", None)
    if parent == "":
        fields["parent"], parent = "", None
    return edit_issue(
        tree, note, today, updates=fields, parent=parent, lists=lists, mode=mode or "replace", cwd=cwd, scores=scores
    )


def score_block(model, current, scores):
    """The score block after setting scores over current: the model's non-empty inputs, in its order, or ""."""
    score = dict(current)
    for name, value in scores.items():
        if name == DERIVED and value not in (None, ""):
            raise MuspelError(f"{name} comes from the due date; set it with --due YYYY-MM-DD")
        if name not in model.inputs:
            raise MuspelError(f"{model.name} has no input '{name}'; its inputs are {', '.join(model.inputs)}")
        score[name] = value
    return {k: score[k] for k in model.inputs if score.get(k) not in (None, "")} or ""


def require_one_line(name, text):
    if not is_one_line(text):
        raise MuspelError(f"{name} must be one line without control characters: {text!r}")


def blocker(tree, arg, cwd):
    """How `blocked_by` names arg: a URL as it is, a note by its ref."""
    require_one_line("blocked_by", arg)
    return arg if "://" in arg else resolve_note(tree, arg, cwd).ref


def set_note_fields(path, updates, rest=None):
    """Set frontmatter keys of the note at path and write its whole frontmatter in the format (model.format_meta).
    Each key it drops, because the format has no such key, is recorded with files.dropped. rest: a function that
    changes the text below the frontmatter in the same write."""
    meta, body = frontmatter.parse(path.read_text(encoding="utf-8"))
    if meta is None:
        raise MuspelError(f"{path} has no frontmatter")
    if "__error__" in meta:
        raise MuspelError(f"{path}: {meta['__error__']}; fix the frontmatter first")
    meta, dropped = format_meta({**meta, **updates})
    for key in dropped:
        files.dropped(path, key)
    files.write_text(path, frontmatter.dump(meta) + (rest(body) if rest else body))


def refuse_added(before, after):
    """Refuse a change, naming the errors it adds: those in after that before does not hold. Errors a note already
    had do not block an edit that leaves them."""
    added = [e for e in after if e not in before]
    if added:
        raise MuspelError("; ".join(added))


def close_note(note, today, wontfix=False):
    """Close an issue or epic: done with an empty Outcome section, or wontfix. A note with no type closes only as
    wontfix."""
    if not note.is_open:
        raise MuspelError(f"{note.path.name} is already {note.status}")
    if not note.meta.get("type") and not wontfix:
        name = note.ref or note.path
        raise MuspelError(
            f"{note.path.name} has no type; set one with `muspel issue edit {name} --type <type>` first, "
            "or close it with --wontfix"
        )
    updates = {"status": "wontfix" if wontfix else "done", "since": today.isoformat()}
    set_note_fields(note.path, updates, rest=None if wontfix else _with_outcome)


def _with_outcome(text):
    """text with an empty `## Outcome` section at its end, unless it has one."""
    if re.search(r"^## Outcome\s*$", text, re.M):
        return text
    return text.rstrip("\n") + "\n\n## Outcome\n\n"


def reopen_note(note, today):
    """Reopen an issue or epic. An issue without a plan goes to the backlog; an epic is never planned."""
    if note.is_open:
        raise MuspelError(f"{note.path.name} is already open")
    updates = {"status": "open", "since": today.isoformat()}
    if isinstance(note, Issue) and note.plan not in PLANS:
        updates["plan"] = "backlog"
    set_note_fields(note.path, updates)


LIST_MODES = ("replace", "append", "remove")


def edit_issue(tree, issue, today, updates=None, parent=None, lists=None, mode="replace", cwd=None, scores=None):
    """Change frontmatter fields. Validates the result first; writes nothing when the edit adds an error.
    lists: values for list keys (upstream, blocked_by, evidence, projects), by key; mode says whether they replace
    each list (an empty list clears it), are appended to it or are removed from it. scores: inputs of the tree's
    scoring model, by name; an empty value clears one."""
    updates = dict(updates or {})
    lists = dict(lists or {})
    if mode != "replace" and not lists:
        raise MuspelError(f"--{mode} needs a list option: --upstream, --blocked-by, --evidence or --projects")
    if "blocked_by" in lists:
        lists["blocked_by"] = [blocker(tree, b, cwd or tree.root) for b in lists["blocked_by"]]
    for key, values in lists.items():
        updates[key] = _edit_list(key, as_list(key, issue.meta.get(key)), values, mode)
    if "type" in updates:
        new_type, subtype = type_and_subtype(updates["type"])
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
        updates["score"] = score_block(model, issue.score, scores)
    if parent is not None:
        target = resolve_note(tree, parent, cwd or tree.root)
        if target.path.resolve() == issue.path.resolve():
            raise MuspelError("an issue cannot be its own parent")
        updates["parent"] = target.ref
    if not updates:
        raise NothingToChange("nothing to change; see `muspel issue edit --help`")
    before = validate_issue(issue, tree, today)[0]
    meta = {**issue.meta, **updates}
    changed = replace(issue, meta=meta, errors=[], warnings=[])
    if changed.is_draft and not issue.is_draft and changed.plan != "backlog":
        cleared = ", ".join(changed.missing)
        raise MuspelError(
            f"clearing {cleared} makes this issue a draft, and a draft stays in the backlog; "
            f"move it there first: `muspel issue edit {issue.ref or issue.path.name} --plan backlog`"
        )
    refuse_added(before, validate_issue(changed, tree, today)[0])
    set_note_fields(issue.path, updates)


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


def edit_epic(epic, due=None, scores=None):
    """Change an epic's due date, '' to clear it, and its score inputs, by name; an empty value clears one."""
    updates = {}
    if due is not None:
        updates["due"] = due
    if scores:
        updates["score"] = score_block(epic.model, epic.score, scores)
    if not updates:
        raise NothingToChange("nothing to change; see `muspel issue edit --help`")
    refuse_added(validate_epic(epic), validate_epic(replace(epic, meta={**epic.meta, **updates})))
    set_note_fields(epic.path, updates)


def epic_from_issue(tree, issue, today, scores=None, due=None):
    """Turn an issue that groups others into an epic, in place: its type becomes epic and the fields an epic leaves
    empty are cleared (subtype, evidence, plan, score, blocked_by). The file stays, so its children and links still
    point at it. scores: the epic's score inputs, by name; due: its due date, when given. Validated before anything
    is written."""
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
        before = validate_epic(epic)
        meta |= {"score": score_block(TYPES[EPIC].model, {}, scores or {})} | ({"due": due} if due is not None else {})
        refuse_added(before, validate_epic(replace(epic, meta=meta)))
    set_note_fields(issue.path, meta)
    return issue.path


NEEDS_EVIDENCE = (
    f"a bug needs --evidence, one or more of {', '.join(EVIDENCE)}; "
    "write a hypothesis as a draft instead, without --type"
)


def type_and_subtype(kind):
    """(type, subtype) for a type or subtype name; ("", "") for none, which makes a draft."""
    if not kind:
        return "", ""
    if kind in RANKED_TYPES:
        return kind, ""
    if kind in SUBTYPE_TO_TYPE:
        return SUBTYPE_TO_TYPE[kind], kind
    raise MuspelError(f"type '{kind}' must be one of {RANKED_TYPES} or {list(SUBTYPE_TO_TYPE)}")
