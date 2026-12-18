"""Command line: `kestrel <command>`. Exit codes: 0 ok, 1 `check` found errors, 2 usage or tree error."""

import argparse
import datetime
import json
import os
import re
import sys
from pathlib import Path

from kestrel import __version__
from kestrel.check import check_tree
from kestrel.model import EVIDENCE, PLANS, SCORE_KEYS, SCORES, STATUSES, TYPES, parse_note
from kestrel.ops import (
    close_issue,
    edit_issue,
    issues_json,
    link_repo,
    list_json,
    move_issue,
    new_issue,
    projects_json,
    prune,
    reopen_issue,
    resolve_issue,
    search_issues,
    transfer_issue,
    which_project,
)
from kestrel.render import JSON_VERSION, generate, history, history_markdown, roadmap_rows
from kestrel.tree import (
    CONFIG_FILE,
    KestrelError,
    Tree,
    add_project,
    add_tree,
    default_config_home,
    find_root,
    init_tree,
    locate,
    read_user_config,
    remove_tree,
    set_default,
    tree_above,
)


def _date(text):
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise KestrelError(f"date '{text}' must be YYYY-MM-DD") from None


ROOT_HELP = (
    "the tree to use (default: KESTREL_ROOT, a kestrel.toml above the working directory, the listed tree that "
    "links this checkout, then the default tree; see `kestrel tree which`)"
)
ISSUE_HELP = "a reference (<project>:<now|next|backlog>:<n> or <now|next>:<n>) or the path of an issue note"
PROJECT_HELP = "the project (default: the project of the current checkout)"


