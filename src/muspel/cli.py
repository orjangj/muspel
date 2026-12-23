"""Command line: `muspel <command>`. Exit codes: 0 ok, 1 `forge` found errors or stale files, 2 usage or realm error."""

import argparse
import datetime
import json
import os
import shutil
import sys
from pathlib import Path

from muspel import __version__
from muspel.check import check_tree
from muspel.model import BLOCKED, DRAFT, EPIC, EVIDENCE, LIST_STATUSES, PLANS, RANKED_TYPES, STATUSES, TYPES, parse_note
from muspel.ops import (
    SORTS,
    SUBTYPE_TO_TYPE,
    Touched,
    apply_link,
    close_issue,
    close_todo,
    convert_draft,
    delete_note,
    drafts_json,
    edit_epic,
    edit_issue,
    edit_project,
    edit_todo,
    epic_from_issue,
    epics_json,
    fetch_upstream,
    issues_json,
    link_repo,
    list_json,
    merge_note,
    move_issue,
    new_draft,
    new_epic,
    new_issue,
    new_todo,
    notes_json,
    plan_link,
    projects_json,
    reopen_issue,
    reopen_todo,
    resolve_draft,
    resolve_epic,
    resolve_issue,
    resolve_todo,
    retitle,
    search_issues,
    todos_json,
    transfer_issue,
    which_project,
)
from muspel.render import (
    epic_children,
    generate,
    history,
    history_markdown,
    json_header,
    link_text,
    list_priority,
    roadmap_rows,
    text_table,
    unblocked_by,
)
from muspel.tree import (
    PROJECT_FILE,
    MuspelError,
    Tree,
    add_project,
    default_config_home,
    find_root,
    init_tree,
    locate,
    read_user_config,
    set_realm,
    tree_above,
)


def _date(text):
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise MuspelError(f"date '{text}' must be YYYY-MM-DD") from None


TYPE_FILTERS = [*RANKED_TYPES, *(sub for kind in RANKED_TYPES for sub in TYPES[kind].subtypes)]
TYPE_FILTER_HELP = "only issues of this type or subtype (repeatable): " + ", ".join(TYPE_FILTERS)
STATUS_FILTER_HELP = (
    "only notes with this status; draft: an open issue without a type or full score; blocked: open with an open "
    "blocker. open includes both"
)
SORT_HELP = (
    "rank (default): the list's own order; priority: highest first; due: soonest first; created: oldest first; "
    "title. Any but rank sorts across projects, and notes without the value come last"
)
PARENT_FILTER_HELP = "only the children of this epic: an id like api:4, a rank like api:epics:1, or a note path"
ALL_HELP = "add done and wontfix notes; open ones only by default"
SCORE_HELP = (
    "set a WSJF input: business_value, risk_reduction or job_size. Repeat for several. time_criticality comes "
    "from the due date"
)
EPIC_SCORE_HELP = (
    "set a cost-of-delay input: business_value or risk_reduction. Repeat for several. time_criticality comes from "
    "the due date"
)
DUE_HELP = "the date the work is due; it sets time_criticality, as does its epic's due date"
ROOT_HELP = (
    "the realm to use (default: MUSPEL_REALM, a muspel.toml above the working directory, then your realm; see "
    "`muspel realm which`)"
)
ISSUE_HELP = "an id (<project>:<id>), a rank (<project>:<now|next|backlog>:<n> or <now|next>:<n>) or a note path"
TODO_HELP = "an id (<project>:<id>), a rank (<project>:todos:<n> or todos:<n>) or a note path"
EPIC_HELP = "an id (<project>:<id>), a rank (<project>:epics:<n> or epics:<n>) or a note path"
DRAFT_HELP = "an id (<project>:<id>), a rank (<project>:drafts:<n>) or a note path"
CONVERT_TYPES = [*RANKED_TYPES, *SUBTYPE_TO_TYPE, EPIC]
PARENT_HELP = "the epic: an id (<project>:<id>), a rank (<project>:epics:<n>) or a note path"
BLOCKER_HELP = "a note it waits for (issue or todo: a reference or a path) or a URL; repeatable"
PROJECT_HELP = "the project (default: the project of the current checkout)"


