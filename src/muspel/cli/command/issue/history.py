"""`issue log`, `diff` and `restore`: a note's snapshots, its changes, and its text written back from one."""

from muspel.cli import output
from muspel.cli.option import AT_HELP, ISSUE_HELP, LOG_ALL_HELP, WRITTEN_HELP, command, issue, json
from muspel.restore import restore
from muspel.snapshot_log import note_diff, note_log

DELETED_HELP = ISSUE_HELP + "; a reference for a deleted note"


def register(sub):
    p = command(sub, "log", "list the snapshots that touched a note, through retitles, transfers and merges")
    issue(p, DELETED_HELP)
    p.add_argument("--all", action="store_true", help=LOG_ALL_HELP)
    json(p)
    p.set_defaults(run=_log)

    p = command(sub, "diff", "show a note's change: its last one, or every one since a snapshot")
    issue(p)
    p.add_argument("--since", metavar="WHEN", help=AT_HELP)
    p.set_defaults(run=_diff)

    p = command(
        sub,
        "restore",
        "write back a note's text from a snapshot: the body of a live note under its current frontmatter, or a "
        "deleted note whole, with its evidence",
    )
    issue(p, DELETED_HELP)
    p.add_argument(
        "--at", metavar="WHEN", help=AT_HELP + "; for a deleted note, the last snapshot that held it by default"
    )
    json(p, WRITTEN_HELP)
    p.set_defaults(run=_restore)


def _log(args, ctx):
    output.print_log(ctx.tree, note_log(ctx.tree, args.issue, ctx.cwd, every=args.all), args.json)


def _diff(args, ctx):
    print(note_diff(ctx.tree, args.issue, args.since, ctx.cwd), end="")


def _restore(args, ctx):
    output.print_written(ctx, args.json, restore(ctx.tree, args.issue, args.at, ctx.cwd))