def build_parser():
    parser = argparse.ArgumentParser(prog="kestrel", description="Issue notes in, ranked roadmaps out.")
    parser.add_argument("--version", action="version", version=f"kestrel {__version__}")
    parser.add_argument("--root", help=ROOT_HELP)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", default=argparse.SUPPRESS, help=ROOT_HELP)
    top = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    def command(group, name, text):
        return group.add_parser(name, help=text, description=text[0].upper() + text[1:] + ".", parents=[common])

    # Trees.
    p = command(top, "tree", "create, list and choose kestrel trees")
    trees = p.add_subparsers(dest="action", required=True, metavar="<action>")
    p = command(trees, "init", "create a tree and add it to the list of trees")
    p.add_argument("path")
    p = command(trees, "add", "add an existing tree to the list of trees")
    p.add_argument("path")
    p = command(trees, "remove", "take a tree off the list; its files stay")
    p.add_argument("path")
    p = command(trees, "list", "the listed trees, with the default and missing ones marked")
    p.add_argument("--json", action="store_true")
    command(trees, "which", "the tree kestrel uses here, and why; exit 1 when there is none")
    p = command(trees, "default", "show or set the tree used when no other rule matches")
    group = p.add_mutually_exclusive_group()
    group.add_argument("path", nargs="?")
    group.add_argument("--unset", action="store_true", help="clear the default")

    # Tree-wide commands.
    p = command(top, "check", "validate the issue notes; exit 1 on errors")
    p.add_argument("--json", action="store_true")
    p = command(top, "generate", "rewrite the roadmaps and HISTORY.md files")
    p.add_argument("--check", action="store_true", help="change nothing; exit 1 when a file is out of date")
    p = command(top, "history", "closed issues, as markdown or JSON")
    p.add_argument("-p", "--project")
    p.add_argument("--since", metavar="YYYY-MM-DD")
    p.add_argument("--until", metavar="YYYY-MM-DD")
    p.add_argument("--wontfix", action="store_true", help="include issues closed as won't fix")
    p.add_argument("--json", action="store_true")
    p = command(top, "prune", "delete closed notes older than retention_days")
    p.add_argument("--dry-run", action="store_true")

    # Projects.
    group = command(top, "project", "add, link and list projects")
    sub = group.add_subparsers(dest="action", required=True, metavar="<action>")
    p = command(sub, "add", "add a project")
    p.add_argument("project")
    p.add_argument("description")
    p.add_argument("--repo", action="append", default=[], metavar="PATH", help="link a checkout (repeatable)")
    p = command(sub, "link", "link a checkout or folder to a project (a folder with no remote: on this machine only)")
    p.add_argument("project")
    p.add_argument("path", nargs="?", default=".")
    command(sub, "which", "print the project of the current checkout; exit 1 when it is not linked")
    p = command(sub, "list", "list projects with their open-issue counts")
    p.add_argument("--json", action="store_true")

    # Issues.
    group = command(top, "issue", "create, change and find issues")
    sub = group.add_subparsers(dest="action", required=True, metavar="<action>")
    p = command(sub, "new", "write a new issue note and print its path")
    p.add_argument("type", help="bug, feature or task, or a subtype: new, enhancement, maintenance, investigation")
    p.add_argument("title")
    p.add_argument("-p", "--project", help=PROJECT_HELP)
    p.add_argument("--template", metavar="FILE")
    p = command(sub, "show", "print issue notes")
    p.add_argument("issues", nargs="+", metavar="issue", help=ISSUE_HELP)
    p.add_argument("--path", action="store_true", help="print only the path")
    p = command(sub, "list", "list issues")
    p.add_argument("-p", "--project")
    p.add_argument("--plan", choices=PLANS)
    p.add_argument("--status", choices=STATUSES)
    p.add_argument("--unscored", action="store_true", help="open issues without scores")
    p.add_argument("--uncertain", action="store_true", help="open issues with score: uncertain")
    p.add_argument("--json", action="store_true")
    p = command(sub, "search", "find issues whose title or body contains a text")
    p.add_argument("text")
    p.add_argument("--json", action="store_true")
    p = command(sub, "edit", "change frontmatter fields; validated before anything is written")
    p.add_argument("issue", help=ISSUE_HELP)
    for key in SCORE_KEYS:
        p.add_argument(f"--{key}", type=int, choices=range(1, 6), metavar="1-5")
    p.add_argument("--score", choices=SCORES)
    p.add_argument("--type", choices=list(TYPES))
    p.add_argument("--subtype", help="feature: new, enhancement; task: maintenance, investigation; '' to clear")
    p.add_argument("--evidence", type=_evidence, metavar="E[,E]", help=f"replace the list; one or more of {EVIDENCE}")
    p.add_argument("--add-evidence", type=_evidence, default=[], metavar="E[,E]", help="add to the list")
    p.add_argument("--parent", metavar="ISSUE", help="the epic: a reference or a note path; '' to clear")
    p.add_argument("--github", metavar="URL", help="the GitHub issue or pull request; '' to clear")
    p.add_argument("--projects", type=_names, metavar="P[,P]", help="for an issue in shared: the projects it affects")
    p = command(sub, "close", "close an issue: set status and since, add an Outcome section")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("--wontfix", action="store_true", help="close as won't fix, without an Outcome section")
    p = command(sub, "reopen", "reopen a closed issue")
    p.add_argument("issue", help=ISSUE_HELP)
    p = command(sub, "move", "move an open issue to another roadmap section")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("plan", choices=PLANS)
    p = command(sub, "transfer", "move an issue to another project, keeping links to and from it")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("project")
    p.add_argument("--projects", type=_names, metavar="P[,P]", help="when moving into shared: the projects it affects")

    p = top.add_parser("hook", parents=[common])  # no help: used by the Claude Code plugin, not listed
    p.add_argument("event", choices=["session-start", "pre-bash", "post-edit", "stop"])
    return parser


def _evidence(text):
    values = [v.strip() for v in text.split(",") if v.strip()]
    bad = [v for v in values if v not in EVIDENCE]
    if bad:
        raise argparse.ArgumentTypeError(f"{bad} not in {EVIDENCE}")
    return values


def _names(text):
    return [v.strip() for v in text.split(",") if v.strip()]


def _print_issues(tree, text, as_json):
    if as_json:
        print(text)
        return
    for item in json.loads(text)["issues"]:
        priority = "?" if item["priority"] is None else item["priority"]
        plan = item.get("plan", "") if item.get("status") == "open" else "-"
        print(
            f"{item['project']:<12} {item.get('status', ''):<8} {plan:<8} P{priority:<3} "
            f"{item['title']}  ({item['path']})"
        )