def build_parser():
    parser = argparse.ArgumentParser(
        prog="muspel", description="Local-first issue tracking in markdown, with ranked roadmaps."
    )
    parser.add_argument("--version", action="version", version=f"muspel {__version__}")
    parser.add_argument("--realm", help=ROOT_HELP)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--realm", default=argparse.SUPPRESS, help=ROOT_HELP)
    top = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    def command(group, name, text):
        return group.add_parser(name, help=text, description=text[0].upper() + text[1:] + ".", parents=[common])

    # Trees.
    p = command(top, "realm", "create your realm, point muspel at it, and show the realm used here")
    trees = p.add_subparsers(dest="action", required=True, metavar="<action>")
    p = command(trees, "init", "create a realm and make it your realm")
    p.add_argument("path")
    p = command(trees, "set", "make an existing realm your realm, such as a clone of your notes on a new machine")
    p.add_argument("path")
    command(trees, "which", "the realm muspel uses here, and why; exit 1 when there is none")

    # Tree-wide commands.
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
    p.add_argument("--json", action="store_true")
    p = command(top, "history", "closed issues, as markdown or JSON")
    p.add_argument("-p", "--project")
    p.add_argument("--since", metavar="YYYY-MM-DD")
    p.add_argument("--until", metavar="YYYY-MM-DD")
    p.add_argument("--wontfix", action="store_true", help="include issues closed as won't fix")
    p.add_argument("--json", action="store_true")

    # Projects.
    p = command(top, "list", "list epics, issues and todos in one table")
    p.add_argument("-p", "--project", help="only this project; every project by default")
    p.add_argument("--status", choices=LIST_STATUSES, help=STATUS_FILTER_HELP)
    p.add_argument("--all", action="store_true", help=ALL_HELP)
    p.add_argument("--sort", choices=list(SORTS), default="rank", help=SORT_HELP + "; any but rank mixes kinds")
    p.add_argument(
        "--type", action="append", choices=TYPE_FILTERS, metavar="TYPE", help=TYPE_FILTER_HELP + "; only issues"
    )
    p.add_argument("--json", action="store_true")
    group = command(top, "project", "add, edit, link and list projects")
    sub = group.add_subparsers(dest="action", required=True, metavar="<action>")
    p = command(sub, "add", "add a project")
    p.add_argument("project")
    p.add_argument("description")
    p.add_argument("--repo", action="append", default=[], metavar="PATH", help="link a checkout (repeatable)")
    p = command(sub, "link", "link a checkout or folder to a project (a folder with no remote: on this machine only)")
    p.add_argument("project")
    p.add_argument("path", nargs="?", default=".")
    p = command(sub, "edit", "change a project's description; its repos stay")
    p.add_argument("project")
    p.add_argument("--description", required=True)
    command(sub, "which", "print the project of the current checkout; exit 1 when it is not linked")
    p = command(sub, "list", "list projects with their open-issue counts")
    p.add_argument("--json", action="store_true")

    # Issues.
    group = command(top, "issue", "create, change and find issues")
    sub = group.add_subparsers(dest="action", required=True, metavar="<action>")
    p = command(sub, "new", "write a new issue note and print its path; without a type or score it is a draft")
    p.add_argument(
        "type",
        metavar="[type]",
        help="bug, feature or task, or a subtype: new, enhancement, maintenance, investigation; leave out for a draft",
    )
    p.add_argument("title", nargs="?")
    p.add_argument("-p", "--project", help=PROJECT_HELP)
    p.add_argument("--template", metavar="FILE")
    p.add_argument("--parent", metavar="EPIC", help=PARENT_HELP)
    p.add_argument("--blocked-by", action="append", default=[], metavar="NOTE|URL", help=BLOCKER_HELP)
    p.add_argument("--score", action="append", default=[], type=_score, metavar="NAME=VALUE", help=SCORE_HELP)
    p.add_argument("--due", metavar="YYYY-MM-DD", help=DUE_HELP)
    p = command(sub, "show", "print issue notes")
    p.add_argument("issues", nargs="+", metavar="issue", help=ISSUE_HELP)
    p.add_argument("--path", action="store_true", help="print only the path")
    p = command(sub, "list", "list issues")
    p.add_argument("-p", "--project")
    p.add_argument("--plan", choices=PLANS)
    p.add_argument("--status", choices=LIST_STATUSES, help=STATUS_FILTER_HELP)
    p.add_argument("--all", action="store_true", help=ALL_HELP)
    p.add_argument("--sort", choices=list(SORTS), default="rank", help=SORT_HELP)
    p.add_argument("--parent", metavar="EPIC", help=PARENT_FILTER_HELP)
    p.add_argument("--type", action="append", choices=TYPE_FILTERS, metavar="TYPE", help=TYPE_FILTER_HELP)
    p.add_argument("--paths", action="store_true", help="add a column with each note's path")
    p.add_argument("--json", action="store_true")
    p = command(sub, "search", "find issues whose title or body contains a text")
    p.add_argument("text")
    p.add_argument("--json", action="store_true")
    p = command(sub, "edit", "change frontmatter fields; validated before anything is written")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument(
        "--score",
        action="append",
        default=[],
        type=_score,
        metavar="NAME=VALUE",
        help=SCORE_HELP + "; NAME= clears it",
    )
    p.add_argument("--type", choices=RANKED_TYPES)
    p.add_argument("--due", metavar="YYYY-MM-DD", help=DUE_HELP + "; '' to clear")
    p.add_argument("--subtype", help="feature: new, enhancement; task: maintenance, investigation; '' to clear")
    p.add_argument("--evidence", type=_evidence, metavar="E[,E]", help=f"replace the list; one or more of {EVIDENCE}")
    p.add_argument("--add-evidence", type=_evidence, default=[], metavar="E[,E]", help="add to the list")
    p.add_argument("--parent", metavar="EPIC", help=PARENT_HELP + "; '' to clear")
    p.add_argument("--upstream", metavar="URL", help="the issue or pull request it is filed as; '' to clear")
    p.add_argument("--github", dest="upstream", metavar="URL", help=argparse.SUPPRESS)  # old name of --upstream
    p.add_argument("--blocked-by", action="append", metavar="NOTE|URL", help="replace the list; '' to clear")
    p.add_argument("--add-blocked-by", action="append", default=[], metavar="NOTE|URL", help="add to the list")
    p.add_argument("--projects", type=_names, metavar="P[,P]", help="for an issue in shared: the projects it affects")
    _title_options(p)
    p = command(sub, "close", "close an issue: set status and since, add an Outcome section")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("--wontfix", action="store_true", help="close as won't fix, without an Outcome section")
    p = command(sub, "delete", "delete a issue nothing links to; merge it instead when its text matters")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("--json", action="store_true", help="print the file removed")
    p = command(sub, "merge", "merge a issue into another: its text is appended, links to it are repointed")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("--into", required=True, metavar="ISSUE", help="the issue that stays")
    p.add_argument("--json", action="store_true", help="print the path and every file written and removed")
    p = command(sub, "reopen", "reopen a closed issue")
    p.add_argument("issue", help=ISSUE_HELP)
    p = command(sub, "move", "move an open issue to another roadmap section")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("plan", choices=PLANS)
    p = command(sub, "transfer", "move an issue to another project, keeping links to and from it")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("project")
    p.add_argument("--json", action="store_true", help="print the new path and every file written and removed")
    p.add_argument("--projects", type=_names, metavar="P[,P]", help="when moving into shared: the projects it affects")

    # Todos.
    group = command(top, "todo", "create, change and find todos: dated work outside the ranking")
    sub = group.add_subparsers(dest="action", required=True, metavar="<action>")
    p = command(sub, "new", "write a new todo note and print its path")
    p.add_argument("title")
    p.add_argument("-p", "--project", help=PROJECT_HELP)
    p.add_argument("--due", default="", metavar="YYYY-MM-DD")
    p.add_argument("--parent", metavar="ISSUE|EPIC", help="the issue or epic it serves: a reference or a note path")
    p.add_argument("--blocked-by", action="append", default=[], metavar="NOTE|URL", help=BLOCKER_HELP)
    p = command(sub, "show", "print todo notes")
    p.add_argument("todos", nargs="+", metavar="todo", help=TODO_HELP)
    p.add_argument("--path", action="store_true", help="print only the path")
    p = command(sub, "list", "list todos, by due date")
    p.add_argument("-p", "--project")
    p.add_argument("--status", choices=LIST_STATUSES, help=STATUS_FILTER_HELP)
    p.add_argument("--all", action="store_true", help=ALL_HELP)
    p.add_argument("--sort", choices=list(SORTS), default="rank", help=SORT_HELP)
    p.add_argument("--parent", metavar="EPIC", help=PARENT_FILTER_HELP)
    p.add_argument("--json", action="store_true")
    p = command(sub, "edit", "change due date, parent or blockers; validated before anything is written")
    p.add_argument("todo", help=TODO_HELP)
    p.add_argument("--due", metavar="YYYY-MM-DD", help="'' to clear")
    p.add_argument("--parent", metavar="ISSUE|EPIC", help="a reference or a note path; '' to clear")
    p.add_argument("--blocked-by", action="append", metavar="NOTE|URL", help="replace the list; '' to clear")
    p.add_argument("--add-blocked-by", action="append", default=[], metavar="NOTE|URL", help="add to the list")
    _title_options(p)
    p = command(sub, "close", "close a todo: set status and since")
    p.add_argument("todo", help=TODO_HELP)
    p.add_argument("--wontfix", action="store_true", help="close as won't do")
    p = command(sub, "delete", "delete a todo nothing links to; merge it instead when its text matters")
    p.add_argument("todo", help=TODO_HELP)
    p.add_argument("--json", action="store_true", help="print the file removed")
    p = command(sub, "merge", "merge a todo into another: its text is appended, links to it are repointed")
    p.add_argument("todo", help=TODO_HELP)
    p.add_argument("--into", required=True, metavar="TODO", help="the todo that stays")
    p.add_argument("--json", action="store_true", help="print the path and every file written and removed")
    p = command(sub, "reopen", "reopen a closed todo")
    p.add_argument("todo", help=TODO_HELP)

    # Drafts.
    group = command(
        top, "draft", "write down ideas and findings to triage later, and convert them into issues or epics"
    )
    sub = group.add_subparsers(dest="action", required=True, metavar="<action>")
    p = command(sub, "new", "write a new draft: an idea, finding or unknown, with no type, plan or score")
    p.add_argument("title")
    p.add_argument("-p", "--project", help=PROJECT_HELP)
    p = command(sub, "show", "print draft notes")
    p.add_argument("drafts", nargs="+", metavar="draft", help=DRAFT_HELP)
    p.add_argument("--path", action="store_true", help="print only the path")
    p = command(sub, "list", "list drafts in the order they were written")
    p.add_argument("-p", "--project")
    p.add_argument("--json", action="store_true")
    p = command(
        sub,
        "convert",
        "turn a draft into an issue or epic that keeps its id and text; links to it follow",
    )
    p.add_argument("draft", help=DRAFT_HELP)
    p.add_argument("type", choices=CONVERT_TYPES, metavar="type", help=f"one of {', '.join(CONVERT_TYPES)}")
    p.add_argument("--plan", choices=PLANS, default="backlog", help="the issue's section (default: backlog)")
    p.add_argument("--score", action="append", default=[], type=_score, metavar="NAME=VALUE", help=SCORE_HELP)
    p.add_argument("--due", default="", metavar="YYYY-MM-DD", help=DUE_HELP)
    p.add_argument("--json", action="store_true", help="print the path and every file written and removed")
    p = command(sub, "edit", "change the title")
    p.add_argument("draft", help=DRAFT_HELP)
    _title_options(p)
    p = command(sub, "delete", "delete a draft nothing links to")
    p.add_argument("draft", help=DRAFT_HELP)
    p.add_argument("--json", action="store_true", help="print the file removed")
    p = command(sub, "merge", "merge a draft into any note: its text is appended, links to it are repointed")
    p.add_argument("draft", help=DRAFT_HELP)
    p.add_argument("--into", required=True, metavar="NOTE", help="the issue, todo, epic or draft that stays")
    p.add_argument("--json", action="store_true", help="print the path and every file written and removed")

    # Epics.
    group = command(top, "epic", "create, change and find epics: groups of issues and todos that serve one goal")
    sub = group.add_subparsers(dest="action", required=True, metavar="<action>")
    p = command(sub, "new", "write a new epic note and print its path")
    p.add_argument("title")
    p.add_argument("-p", "--project", help=PROJECT_HELP)
    p.add_argument("--due", default="", metavar="YYYY-MM-DD")
    p.add_argument("--score", action="append", default=[], type=_score, metavar="NAME=VALUE", help=EPIC_SCORE_HELP)
    p = command(sub, "show", "print epic notes")
    p.add_argument("epics", nargs="+", metavar="epic", help=EPIC_HELP)
    p.add_argument("--path", action="store_true", help="print only the path")
    p = command(sub, "list", "list epics with their progress, by due date")
    p.add_argument("-p", "--project")
    p.add_argument("--status", choices=STATUSES, help="only notes with this status")
    p.add_argument("--all", action="store_true", help=ALL_HELP)
    p.add_argument("--sort", choices=list(SORTS), default="rank", help=SORT_HELP)
    p.add_argument("--children", action="store_true", help="list each epic's issues, then its todos, below it")
    p.add_argument("--json", action="store_true")
    p = command(sub, "edit", "change the due date, score or title; validated before anything is written")
    p.add_argument("epic", help=EPIC_HELP)
    p.add_argument("--due", metavar="YYYY-MM-DD", help="'' to clear")
    p.add_argument(
        "--score",
        action="append",
        default=[],
        type=_score,
        metavar="NAME=VALUE",
        help=EPIC_SCORE_HELP + "; NAME= clears it",
    )
    _title_options(p)
    p = command(sub, "close", "close an epic: set status and since; lists children still open")
    p.add_argument("epic", help=EPIC_HELP)
    p.add_argument("--wontfix", action="store_true", help="close as won't do")
    p = command(sub, "delete", "delete a epic nothing links to; merge it instead when its text matters")
    p.add_argument("epic", help=EPIC_HELP)
    p.add_argument("--json", action="store_true", help="print the file removed")
    p = command(sub, "merge", "merge a epic into another: its text is appended, links to it are repointed")
    p.add_argument("epic", help=EPIC_HELP)
    p.add_argument("--into", required=True, metavar="EPIC", help="the epic that stays")
    p.add_argument("--json", action="store_true", help="print the path and every file written and removed")
    p = command(sub, "reopen", "reopen a closed epic")
    p.add_argument("epic", help=EPIC_HELP)
    p = command(sub, "from-issue", "turn an issue that groups others into an epic, repointing its children")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("--json", action="store_true", help="print the epic's path and every file written and removed")

    p = top.add_parser("hook", parents=[common])  # no help: used by the Claude Code plugin, not listed
    p.add_argument("event", choices=["session-start", "post-edit", "stop"])
    return parser


