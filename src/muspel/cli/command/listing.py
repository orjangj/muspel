"""`muspel list`: epics and issues in one table."""

from muspel.cli import output
from muspel.cli.option import SORT_HELP, TYPE_FILTER_HELP, command, json, list_filters
from muspel.listing import note_list


def register(top):
    p = command(top, "list", "list epics and issues in one table")
    p.add_argument("-p", "--project", help="only this project; every project by default")
    list_filters(p, SORT_HELP + "; any but rank mixes kinds", TYPE_FILTER_HELP + "; only issues")
    json(p)
    p.set_defaults(run=run)


def run(args, ctx):
    rows = note_list(
        ctx.tree, project=args.project, status=args.status, include_closed=args.all, sort=args.sort, types=args.type
    )
    output.print_rows(ctx, rows, args.json)
