"""`muspel forge`: check the notes, then rewrite the generated files and print the ranks that moved. It takes its own
snapshots: the session's hand edits, edits outside muspel, then what it generated."""

from muspel import files, snapshot
from muspel.check import check_tree
from muspel.cli import output
from muspel.cli.option import command, json
from muspel.errors import MuspelError
from muspel.forge import fetch_upstream, generate


def register(top):
    p = command(
        top,
        "forge",
        "check the notes, then rewrite the roadmaps and HISTORY.md files and print the ranks that moved; "
        "an error in a note stops it",
    )
    p.add_argument(
        "--check", action="store_true", help="change nothing; list every finding; exit 1 on an error or a stale file"
    )
    p.add_argument("--strict", action="store_true", help="treat warnings as errors")
    p.add_argument(
        "--prune",
        action="store_true",
        help="also delete closed notes older than retention_days, listing the files that link to them",
    )
    p.add_argument(
        "--fetch", action="store_true", help="first read the state of linked issues and pull requests through gh or twg"
    )
    p.add_argument("-m", "--message", help="why the notes changed; it goes in the body of the snapshots forge takes")
    json(p)
    p.set_defaults(run=run, snapshot=False)


def run(args, ctx):
    tree, today = ctx.tree, ctx.today
    if args.fetch and args.check:
        raise MuspelError("--fetch writes the cache; it can not run with --check")
    findings = check_tree(tree, today=today)
    errors = sum(1 for f in findings if f.level == "error" or args.strict)
    check = args.check or bool(errors)
    fetched = fetch_upstream(tree, today=today) if args.fetch and not check else None
    if fetched and not args.json:
        _print_fetched(fetched)
    snapshots = None if check or not snapshot.enabled(tree.root) else []
    body = [args.message] if args.message else []
    if snapshots is not None:
        if ctx.session:
            _take(tree.root, snapshots, lambda: snapshot.commit_pending(tree.root, ctx.session, body))
        outside = snapshot.unclaimed(tree.root, snapshot.claimed(tree.root))
        if outside:
            text = snapshot.message("edit outside muspel", outside, body)
            _take(tree.root, snapshots, lambda: snapshot.commit(tree.root, outside, text))
        snapshot.drop_stale(tree.root)
    with files.recording() as generated:
        result = generate(tree, today=today, check=check, prune=args.prune)
    if snapshots is not None:
        changed = [*generated.removed, *generated.written]
        paths = [p.relative_to(tree.root) for p in changed if p.is_relative_to(tree.root)]
        if paths:
            text = snapshot.message("forge", [], [*body, "muspel forge"], session=ctx.session)
            _take(tree.root, snapshots, lambda: snapshot.commit(tree.root, paths, text))
        snapshot.maintain(tree.root)
    if args.json:
        output.print_json(tree.root, **_json(tree, check, fetched, findings, result, generated, snapshots))
    else:
        for taken in snapshots or []:
            print(f"snapshot {taken['commit'][:7]} {taken['subject']}")
        listed = findings if args.check or args.strict else [f for f in findings if f.level == "error"]
        for finding in listed:
            print(finding.format(tree.root))
        _print_generated(tree, result, check)
        print(_findings_summary(tree, findings))
        if errors and not args.check:
            print(f"{errors} errors; nothing written")
    if errors:
        return 1
    if args.check:
        return 1 if result.stale else 0
    return 0


def _json(tree, check, fetched, findings, result, generated, snapshots):
    def relative(path):
        return str(path.relative_to(tree.root))

    return {
        "check": check,
        **({"fetched": fetched.to_json()} if fetched else {}),
        **_findings_json(tree, findings),
        "changed": [relative(p) for p in result.changed],
        "deleted": [relative(p) for p in result.deleted],
        "linked_from": {
            relative(p): [relative(f) for f in linkers] for p, linkers in result.linked_from.items() if linkers
        },
        "evidence": {relative(p): [relative(f) for f in folders] for p, folders in result.evidence.items() if folders},
        "moves": [m.to_json(tree.root) for m in result.moves],
        **output.touched_json(tree, generated),
        "snapshots": snapshots,
    }


def _take(root, snapshots, take):
    """Run one of forge's snapshots and add it to the list; a failure is a warning, the rest still run."""
    try:
        sha = take()
    except MuspelError as err:
        output.warn(f"no snapshot taken: {err}")
        return
    if sha:
        snapshots.append({"commit": sha, "subject": snapshot.subject(root, sha)})


def _print_generated(tree, result, check):
    prefix = "would " if check else ""
    for path in result.deleted:
        print(f"{prefix}delete expired {path.relative_to(tree.root)}")
        for folder in result.evidence.get(path, ()):
            print(f"  with evidence {folder.relative_to(tree.root)}")
        for linker in result.linked_from.get(path, ()):
            print(f"  linked from {linker.relative_to(tree.root)}")
    for path in result.changed:
        print(f"{prefix}update {path.relative_to(tree.root)}")
    for move in result.moves:
        print(move.format())
    if not check and not result.stale:
        print("up to date")


def _findings_json(tree, findings):
    errors = sum(1 for f in findings if f.level == "error")
    return {
        "issues": len(tree.issues()),
        "errors": errors,
        "warnings": len(findings) - errors,
        "findings": [
            {"path": str(f.path.relative_to(tree.root)), "level": f.level, "message": f.message} for f in findings
        ],
    }


def _findings_summary(tree, findings):
    """`<n> issues, <n> errors, <n> warnings`."""
    data = _findings_json(tree, findings)
    return f"{data['issues']} issues, {data['errors']} errors, {data['warnings']} warnings"


def _print_fetched(result):
    print(f"{result.read} links read")
    for url, state in result.changed:
        print(f"{url}: {state}")
    for url, reason in result.unknown.items():
        print(f"{url}: unknown ({reason})")
    for note in result.unblocked:
        print(f'{note.project}: "{note.title}" unblocked')
    for note in result.closed_upstream:
        print(f'{note.project}: "{note.title}" closed upstream ({", ".join(note.upstream)}), note still open')