def _epic_path(tree, arg, cwd):
    return resolve_epic(tree, arg, cwd).path if arg else None


def _score(text):
    name, sep, value = text.partition("=")
    if not sep or not name:
        raise argparse.ArgumentTypeError(f"'{text}' is not NAME=VALUE")
    if value == "":
        return name, ""
    if not value.isdigit():
        raise argparse.ArgumentTypeError(f"'{value}' for {name} is not a whole number")
    return name, int(value)


def _evidence(text):
    values = [v.strip() for v in text.split(",") if v.strip()]
    bad = [v for v in values if v not in EVIDENCE]
    if bad:
        raise argparse.ArgumentTypeError(f"{bad} not in {EVIDENCE}")
    return values


def _title_options(p):
    p.add_argument("--title", help="set the heading and rename the file to match, rewriting links to it")
    p.add_argument("--keep-name", action="store_true", help="with --title: keep the file name")
    p.add_argument("--json", action="store_true", help="print the path and every file written and removed")


def _edit_fields(args, edit):
    """Run edit, the field changes of an edit command; with --title alone there are none, and that is fine."""
    try:
        edit()
    except MuspelError as err:
        if args.title is None or not str(err).startswith("nothing to change"):
            raise


def _note_of_any_kind(tree, arg, cwd):
    """The issue, todo or epic that arg names, so merge can refuse a target of another kind by name."""
    for resolve in (resolve_issue, resolve_todo, resolve_epic, resolve_draft):
        try:
            return resolve(tree, arg, cwd)
        except MuspelError:
            continue
    raise MuspelError(f"'{arg}' is not a note in {tree.root}")