def _run_project(args, tree, cwd, config_home):
    if args.action == "add":
        add_project(tree, args.project, args.description)
        for repo in args.repo:
            link_repo(tree, args.project, Path(cwd) / repo, config_home=config_home)
        print(tree.project_dir(args.project))
    elif args.action == "link":
        print(link_repo(tree, args.project, Path(cwd) / args.path, config_home=config_home))
    elif args.action == "which":
        project = which_project(tree, cwd, config_home=config_home)
        if project is None:
            print(
                "kestrel: this folder is not linked to a project; run `kestrel project link <project>`",
                file=sys.stderr,
            )
            return 1
        print(project)
    elif args.action == "list":
        text = projects_json(tree, config_home=config_home)
        if args.json:
            print(text)
        else:
            for row in json.loads(text)["projects"]:
                counts = f"now {row['now']}, next {row['next']}, backlog {row['backlog']}"
                print(f"{row['name']:<12} {counts:<32} {row['description']}")
    return 0


def _run_issue(args, tree, cwd, today, config_home):
    if args.action == "new":
        project = args.project or which_project(tree, cwd, config_home=config_home)
        if project is None:
            raise KestrelError("no project given (-p), and this folder is not linked to a project")
        print(new_issue(tree, project, args.type, args.title, today=today, template=args.template, cwd=cwd))
    elif args.action == "show":
        for arg in args.issues:
            path = resolve_issue(tree, arg, cwd).path
            print(path if args.path else f"{path}\n\n{path.read_text()}")
    elif args.action == "list":
        text = list_json(
            tree,
            project=args.project,
            plan=args.plan,
            status=args.status,
            unscored=args.unscored,
            uncertain=args.uncertain,
        )
        _print_issues(tree, text, args.json)
    elif args.action == "search":
        _print_issues(tree, issues_json(tree, search_issues(tree, args.text)), args.json)
    elif args.action == "edit":
        issue = resolve_issue(tree, args.issue, cwd)
        updates = {
            key: getattr(args, key)
            for key in [*SCORE_KEYS, "score", "type", "subtype", "evidence", "github", "projects"]
            if getattr(args, key) is not None
        }
        parent = args.parent
        if parent == "":
            updates["parent"], parent = "", None
        edit_issue(tree, issue, today, updates=updates, add_evidence=args.add_evidence, parent=parent)
        print(issue.path)
    elif args.action == "transfer":
        print(transfer_issue(tree, resolve_issue(tree, args.issue, cwd), args.project, projects=args.projects))
    else:
        issue = resolve_issue(tree, args.issue, cwd)
        if args.action == "close":
            close_issue(issue, today, wontfix=args.wontfix)
        elif args.action == "reopen":
            reopen_issue(issue, today)
        else:
            move_issue(issue, args.plan)
        print(issue.path)
    return 0


def _run_tree(args, env, cwd):
    config_home = default_config_home(env)
    path = Path(cwd) / Path(args.path).expanduser() if getattr(args, "path", None) else None
    if args.action == "init":
        print(f"Created {init_tree(path, config_home=config_home)}")
    elif args.action == "add":
        print(f"Added {add_tree(path, config_home=config_home)}")
    elif args.action == "remove":
        print(f"Removed {remove_tree(path, config_home=config_home)} from the list; its files stay")
    elif args.action == "list":
        config = read_user_config(config_home)
        rows = [
            {"path": str(root), "default": root == config.default, "missing": not (root / CONFIG_FILE).is_file()}
            for root in config.trees
        ]
        if args.json:
            print(json.dumps({"version": JSON_VERSION, "trees": rows}, indent=2))
        for row in [] if args.json else rows:
            marks = [name for name in ("default", "missing") if row[name]]
            print(row["path"] + (f" ({', '.join(marks)})" if marks else ""))
    elif args.action == "which":
        try:
            found = locate(cli_root=getattr(args, "root", None), env=env, cwd=cwd, config_home=config_home)
        except KestrelError as err:
            print(f"kestrel: {err}", file=sys.stderr)
            return 1
        print(f"{found.root} ({found.reason})")
    elif args.unset:
        set_default(None, config_home=config_home)
    elif path:
        print(f"Default tree: {set_default(path, config_home=config_home)}")
    else:
        default = read_user_config(config_home).default
        if default is None:
            print("kestrel: no default tree; set one with `kestrel tree default <path>`", file=sys.stderr)
            return 1
        print(default)
    return 0


