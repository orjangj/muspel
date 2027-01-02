"""`muspel realm`: create your realm, point muspel at it, and show the realm used here."""

import sys
from pathlib import Path

from muspel.cli.option import actions, command
from muspel.errors import MuspelError
from muspel.tree import init_realm, locate, read_user_config, set_realm


def register(top):
    group = command(top, "realm", "create your realm, point muspel at it, and show the realm used here")
    group.set_defaults(needs_realm=False)
    sub = actions(group)
    p = command(sub, "init", "create a realm that keeps snapshots of every change, and make it your realm")
    p.add_argument("path")
    p.add_argument(
        "--adopt", action="store_true", help="take the first snapshot in an existing git repo that holds this realm"
    )
    p.add_argument("--no-snapshots", action="store_true", help="write a new realm that keeps no snapshots")
    p.set_defaults(run=_init)
    p = command(sub, "set", "make an existing realm your realm")
    p.add_argument("path")
    p.set_defaults(run=_set)
    p = command(sub, "which", "the realm muspel uses here, and why; exit 1 when there is none")
    p.set_defaults(run=_which)


def _path(args, ctx):
    return ctx.cwd / Path(args.path).expanduser()


def _init(args, ctx):
    before = read_user_config(ctx.config_home).realm
    done = init_realm(_path(args, ctx), adopt=args.adopt, snapshots=not args.no_snapshots, config_home=ctx.config_home)
    _print_init(done)
    _replaced(before, done.root)


def _set(args, ctx):
    before = read_user_config(ctx.config_home).realm
    path = _path(args, ctx)
    set_realm(path, config_home=ctx.config_home)
    _replaced(before, path.resolve())


def _replaced(before, root):
    if before and before != root:
        print(f"It replaces {before} as your realm; the files there stay.")


def _which(args, ctx):
    try:
        found = locate(cli_root=getattr(args, "realm", None), env=ctx.env, cwd=ctx.cwd, config_home=ctx.config_home)
    except MuspelError as err:
        print(f"muspel: {err}", file=sys.stderr)
        return 1
    print(f"{found.root} ({found.reason})")
    return 0


def _print_init(done):
    if done.created:
        print(f"Created {done.root}")
    if done.snapshots == "off":
        return
    if done.snapshots == "kept":
        print(f"{done.root} is already a realm with snapshots")
        return
    if done.snapshots == "adopted":
        repo = done.repo
        commits = f"{repo.commits} commit" + ("" if repo.commits == 1 else "s")
        remotes = ", ".join(repo.remotes) or "none"
        print(f"Adopted the repo at {done.root}: branch {repo.branch}, remotes: {remotes}, {commits}")
    print(f"Snapshots: started, first snapshot {done.snapshot[:7]}")