def _delete_or_merge(tree, note, other, args, today):
    """Run `delete` or `merge --into`, and print the path or the JSON of what was written and removed."""
    touched = Touched()
    if args.action == "delete":
        delete_note(tree, note, touched=touched)
        if args.json:
            print(json.dumps({**json_header(tree.root), **touched.to_json()}, indent=2))
        else:
            print(f"deleted {note.path}")
        return 0
    _print_moved(tree, merge_note(tree, note, other, today, touched=touched), touched, args.json)
    return 0


def _retitled(tree, note, args):
    """Apply --title after the other edits, and print the note's path, or the JSON of what was written."""
    touched = Touched()
    path = note.path
    if args.title is not None:
        path = retitle(tree, note, args.title, keep_name=args.keep_name, touched=touched)
    _print_moved(tree, path, touched, args.json)


def _names(text):
    return [v.strip() for v in text.split(",") if v.strip()]


def _run_list(args, tree):
    text = notes_json(
        tree, project=args.project, status=args.status, include_closed=args.all, sort=args.sort, types=args.type
    )
    if args.json:
        print(text)
        return 0
    data = json.loads(text)
    rows, sources = [], []
    for project in sorted({row["project"] for kind in ("epics", "issues", "todos") for row in data[kind]}):
        for kind, key in (("epic", "epics"), ("issue", "issues"), ("todo", "todos")):
            for row in data[key]:
                if row["project"] != project:
                    continue
                when = (
                    row.get("plan")
                    if kind == "issue" and row.get("status") == "open"
                    else _days(row.get("effective_due") or row.get("due"), tree.today or datetime.date.today())
                )
                rows.append([_ref(row), kind, _shown_status(row), when or "-", row["title"]])
                sources.append(row)
    if SORTS[args.sort]:
        order = sorted(range(len(rows)), key=lambda n: SORTS[args.sort](sources[n]))
        rows = [rows[n] for n in order]
    width = shutil.get_terminal_size().columns if sys.stdout.isatty() else None
    print(text_table(["ID", "KIND", "STATUS", "PLAN/DUE", "TITLE"], rows, width=width))
    return 0


