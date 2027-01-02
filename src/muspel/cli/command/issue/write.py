"""`issue new`, `edit`, `close` and `reopen`: write a note and change its fields and status."""

from muspel.cli import output
from muspel.cli.option import (
    DUE_HELP,
    ISSUE_HELP,
    NEW_TYPES,
    PARENT_HELP,
    SCORE_HELP,
    WRITTEN_HELP,
    command,
    evidence,
    issue,
    json,
    names,
    score,
)
from muspel.errors import MuspelError
from muspel.model import EVIDENCE, PLANS, Epic
from muspel.note.create import new_note
from muspel.note.edit import NothingToChange, close_note, edit_note, reopen_note
from muspel.note.move import retitle
from muspel.note.refs import resolve_note
from muspel.projects import which_project
from muspel.render import epic_children, unblocked_by

PROJECT_HELP = "the project (default: the project of the current checkout)"
BLOCKER_HELP = "an issue it waits for (a reference or a path) or a URL; repeatable"
LIST_OPTIONS = ("evidence", "upstream", "blocked_by", "projects")


def register(sub):
    p = command(sub, "new", "write a new issue note and print its path; without a type or score it is a draft")
    p.add_argument("title")
    p.add_argument(
        "--type",
        choices=NEW_TYPES,
        metavar="TYPE",
        help=f"one of {', '.join(NEW_TYPES)}; a subtype sets its type too. Leave out for a draft",
    )
    p.add_argument("-p", "--project", help=PROJECT_HELP)
    p.add_argument("--template", metavar="FILE")
    p.add_argument("--parent", metavar="EPIC", help=PARENT_HELP)
    p.add_argument("--blocked-by", action="append", default=[], metavar="NOTE|URL", help=BLOCKER_HELP)
    score(p)
    p.add_argument("--due", metavar="YYYY-MM-DD", help=DUE_HELP)
    evidence(p, f"one or more of {EVIDENCE}; a bug needs it")
    json(p, WRITTEN_HELP)
    p.set_defaults(run=_new)

    p = command(sub, "edit", "change frontmatter fields; validated before anything is written")
    issue(p)
    score(p, SCORE_HELP + "; NAME= clears it")
    p.add_argument(
        "--type",
        choices=NEW_TYPES,
        metavar="TYPE",
        help=f"one of {', '.join(NEW_TYPES)}; a subtype sets its type too, and epic makes the issue an epic in place",
    )
    p.add_argument("--plan", choices=PLANS, help="the roadmap section; a draft stays in the backlog")
    p.add_argument("--due", metavar="YYYY-MM-DD", help=DUE_HELP + "; '' to clear")
    p.add_argument("--subtype", help="feature: new, enhancement; task: maintenance, investigation; '' to clear")
    p.add_argument("--parent", metavar="EPIC", help=PARENT_HELP + "; '' to clear")
    lists = p.add_argument_group(
        "list options", "each is repeatable and replaces its list, or with --append or --remove edits it; '' clears it"
    )
    evidence(lists, f"one or more of {EVIDENCE}")
    lists.add_argument("--upstream", action="append", metavar="URL", help="an issue or pull request tracking the work")
    lists.add_argument("--blocked-by", action="append", metavar="NOTE|URL", help="a note or URL it waits for")
    lists.add_argument(
        "--projects", action="append", type=names, metavar="P[,P]", help="for an issue in shared: a project it affects"
    )
    mode = lists.add_mutually_exclusive_group()
    mode.add_argument("--append", dest="list_mode", action="store_const", const="append", help="add to the lists")
    mode.add_argument("--remove", dest="list_mode", action="store_const", const="remove", help="drop from the lists")
    p.add_argument("--title", help="set the heading and rename the file to match, rewriting links to it")
    p.add_argument("--keep-name", action="store_true", help="with --title: keep the file name")
    json(p, WRITTEN_HELP)
    p.set_defaults(run=_edit)

    p = command(
        sub, "close", "close an issue: set status and since, add an Outcome section; for an epic, list open children"
    )
    issue(p)
    p.add_argument("--wontfix", action="store_true", help="close as won't fix, without an Outcome section")
    json(p, "print the path, every file written, and the issues it unblocks or the epic's open children")
    p.set_defaults(run=_close)

    p = command(sub, "reopen", "reopen a closed issue")
    issue(p, ISSUE_HELP)
    json(p, WRITTEN_HELP)
    p.set_defaults(run=_reopen)


def _new(args, ctx):
    project = args.project or which_project(ctx.tree, ctx.cwd, config_home=ctx.config_home)
    if project is None:
        raise MuspelError("no project given (-p), and this folder is not linked to a project")
    path = new_note(
        ctx.tree,
        project,
        args.type or "",
        args.title,
        ctx.today,
        template=args.template,
        cwd=ctx.cwd,
        blocked_by=args.blocked_by,
        parent=args.parent,
        scores=dict(args.score),
        due=args.due,
        evidence=[v for values in args.evidence or [] for v in values],
    )
    output.print_written(ctx, args.json, path)


def _edit(args, ctx):
    """Change the fields, then the title, so the rename takes the file the edits wrote. With --title alone there
    are no fields to change, and that is fine."""
    tree = ctx.tree
    note = resolve_note(tree, args.issue, ctx.cwd)
    fields = {key: getattr(args, key) for key in ("type", "subtype", "due", "plan", "parent")}
    try:
        edit_note(
            tree,
            note,
            ctx.today,
            fields=fields,
            lists=_list_values(args),
            mode=args.list_mode,
            cwd=ctx.cwd,
            scores=dict(args.score),
        )
    except NothingToChange:
        if args.title is None:
            raise
    note = resolve_note(tree, str(note.path), ctx.cwd)
    path = note.path
    if args.title is not None:
        path = retitle(tree, note, args.title, keep_name=args.keep_name)
    output.print_written(ctx, args.json, path)


def _list_values(args):
    """The values of each list option given, by key: repeated options and comma lists in one list, '' left out."""
    values = {}
    for key in LIST_OPTIONS:
        given = getattr(args, key)
        if given is not None:
            flat = [v for item in given for v in (item if isinstance(item, list) else [item])]
            values[key] = [v for v in flat if v]
    return values


def _close(args, ctx):
    """Close the note, then name the issues it unblocks, or for an epic its children still open."""
    tree = ctx.tree
    note = resolve_note(tree, args.issue, ctx.cwd)
    close_note(note, ctx.today, wontfix=args.wontfix)
    if isinstance(note, Epic):
        listed = [c for c in epic_children(note.path, tree.issues()) if c.is_open]
        key, line = "open_children", "is still open"
    else:
        listed, key, line = unblocked_by(tree, note.path), "unblocked", "unblocked"
    output.print_written(ctx, args.json, note.path, **{key: [str(n.path) for n in listed]})
    if not args.json:
        for other in listed:
            print(f'{other.project}: "{other.title}" {line}')


def _reopen(args, ctx):
    note = resolve_note(ctx.tree, args.issue, ctx.cwd)
    reopen_note(note, ctx.today)
    output.print_written(ctx, args.json, note.path)
