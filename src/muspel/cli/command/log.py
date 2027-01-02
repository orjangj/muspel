"""`muspel log`: the realm's snapshots, newest first."""

from muspel.cli import output
from muspel.cli.option import LOG_ALL_HELP, command, json
from muspel.snapshot_log import check_since, realm_log


def register(top):
    p = command(top, "log", "list the realm's snapshots, newest first, folding runs of small ones")
    p.add_argument("-p", "--project", help="only snapshots that touched this project")
    p.add_argument("--since", metavar="YYYY-MM-DD")
    p.add_argument("--all", action="store_true", help=LOG_ALL_HELP)
    json(p)
    p.set_defaults(run=run)


def run(args, ctx):
    entries = realm_log(ctx.tree, project=args.project, since=check_since(args.since), every=args.all)
    output.print_log(ctx.tree, entries, args.json)