def _ref(row):
    """The reference a table shows: `<project>:<id>`, or the project alone for a note with no id yet."""
    return row.get("ref") or row["project"]


def _shown_status(row):
    """The status a table shows: `draft` for an open issue without a type or a full score, `blocked` for an open
    note with an open blocker."""
    if row.get("status") == "open" and row.get("draft"):
        return DRAFT
    return BLOCKED if row.get("status") == "open" and row.get("blocked") else row.get("status", "")


def _days(date, today):
    """A due date as days left, signed: `+12d`, `0d` for today, `-3d` overdue; `-` for none."""
    if not date:
        return "-"
    left = (datetime.date.fromisoformat(str(date)) - today).days
    return f"{left:+d}d" if left else "0d"


def _print_issues(tree, text, as_json, paths=False):
    if as_json:
        print(text)
        return
    items = json.loads(text)["issues"]
    with_due = any(item.get("effective_due") for item in items)
    links = [link_text(item.get("open_blocker_refs", []), item.get("raised_by")) for item in items]
    with_links = any(links)
    today = tree.today or datetime.date.today()
    headers = ["ID", "TYPE", "STATUS", "PLAN", "P", *(["DUE"] if with_due else []), "TITLE"]
    headers += ["LINKS"] if with_links else []
    rows = []
    for item, link_cell in zip(items, links, strict=True):
        raised = item.get("raised_by")
        priority = list_priority(item["priority"], item["effective_priority"] if raised else None)
        plan = item.get("plan", "") if item.get("status") == "open" else "-"
        due = [_days(item.get("effective_due"), today)] if with_due else []
        row = [_ref(item), item.get("type", ""), _shown_status(item), plan, priority, *due, item["title"]]
        row += [link_cell] if with_links else []
        rows.append([*row, item["path"]] if paths else row)
    if paths:
        headers.append("PATH")
    width = shutil.get_terminal_size().columns if sys.stdout.isatty() and not paths else None
    print(text_table(headers, rows, width=width, cut=headers.index("TITLE")))


def _print_generated(tree, result, check):
    prefix = "would " if check else ""
    for n in result.numbered:
        print(f"{'would number' if check else 'numbered'} {n.ref} {n.old.relative_to(tree.root)} -> {n.new.name}")
    for path in result.deleted:
        print(f"{prefix}delete expired {path.relative_to(tree.root)}")
        for linker in result.linked_from.get(path, ()):
            print(f"  linked from {linker.relative_to(tree.root)}")
    for path in result.changed:
        print(f"{prefix}update {path.relative_to(tree.root)}")
    for move in result.moves:
        print(move.format())
    if not check and not result.changed and not result.numbered:
        print("up to date")


def _findings_json(tree, findings):
    errors = sum(1 for f in findings if f.level == "error")
    return {
        "issues": len(tree.issues()),
        "todos": len(tree.todos()),
        "errors": errors,
        "warnings": len(findings) - errors,
        "findings": [
            {"path": str(f.path.relative_to(tree.root)), "level": f.level, "message": f.message} for f in findings
        ],
    }


def _findings_summary(tree, findings):
    """`<n> issues[, <n> todos], <n> errors, <n> warnings`."""
    data = _findings_json(tree, findings)
    counted = f"{data['issues']} issues, {data['todos']} todos" if data["todos"] else f"{data['issues']} issues"
    return f"{counted}, {data['errors']} errors, {data['warnings']} warnings"


def _print_fetched(result):
    print(f"{result.read} links read")
    for url, state in result.changed:
        print(f"{url}: {state}")
    for url, reason in result.unknown.items():
        print(f"{url}: unknown ({reason})")
    for note in result.unblocked:
        print(f'{note.project}: "{note.title}" unblocked')
    for note in result.closed_upstream:
        print(f'{note.project}: "{note.title}" closed upstream ({note.upstream}), note still open')


def _generated_touched(result, check=False):
    """The files generate wrote and removed, as a Touched; nothing when it only checked."""
    touched = Touched()
    if not check:
        for path in result.renamed.written:
            touched.write(path)
        for path in result.renamed.removed:
            touched.remove(path)
        for path in result.changed:
            touched.write(path)
        for path in result.deleted:
            touched.remove(path)
    return touched


def _print_moved(tree, new, touched, as_json):
    if as_json:
        print(json.dumps({**json_header(tree.root), "path": str(new), **touched.to_json()}, indent=2))
    else:
        print(new)


def _print_unblocked(tree, path):
    for note in unblocked_by(tree, path):
        print(f'{note.project}: "{note.title}" unblocked')


