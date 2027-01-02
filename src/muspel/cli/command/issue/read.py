"""`issue show`, `list` and `search`: print notes and find them."""

from muspel.cli import output
from muspel.cli.option import AT_HELP, ISSUE_HELP, command, json, list_filters
from muspel.errors import MuspelError
from muspel.listing import epic_list, issue_list, rows_of, search_issues
from muspel.model import EPIC, PLANS, Epic
from muspel.note.refs import resolve_note
from muspel.restore import show_at

PARENT_FILTER_HELP = "only the children of this epic: an id like api:4, a rank like api:epics:1, or a note path"


def register(sub):
    p = command(sub, "show", "print issue notes")
    p.add_argument("issues", nargs="+", metavar="issue", help=ISSUE_HELP)
    p.add_argument("--path", action="store_true", help="print only the path")
    p.add_argument("--at", metavar="WHEN", help=AT_HELP + "; it also finds a note deleted since")
    p.set_defaults(run=_show)

    p = command(sub, "list", "list issues; with --type epic, the epics with their progress")
    p.add_argument("-p", "--project")
    p.add_argument("--plan", choices=PLANS)
    list_filters(p)
    p.add_argument("--parent", metavar="EPIC", help=PARENT_FILTER_HELP)
    p.add_argument("--children", action="store_true", help="with --type epic: list each epic's issues below it")
    p.add_argument("--paths", action="store_true", help="add a column with each note's path")
    json(p)
    p.set_defaults(run=_list)

    p = command(sub, "search", "find issues whose title or body contains a text")
    p.add_argument("text")
    json(p)
    p.set_defaults(run=_search)


def _show(args, ctx):
    for arg in args.issues:
        if args.at:
            path, sha, day, text = show_at(ctx.tree, arg, args.at, ctx.cwd)
            print(path if args.path else f"{path} at {sha[:7]} {day}\n\n{text}")
        else:
            path = resolve_note(ctx.tree, arg, ctx.cwd).path
            print(path if args.path else f"{path}\n\n{path.read_text(encoding='utf-8')}")


def _list(args, ctx):
    """The issues the filters keep; with --type epic, the epics alone, each with its children when asked."""
    tree = ctx.tree
    if EPIC not in (args.type or []):
        if args.children:
            raise MuspelError("--children lists the children of epics; give it with --type epic")
        parent = resolve_note(tree, args.parent, ctx.cwd, kind=Epic).path if args.parent else None
        rows = issue_list(
            tree,
            project=args.project,
            plan=args.plan,
            status=args.status,
            include_closed=args.all,
            types=args.type,
            parent=parent,
            sort=args.sort,
        )
    elif args.type != [EPIC] or args.plan or args.parent:
        raise MuspelError("--type epic lists the epics alone; leave out other types, --plan and --parent")
    else:
        rows = epic_list(
            tree,
            project=args.project,
            status=args.status,
            include_closed=args.all,
            children=args.children,
            sort=args.sort,
        )
    output.print_rows(ctx, rows, args.json, paths=args.paths)


def _search(args, ctx):
    output.print_rows(ctx, rows_of(ctx.tree, search_issues(ctx.tree, args.text)), args.json)
