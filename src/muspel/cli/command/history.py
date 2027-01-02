"""`muspel history`: closed issues, as markdown or JSON."""

from muspel.cli.option import command, date, json
from muspel.render import history, history_markdown


def register(top):
    p = command(top, "history", "closed issues, as markdown or JSON")
    p.add_argument("-p", "--project")
    p.add_argument("--since", metavar="YYYY-MM-DD")
    p.add_argument("--until", metavar="YYYY-MM-DD")
    p.add_argument("--wontfix", action="store_true", help="include issues closed as won't fix")
    json(p)
    p.set_defaults(run=run)


def run(args, ctx):
    tree = ctx.tree
    if args.project:
        tree.require_project(args.project)
    since = date(args.since) if args.since else None
    until = date(args.until) if args.until else None
    result = history(tree, project=args.project, since=since, until=until, include_wontfix=args.wontfix)
    print(result.to_json(tree.root) if args.json else history_markdown(result, ctx.cwd, tree.root), end="")
    if args.json:
        print()