def _run_project(args, tree, cwd, config_home):
    if args.action == "add":
        plans = [plan_link(tree, args.project, Path(cwd) / repo, config_home=config_home) for repo in args.repo]
        add_project(tree, args.project, args.description)
        for plan in plans:
            apply_link(tree, args.project, plan, config_home=config_home)
        print(tree.project_dir(args.project))
    elif args.action == "link":
        print(link_repo(tree, args.project, Path(cwd) / args.path, config_home=config_home))
    elif args.action == "edit":
        edit_project(tree, args.project, args.description)
        print(tree.project_dir(args.project) / PROJECT_FILE)
    elif args.action == "which":
        project = which_project(tree, cwd, config_home=config_home)
        if project is None:
            print(
                "muspel: this folder is not linked to a project; run `muspel project link <project>`",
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
                counts = f"drafts {row['drafts']}, now {row['now']}, next {row['next']}, backlog {row['backlog']}"
                print(f"{row['name']:<12} {counts:<32} {row['description']}")
    return 0


def _run_issue(args, tree, cwd, today, config_home):
    if args.action == "new":
        project = args.project or which_project(tree, cwd, config_home=config_home)
        if project is None:
            raise MuspelError("no project given (-p), and this folder is not linked to a project")
        kind, title = ("", args.type) if args.title is None else (args.type, args.title)
        path = new_issue(
            tree,
            project,
            kind,
            title,
            today=today,
            template=args.template,
            cwd=cwd,
            blocked_by=args.blocked_by,
            parent=args.parent,
            scores=dict(args.score),
            due=args.due,
        )
        print(path)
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
            include_closed=args.all,
            types=args.type,
            parent=_epic_path(tree, args.parent, cwd),
            sort=args.sort,
        )
        _print_issues(tree, text, args.json, paths=args.paths)
    elif args.action == "search":
        _print_issues(tree, issues_json(tree, search_issues(tree, args.text)), args.json)
    elif args.action == "edit":
        issue = resolve_issue(tree, args.issue, cwd)
        updates = {
            key: getattr(args, key)
            for key in ["type", "subtype", "evidence", "upstream", "projects", "due"]
            if getattr(args, key) is not None
        }
        parent = args.parent
        if parent == "":
            updates["parent"], parent = "", None
        _edit_fields(
            args,
            lambda: edit_issue(
                tree,
                issue,
                today,
                updates=updates,
                add_evidence=args.add_evidence,
                parent=parent,
                blocked_by=None if args.blocked_by is None else [b for b in args.blocked_by if b],
                add_blocked_by=args.add_blocked_by,
                cwd=cwd,
                scores=dict(args.score),
            ),
        )
        _retitled(tree, resolve_issue(tree, str(issue.path), cwd), args)
    elif args.action in ("delete", "merge"):
        issue = resolve_issue(tree, args.issue, cwd)
        other = _note_of_any_kind(tree, args.into, cwd) if args.action == "merge" else None
        return _delete_or_merge(tree, issue, other, args, today)
    elif args.action == "transfer":
        touched = Touched()
        issue = resolve_issue(tree, args.issue, cwd)
        new = transfer_issue(tree, issue, args.project, projects=args.projects, touched=touched)
        _print_moved(tree, new, touched, args.json)
    else:
        issue = resolve_issue(tree, args.issue, cwd)
        if args.action == "close":
            close_issue(issue, today, wontfix=args.wontfix)
        elif args.action == "reopen":
            reopen_issue(issue, today)
        else:
            move_issue(issue, args.plan)
        print(issue.path)
        if args.action == "close":
            _print_unblocked(tree, issue.path)
    return 0


def _run_todo(args, tree, cwd, today, config_home):
    if args.action == "new":
        project = args.project or which_project(tree, cwd, config_home=config_home)
        if project is None:
            raise MuspelError("no project given (-p), and this folder is not linked to a project")
        path = new_todo(
            tree, project, args.title, today, due=args.due, parent=args.parent, blocked_by=args.blocked_by, cwd=cwd
        )
        print(path)
    elif args.action == "show":
        for arg in args.todos:
            path = resolve_todo(tree, arg, cwd).path
            print(path if args.path else f"{path}\n\n{path.read_text()}")
    elif args.action == "list":
        text = todos_json(
            tree,
            project=args.project,
            status=args.status,
            include_closed=args.all,
            parent=_epic_path(tree, args.parent, cwd),
            sort=args.sort,
        )
        if args.json:
            print(text)
        else:
            today = tree.today or datetime.date.today()
            todos = json.loads(text)["todos"]
            links = [link_text(c.get("open_blocker_refs", [])) for c in todos]
            with_links = any(links)
            rows = [
                [_ref(c), _shown_status(c), _days(c.get("effective_due"), today), c["title"]]
                + ([link_cell] if with_links else [])
                for c, link_cell in zip(todos, links, strict=True)
            ]
            width = shutil.get_terminal_size().columns if sys.stdout.isatty() else None
            headers = ["ID", "STATUS", "DUE", "TITLE", *(["LINKS"] if with_links else [])]
            print(text_table(headers, rows, width=width, cut=3))
    elif args.action in ("delete", "merge"):
        todo = resolve_todo(tree, args.todo, cwd)
        other = _note_of_any_kind(tree, args.into, cwd) if args.action == "merge" else None
        return _delete_or_merge(tree, todo, other, args, today)
    else:
        todo = resolve_todo(tree, args.todo, cwd)
        if args.action == "edit":
            blocked_by = None if args.blocked_by is None else [b for b in args.blocked_by if b]
            _edit_fields(
                args,
                lambda: edit_todo(
                    tree,
                    todo,
                    due=args.due,
                    parent=args.parent,
                    blocked_by=blocked_by,
                    add_blocked_by=args.add_blocked_by,
                    cwd=cwd,
                ),
            )
            return _retitled(tree, resolve_todo(tree, str(todo.path), cwd), args) or 0
        elif args.action == "close":
            close_todo(todo, today, wontfix=args.wontfix)
        else:
            reopen_todo(todo, today)
        print(todo.path)
        if args.action == "close":
            _print_unblocked(tree, todo.path)
    return 0


