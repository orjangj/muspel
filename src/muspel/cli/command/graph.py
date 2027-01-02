"""`muspel graph`: walk the boundaries, down to what a change reaches or up to what a participant relies on."""

import sys

from muspel import graph
from muspel.cli import output
from muspel.cli.option import actions, command, json
from muspel.errors import MuspelError
from muspel.render import text_table

COLUMNS = ["DEPTH", "PARTICIPANT", "CLASS", "PATH"]


def register(top):
    sub = actions(command(top, "graph", "walk the boundaries: what a change reaches, what a participant relies on"))
    for name, text in (
        ("consumers", "list what a change in a participant or on a boundary reaches, all the way down"),
        ("providers", "list what a participant relies on, all the way up"),
    ):
        p = command(sub, name, text)
        p.add_argument("participant", nargs="?", help="a project, repo (URL or short name) or participant")
        p.add_argument("--boundary", metavar="NAME", help="start at a boundary instead of a participant")
        p.add_argument("--depth", type=int, metavar="N", help="stop N hops from the start; no limit by default")
        json(p)
        p.set_defaults(run=run)


def run(args, ctx):
    if (args.participant is None) == (args.boundary is None):
        raise MuspelError("give a participant or --boundary, not both")
    doc = graph.run(ctx.tree, args.participant, args.boundary, args.action, args.depth)
    for warning in doc["warnings"]:
        print(f"{warning['path']}: warning: {warning['message']}", file=sys.stderr)
    count = len(doc["reached"])
    verb = "reaches" if args.action == graph.CONSUMERS else "relies on"
    print(f"{args.participant or args.boundary} {verb} {count} participant{'' if count == 1 else 's'}", file=sys.stderr)
    if args.json:
        output.print_json(ctx.tree.root, **doc)
    elif count:
        print(text_table(COLUMNS, graph.table_rows(doc)))
