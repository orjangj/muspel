"""Command line: `muspel <command>`. Exit codes: 0 ok, 1 `forge` found errors or stale files, 2 usage or realm error.

Each command is a module of `muspel.cli.command` with a `register(top)` that adds its parser and sets `run`, the
function that runs it with the parsed arguments and a Context."""

import argparse
import datetime
import functools
import os
import shlex
import sys
from pathlib import Path

from muspel import __version__, files, snapshot
from muspel.cli import option, output
from muspel.cli.command import forge, graph, history, hook, issue, listing, log, project, realm
from muspel.cli.context import Context
from muspel.errors import MuspelError
from muspel.tree import Tree, default_config_home, find_root

COMMANDS = [realm, forge, log, history, listing, graph, project, issue, hook]


# Built once per process: a run of muspel parses one command line, and tests call `main` thousands of times.
@functools.cache
def build_parser():
    parser = argparse.ArgumentParser(
        prog="muspel", description="Local-first issue tracking in markdown, with ranked roadmaps."
    )
    parser.add_argument("--version", action="version", version=f"muspel {__version__}")
    parser.add_argument("--realm", help=option.REALM_HELP)
    parser.set_defaults(needs_realm=True, snapshot=True)
    top = parser.add_subparsers(dest="command", required=True, metavar="<command>")
    for module in COMMANDS:
        module.register(top)
    return parser


def main(argv=None, env=None, cwd=None, today=None, stdin=None):
    """Run muspel. A reader that closes stdout early, such as `head`, ends it with status 1 and no traceback, as the
    Python docs recommend in their note on SIGPIPE."""
    try:
        code = _main(argv, env, cwd, today, stdin)
        sys.stdout.flush()
        return code
    except BrokenPipeError:
        # Point stdout at /dev/null so the flush at exit does not raise again.
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        return 1


def _main(argv, env, cwd, today, stdin):
    env = os.environ if env is None else env
    ctx = Context(
        cwd=Path(cwd or os.getcwd()),
        today=today or datetime.date.today(),
        env=env,
        config_home=default_config_home(env),
        stdin=stdin or sys.stdin,
    )
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    try:
        if not args.needs_realm:
            return args.run(args, ctx) or 0
        return _run(args, ctx, sys.argv[1:] if argv is None else argv)
    except MuspelError as err:
        print(f"muspel: {err}", file=sys.stderr)
        return 2


def _run(args, ctx, argv):
    """Run a command in its realm, then warn about each frontmatter key it dropped and take a snapshot of what it
    wrote, unless the command takes its own."""
    root = find_root(cli_root=args.realm, env=ctx.env, cwd=ctx.cwd, config_home=ctx.config_home)
    ctx.tree = Tree(root, today=ctx.today)
    with files.recording() as touched:
        ctx.touched = touched
        try:
            return args.run(args, ctx) or 0
        finally:
            for item in output.dropped(ctx.tree.root, touched):
                output.warn(f"dropped key '{item['key']}' from {item['ref']}; it is not part of the format")
            if args.snapshot:
                _snapshot(ctx, _command_name(args), argv)


def _command_name(args):
    action = getattr(args, "action", None)
    return f"{args.command} {action}" if action else args.command


def _snapshot(ctx, command, argv):
    """Commit what the command wrote and removed in the realm as one snapshot. A failed snapshot is a warning: the
    command's own work is done."""
    root = ctx.tree.root
    paths = [p for p in [*ctx.touched.removed, *ctx.touched.written] if p.is_relative_to(root)]
    if not paths or not snapshot.enabled(root):
        return
    relative = [p.relative_to(root) for p in paths]
    message = snapshot.message(
        command, relative, [shlex.join(["muspel", *argv])], session=ctx.session, trailers=ctx.touched.trailers
    )
    try:
        snapshot.commit(root, relative, message)
    except MuspelError as err:
        output.warn(f"no snapshot taken: {err}")