def _run_draft(args, tree, cwd, today, config_home):
    if args.action == "new":
        project = args.project or which_project(tree, cwd, config_home=config_home)
        if project is None:
            raise MuspelError("no project given (-p), and this folder is not linked to a project")
        print(new_draft(tree, project, args.title, today))
    elif args.action == "show":
        for arg in args.drafts:
            path = resolve_draft(tree, arg, cwd).path
            print(path if args.path else f"{path}\n\n{path.read_text()}")
    elif args.action == "list":
        text = drafts_json(tree, project=args.project)
        if args.json:
            print(text)
        else:
            data = json.loads(text)
            rows = sorted([*data["epics"], *data["issues"]], key=lambda e: (e["project"], e.get("created") or ""))
            rows = [
                [_ref(e), e.get("type") or "", ", ".join(e["missing"]), e.get("created") or "", e["title"]]
                for e in rows
            ]
            width = shutil.get_terminal_size().columns if sys.stdout.isatty() else None
            print(text_table(["ID", "TYPE", "MISSING", "CREATED", "TITLE"], rows, width=width))
    elif args.action == "convert":
        touched = Touched()
        draft = resolve_draft(tree, args.draft, cwd)
        new = convert_draft(
            tree,
            draft,
            args.type,
            today,
            plan=args.plan,
            scores=dict(args.score),
            due=args.due,
            touched=touched,
        )
        _print_moved(tree, new, touched, args.json)
    elif args.action == "edit":
        if args.title is None:
            raise MuspelError("nothing to change; see `muspel draft edit --help`")
        return _retitled(tree, resolve_draft(tree, args.draft, cwd), args) or 0
    else:
        draft = resolve_draft(tree, args.draft, cwd)
        other = _note_of_any_kind(tree, args.into, cwd) if args.action == "merge" else None
        return _delete_or_merge(tree, draft, other, args, today)
    return 0


def _run_epic(args, tree, cwd, today, config_home):
    if args.action == "new":
        project = args.project or which_project(tree, cwd, config_home=config_home)
        if project is None:
            raise MuspelError("no project given (-p), and this folder is not linked to a project")
        print(new_epic(tree, project, args.title, today, due=args.due, scores=dict(args.score)))
    elif args.action == "show":
        for arg in args.epics:
            path = resolve_epic(tree, arg, cwd).path
            print(path if args.path else f"{path}\n\n{path.read_text()}")
    elif args.action == "list":
        text = epics_json(
            tree,
            project=args.project,
            status=args.status,
            include_closed=args.all,
            children=args.children,
            sort=args.sort,
        )
        if args.json:
            print(text)
        else:
            rows = []
            for e in json.loads(text)["epics"]:
                today = tree.today or datetime.date.today()
                due, done = _days(e.get("due"), today), f"{e['done']}/{e['total']}"
                rows.append([_ref(e), e["status"], list_priority(e["priority"]), due, done, e["title"]])
                rows += [
                    [c["ref"], _shown_status(c), "", _days(c.get("due"), today), "", f"  {c['kind']}  {c['title']}"]
                    for c in e.get("children", [])
                ]
            width = shutil.get_terminal_size().columns if sys.stdout.isatty() else None
            print(text_table(["ID", "STATUS", "P", "DUE", "DONE", "TITLE"], rows, width=width))
    elif args.action == "from-issue":
        touched = Touched()
        new = epic_from_issue(tree, resolve_issue(tree, args.issue, cwd), today, touched=touched)
        _print_moved(tree, new, touched, args.json)
    elif args.action in ("delete", "merge"):
        epic = resolve_epic(tree, args.epic, cwd)
        other = _note_of_any_kind(tree, args.into, cwd) if args.action == "merge" else None
        return _delete_or_merge(tree, epic, other, args, today)
    else:
        epic = resolve_epic(tree, args.epic, cwd)
        if args.action == "edit":
            _edit_fields(args, lambda: edit_epic(epic, due=args.due, scores=dict(args.score)))
            return _retitled(tree, resolve_epic(tree, str(epic.path), cwd), args) or 0
        elif args.action == "close":
            close_todo(epic, today, wontfix=args.wontfix)
        else:
            reopen_todo(epic, today)
        print(epic.path)
        if args.action == "close":
            for child in epic_children(epic.path, [*tree.issues(), *tree.todos()]):
                if child.is_open:
                    print(f'{child.project}: "{child.title}" is still open')
    return 0


def _run_tree(args, env, cwd):
    config_home = default_config_home(env)
    path = Path(cwd) / Path(args.path).expanduser() if getattr(args, "path", None) else None
    if args.action in ("init", "set"):
        before = read_user_config(config_home).realm
        if args.action == "init":
            root = init_tree(path, config_home=config_home)
            print(f"Created {root}")
        else:
            set_realm(path, config_home=config_home)
            root = path.resolve()
        if before and before != root:
            print(f"It replaces {before} as your realm; the files there stay.")
    elif args.action == "which":
        try:
            found = locate(cli_root=getattr(args, "realm", None), env=env, cwd=cwd, config_home=config_home)
        except MuspelError as err:
            print(f"muspel: {err}", file=sys.stderr)
            return 1
        print(f"{found.root} ({found.reason})")
    return 0


