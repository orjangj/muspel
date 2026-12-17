"""Command line: `kestrel <command>`. Exit codes: 0 ok, 1 `check` found errors, 2 usage or tree error."""

import argparse
import datetime
import json
import os
import sys
from pathlib import Path

from kestrel import __version__
from kestrel.check import check_tree
from kestrel.model import parse_note
from kestrel.ops import link_repo, list_json, new_issue, prune, which_project
from kestrel.render import generate, history, history_markdown, resolve_ref, roadmap_rows
from kestrel.tree import KestrelError, Tree, add_project, default_config_home, find_root, init_tree, tree_above


def _date(text):
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise KestrelError(f"date '{text}' must be YYYY-MM-DD") from None


def build_parser():
    parser = argparse.ArgumentParser(prog="kestrel", description="Issue notes in, ranked roadmaps out.")
    parser.add_argument("--version", action="version", version=f"kestrel {__version__}")
    parser.add_argument(
        "--root",
        help="the tree to use (default: KESTREL_ROOT, a kestrel.toml above the "
        "working directory, then root in ~/.config/kestrel/config.toml)",
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    p = sub.add_parser("init", help="create a tree")
    p.add_argument("path", nargs="?", default=".")

    p = sub.add_parser("add", help="add a project")
    p.add_argument("project")
    p.add_argument("description")
    p.add_argument("--repo", action="append", default=[], metavar="PATH", help="link a checkout (repeatable)")

    p = sub.add_parser("link", help="link a repo checkout to a project")
    p.add_argument("project")
    p.add_argument("path", nargs="?", default=".")

    sub.add_parser("which", help="print the project of the current checkout")

    p = sub.add_parser("new", help="write a new issue note: new [<project>] <type> <title>")
    p.add_argument("args", nargs="+", metavar="[project] type title")
    p.add_argument("--template", metavar="FILE")

    p = sub.add_parser("check", help="validate the issue notes")

    p = sub.add_parser("generate", help="rewrite the roadmaps and HISTORY.md files")
    p.add_argument("--check", action="store_true", help="change nothing; exit 1 when a file is out of date")

    p = sub.add_parser("show", help="print the issue a reference points to")
    p.add_argument("refs", nargs="+", metavar="ref", help="<project>:<now|next|backlog>:<n> or <now|next>:<n>")
    p.add_argument("--path", action="store_true", help="print only the path")

    p = sub.add_parser("list", help="list issues")
    p.add_argument("--project")
    p.add_argument("--plan", choices=["now", "next", "backlog"])
    p.add_argument("--status", choices=["open", "done", "wontfix"])
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("history", help="closed issues, as markdown or JSON")
    p.add_argument("project", nargs="?")
    p.add_argument("--since", type=str)
    p.add_argument("--until", type=str)
    p.add_argument("--all", action="store_true", help="include wontfix")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("hook", help="Claude Code hook entry point; reads the hook's JSON on stdin")
    p.add_argument("event", choices=["session-start", "post-edit", "stop"])

    p = sub.add_parser("prune", help="delete closed notes older than retention_days")
    p.add_argument("--dry-run", action="store_true")
    return parser


def _run(args, env, cwd, today):
    config_home = default_config_home(env)
    if args.command == "init":
        root = init_tree(Path(cwd) / args.path, config_home=config_home)
        print(f"Created {root}")
        return 0

    tree = Tree(find_root(cli_root=args.root, env=env, cwd=cwd, config_home=config_home))

    if args.command == "add":
        add_project(tree, args.project, args.description)
        for repo in args.repo:
            link_repo(tree, args.project, Path(cwd) / repo)
        print(tree.project_dir(args.project))
    elif args.command == "link":
        print(link_repo(tree, args.project, Path(cwd) / args.path))
    elif args.command == "which":
        project = which_project(tree, cwd)
        if project is None:
            raise KestrelError("this checkout is not linked to a project; run `kestrel link <project>`")
        print(project)
    elif args.command == "new":
        if len(args.args) == 3:
            project, kind, title = args.args
        elif len(args.args) == 2:
            kind, title = args.args
            project = which_project(tree, cwd)
            if project is None:
                raise KestrelError("no project given, and this is not a linked checkout")
        else:
            raise KestrelError('usage: kestrel new [<project>] <type> "<title>"')
        print(new_issue(tree, project, kind, title, today=today, template=args.template, cwd=cwd))
    elif args.command == "check":
        findings = check_tree(tree, today=today)
        for finding in findings:
            print(finding.format(tree.root))
        errors = sum(1 for f in findings if f.level == "error")
        print(f"{len(tree.issues())} issues, {errors} errors, {len(findings) - errors} warnings")
        return 1 if errors else 0
    elif args.command == "generate":
        result = generate(tree, today=today, check=args.check)
        prefix = "would " if args.check else ""
        for path in result.deleted:
            print(f"{prefix}delete expired {path.relative_to(tree.root)}")
        for path in result.changed:
            print(f"{prefix}update {path.relative_to(tree.root)}")
        if args.check:
            return 1 if result.changed or result.deleted else 0
        if not result.changed:
            print("up to date")
    elif args.command == "show":
        for ref in args.refs:
            path = resolve_ref(tree, ref)
            print(path if args.path else f"{path}\n\n{path.read_text()}")
    elif args.command == "list":
        text = list_json(tree, project=args.project, plan=args.plan, status=args.status)
        if args.json:
            print(text)
        else:
            for item in json.loads(text)["issues"]:
                priority = "?" if item["priority"] is None else item["priority"]
                plan = item.get("plan", "") if item.get("status") == "open" else "-"
                print(
                    f"{item['project']:<12} {item.get('status', ''):<8} {plan:<8} "
                    f"P{priority:<3} {item['title']}  ({item['path']})"
                )
    elif args.command == "history":
        if args.project:
            tree.require_project(args.project)
        since = _date(args.since) if args.since else None
        until = _date(args.until) if args.until else None
        result = history(tree, project=args.project, since=since, until=until, include_wontfix=args.all)
        print(result.to_json(tree.root) if args.json else history_markdown(result, Path(cwd)), end="")
        if args.json:
            print()
    elif args.command == "prune":
        pruned = prune(tree, today=today, dry_run=args.dry_run)
        verb = "would delete" if args.dry_run else "deleted"
        for item in pruned:
            print(f"{verb} {item.path.relative_to(tree.root)}")
            for linker in item.linked_from:
                print(f"  linked from {linker.relative_to(tree.root)}")
        if pruned and not args.dry_run:
            generate(tree, today=today)
        if not pruned:
            print("nothing expired")
    return 0


CAPTURE_RULES = {
    "always": "Findings: before the turn ends, write each finding (a defect, a risk, an open question) to a kestrel "
    "issue note, and each decision to the note it concerns; search the tree for an existing note first, and say in "
    "the reply where it was written. Never leave a finding only in the chat.",
    "ask": "Findings: at the end of a turn, list the findings (defects, risks, open questions) that are not in a "
    "kestrel issue note yet, and offer to write them.",
    "off": "",
}
NOW_LIMIT = 5


def _session_start(payload, env):
    cwd = payload.get("cwd") or "."
    try:
        tree = Tree(find_root(env=env, cwd=cwd, config_home=default_config_home(env)))
        capture = tree.config.capture
    except KestrelError:
        return 0
    lines = [f"kestrel: the issue tree is {tree.root}. Use the kestrel skill to plan, record or report work."]
    project = which_project(tree, cwd)
    if project:
        lines.append(f"This repo is project `{project}`.")
        try:
            rows = roadmap_rows(tree, project, "now")
        except KestrelError:
            rows = None
        if rows is not None:
            lines.append("Now:" if rows else "Now: nothing planned.")
            for rank, path in enumerate(rows[:NOW_LIMIT], 1):
                title = parse_note(path.read_text())[1] if path.is_file() else path.stem
                lines.append(f"- {project}:now:{rank} {title}")
            if len(rows) > NOW_LIMIT:
                lines.append(f"- … {len(rows) - NOW_LIMIT} more in {project}'s ROADMAP.md")
    if CAPTURE_RULES[capture]:
        lines.append(CAPTURE_RULES[capture])
    print("\n".join(lines))
    return 0


def _hook(event, stdin, env, today):
    """Exit 2 with a message on stderr to send Claude back to work; 0 otherwise, also on any doubt."""
    try:
        payload = json.load(stdin)
    except (json.JSONDecodeError, OSError):
        return 0
    if event == "session-start":
        return _session_start(payload, env)
    if event == "post-edit":
        path = Path((payload.get("tool_input") or {}).get("file_path") or "")
        root = tree_above(path.parent) if path.suffix == ".md" else None
        if root is None:
            return 0
        tree = Tree(root)
        errors = [f for f in check_tree(tree, today=today) if f.level == "error" and f.path.resolve() == path.resolve()]
        for finding in errors:
            print(f"kestrel check: {finding.format(tree.root)}", file=sys.stderr)
        return 2 if errors else 0
    if payload.get("stop_hook_active"):
        return 0
    try:
        tree = Tree(find_root(env=env, cwd=payload.get("cwd") or ".", config_home=default_config_home(env)))
        result = generate(tree, today=today, check=True)
    except KestrelError:
        return 0
    if result.changed or result.deleted:
        files = ", ".join(str(p.relative_to(tree.root)) for p in result.changed + result.deleted)
        print(
            f"kestrel: roadmaps in {tree.root} are out of date ({files}). Run `kestrel generate`, "
            "and say which ranks moved.",
            file=sys.stderr,
        )
        return 2
    return 0


def main(argv=None, env=None, cwd=None, today=None, stdin=None):
    env = os.environ if env is None else env
    cwd = Path(cwd or os.getcwd())
    today = today or datetime.date.today()
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    if args.command == "hook":
        return _hook(args.event, stdin or sys.stdin, env, today)
    try:
        return _run(args, env, cwd, today)
    except KestrelError as err:
        print(f"kestrel: {err}", file=sys.stderr)
        return 2
