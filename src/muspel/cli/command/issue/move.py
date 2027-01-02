"""`issue delete`, `merge` and `transfer`: remove a note, fold it into another, or move it to another project."""

from muspel import files, snapshot
from muspel.cli import output
from muspel.cli.option import WRITTEN_HELP, command, issue, json, names
from muspel.note.move import delete_note, merge_note, transfer_issue
from muspel.note.refs import resolve_note


def register(sub):
    p = command(sub, "delete", "delete an issue nothing links to; merge it instead when its text matters")
    issue(p)
    json(p, "print the file removed")
    p.set_defaults(run=_delete)

    p = command(sub, "merge", "merge an issue into another: its text is appended, links to it are repointed")
    issue(p)
    p.add_argument(
        "--into", required=True, metavar="ISSUE", help="the issue that stays: of the same type, or any for a draft"
    )
    json(p, WRITTEN_HELP)
    p.set_defaults(run=_merge)

    p = command(sub, "transfer", "move an issue or epic to another project, keeping links to and from it")
    issue(p)
    p.add_argument("project")
    json(p, "print the new path and every file written and removed")
    p.add_argument("--projects", type=names, metavar="P[,P]", help="when moving into shared: the projects it affects")
    p.set_defaults(run=_transfer)


def _delete(args, ctx):
    note = resolve_note(ctx.tree, args.issue, ctx.cwd)
    delete_note(ctx.tree, note)
    if args.json:
        output.print_json(ctx.tree.root, **output.touched_json(ctx.tree, ctx.touched))
    else:
        print(f"deleted {note.path}")


def _merge(args, ctx):
    note = resolve_note(ctx.tree, args.issue, ctx.cwd)
    other = resolve_note(ctx.tree, args.into, ctx.cwd)
    files.add_trailer(f"Merged-into: {other.ref}")
    output.print_written(ctx, args.json, merge_note(ctx.tree, note, other, ctx.today))


def _transfer(args, ctx):
    tree = ctx.tree
    note = resolve_note(tree, args.issue, ctx.cwd)
    old = note.ref
    new = transfer_issue(tree, note, args.project, projects=args.projects)
    files.add_trailer(f"Transferred: {old} -> {snapshot.note_ref(new.relative_to(tree.root))}")
    output.print_written(ctx, args.json, new)