def _run(args, env, cwd, today):
    if args.command == "realm":
        return _run_tree(args, env, cwd)

    config_home = default_config_home(env)
    tree = Tree(find_root(cli_root=args.realm, env=env, cwd=cwd, config_home=config_home), today=today)

    if args.command == "project":
        return _run_project(args, tree, cwd, config_home)
    if args.command == "issue":
        return _run_issue(args, tree, cwd, today, config_home)
    if args.command == "todo":
        return _run_todo(args, tree, cwd, today, config_home)
    if args.command == "epic":
        return _run_epic(args, tree, cwd, today, config_home)
    if args.command == "draft":
        return _run_draft(args, tree, cwd, today, config_home)
    if args.command == "list":
        return _run_list(args, tree)
    if args.command == "forge":
        if args.fetch and args.check:
            raise MuspelError("--fetch writes the cache; it can not run with --check")
        findings = check_tree(tree, today=today)
        errors = sum(1 for f in findings if f.level == "error" or args.strict)
        check = args.check or bool(errors)
        fetched = fetch_upstream(tree, today=today) if args.fetch and not check else None
        if fetched and not args.json:
            _print_fetched(fetched)
        result = generate(tree, today=today, check=check, prune=args.prune)
        if args.json:
            print(
                json.dumps(
                    {
                        **json_header(tree.root),
                        "check": check,
                        **({"fetched": fetched.to_json()} if fetched else {}),
                        **_findings_json(tree, findings),
                        "changed": [str(p.relative_to(tree.root)) for p in result.changed],
                        "deleted": [str(p.relative_to(tree.root)) for p in result.deleted],
                        "linked_from": {
                            str(p.relative_to(tree.root)): [str(f.relative_to(tree.root)) for f in files]
                            for p, files in result.linked_from.items()
                            if files
                        },
                        "moves": [m.to_json(tree.root) for m in result.moves],
                        "numbered": [
                            {
                                "ref": n.ref,
                                "from": str(n.old.relative_to(tree.root)),
                                "to": str(n.new.relative_to(tree.root)),
                            }
                            for n in result.numbered
                        ],
                        **_generated_touched(result, check).to_json(),
                    },
                    indent=2,
                )
            )
        else:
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
            return 1 if result.changed or result.deleted or result.numbered else 0
    elif args.command == "history":
        if args.project:
            tree.require_project(args.project)
        since = _date(args.since) if args.since else None
        until = _date(args.until) if args.until else None
        result = history(tree, project=args.project, since=since, until=until, include_wontfix=args.wontfix)
        print(result.to_json(tree.root) if args.json else history_markdown(result, Path(cwd)), end="")
        if args.json:
            print()
    return 0


CAPTURE_RULES = {
    "always": "Findings: before the turn ends, write each finding (a defect, a risk, an open question) to a muspel "
    "issue note, and each decision to the note it concerns; search the realm for an existing note first, and say in "
    "the reply where it was written. Never leave a finding only in the chat.",
    "ask": "Findings: at the end of a turn, list the findings (defects, risks, open questions) that are not in a "
    "muspel issue note yet, and offer to write them.",
    "off": "",
}
NOW_LIMIT = 5


def _session_start(payload, env):
    cwd = payload.get("cwd") or "."
    try:
        tree = Tree(find_root(env=env, cwd=cwd, config_home=default_config_home(env)))
        capture = tree.config.capture
    except MuspelError:
        return 0
    lines = [f"muspel: the realm is {tree.root}. Use the muspel skill to plan, record or report work."]
    project = which_project(tree, cwd, config_home=default_config_home(env))
    if project:
        lines.append(f"This repo is project `{project}`.")
        try:
            rows = roadmap_rows(tree, project, "now")
        except MuspelError:
            rows = None
        if rows is not None:
            lines.append("Now:" if rows else "Now: nothing planned.")
            for rank, path in enumerate(rows[:NOW_LIMIT], 1):
                title = parse_note(path.read_text())[1] if path.is_file() else path.stem
                lines.append(f"- {project}:now:{rank} {title}")
            if len(rows) > NOW_LIMIT:
                lines.append(f"- … {len(rows) - NOW_LIMIT} more in {project}'s ROADMAP.md")
            drafts = sum(1 for e in tree.drafts() if e.project == project)
            if drafts:
                lines.append(f"Drafts: {drafts} to triage.")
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
        tree = Tree(root, today=today)
        if path.name in ("ROADMAP.md", "HISTORY.md"):
            try:
                stale = path.resolve() in [p.resolve() for p in generate(tree, today=today, check=True).changed]
            except MuspelError:
                return 0
            if stale:
                print(
                    f"muspel: {path.relative_to(tree.root)} differs from what `muspel forge` writes. The tables "
                    "and HISTORY.md are generated: edit the issue notes (or use `muspel issue ...`), then run "
                    "`muspel forge`.",
                    file=sys.stderr,
                )
                return 2
            return 0
        errors = [f for f in check_tree(tree, today=today) if f.level == "error" and f.path.resolve() == path.resolve()]
        for finding in errors:
            print(f"muspel: {finding.format(tree.root)}", file=sys.stderr)
        return 2 if errors else 0
    if payload.get("stop_hook_active"):
        return 0
    try:
        tree = Tree(
            find_root(env=env, cwd=payload.get("cwd") or ".", config_home=default_config_home(env)), today=today
        )
        result = generate(tree, today=today, check=True)
    except MuspelError:
        return 0
    if result.changed or result.deleted or result.numbered:
        paths = result.changed + result.deleted + [n.old for n in result.numbered]
        files = ", ".join(str(p.relative_to(tree.root)) for p in paths)
        print(
            f"muspel: roadmaps in {tree.root} are out of date ({files}). Run `muspel forge`, "
            "and tell the user the rank changes it prints.",
            file=sys.stderr,
        )
        return 2
    return 0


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
    except MuspelError as err:
        print(f"muspel: {err}", file=sys.stderr)
        return 2