def _run(args, env, cwd, today):
    if args.command == "tree":
        return _run_tree(args, env, cwd)

    config_home = default_config_home(env)
    tree = Tree(find_root(cli_root=args.root, env=env, cwd=cwd, config_home=config_home))

    if args.command == "project":
        return _run_project(args, tree, cwd, config_home)
    if args.command == "issue":
        return _run_issue(args, tree, cwd, today, config_home)
    if args.command == "check":
        findings = check_tree(tree, today=today)
        errors = sum(1 for f in findings if f.level == "error")
        count = len(tree.issues())
        if args.json:
            items = [
                {"path": str(f.path.relative_to(tree.root)), "level": f.level, "message": f.message} for f in findings
            ]
            print(
                json.dumps(
                    {
                        "version": JSON_VERSION,
                        "issues": count,
                        "errors": errors,
                        "warnings": len(findings) - errors,
                        "findings": items,
                    },
                    indent=2,
                )
            )
        else:
            for finding in findings:
                print(finding.format(tree.root))
            print(f"{count} issues, {errors} errors, {len(findings) - errors} warnings")
        return 1 if errors else 0
    if args.command == "generate":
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
    elif args.command == "history":
        if args.project:
            tree.require_project(args.project)
        since = _date(args.since) if args.since else None
        until = _date(args.until) if args.until else None
        result = history(tree, project=args.project, since=since, until=until, include_wontfix=args.wontfix)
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
    project = which_project(tree, cwd, config_home=default_config_home(env))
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


GH_ISSUE_CREATE = re.compile(r"\bgh\s+issue\s+create\b")
GH_API = re.compile(r"\bgh\s+api\b")
GH_API_WRITE = re.compile(
    r"(?:\s(?:-f|-F|--field|--raw-field|--input)[\s=])|(?:(?:\s-X\s*|\s--method[\s=]+)(?:POST|PATCH|PUT))"
)


def files_issue(command):
    """Whether a shell command creates an issue on GitHub: `gh issue create`, or `gh api` writing to issues."""
    if GH_ISSUE_CREATE.search(command):
        return True
    if not GH_API.search(command):
        return False
    return "createIssue" in command or ("issues" in command and bool(GH_API_WRITE.search(command)))


def _pre_bash(payload):
    """Make Claude Code ask the user before any command that files an issue, whatever the permission mode."""
    command = (payload.get("tool_input") or {}).get("command") or ""
    if payload.get("tool_name") != "Bash" or not files_issue(command):
        return 0
    reason = "kestrel: this command files an issue on GitHub; approve it only if you agreed to file this issue."
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "ask",
                    "permissionDecisionReason": reason,
                }
            }
        )
    )
    return 0


def _hook(event, stdin, env, today):
    """Exit 2 with a message on stderr to send Claude back to work; 0 otherwise, also on any doubt."""
    try:
        payload = json.load(stdin)
    except (json.JSONDecodeError, OSError):
        return 0
    if event == "session-start":
        return _session_start(payload, env)
    if event == "pre-bash":
        return _pre_bash(payload)
    if event == "post-edit":
        path = Path((payload.get("tool_input") or {}).get("file_path") or "")
        root = tree_above(path.parent) if path.suffix == ".md" else None
        if root is None:
            return 0
        tree = Tree(root)
        if path.name in ("ROADMAP.md", "HISTORY.md"):
            try:
                stale = path.resolve() in [p.resolve() for p in generate(tree, today=today, check=True).changed]
            except KestrelError:
                return 0
            if stale:
                print(
                    f"kestrel: {path.relative_to(tree.root)} differs from what `kestrel generate` writes. The tables "
                    "and HISTORY.md are generated: edit the issue notes (or use `kestrel issue ...`), then run "
                    "`kestrel generate`.",
                    file=sys.stderr,
                )
                return 2
            return 0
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
