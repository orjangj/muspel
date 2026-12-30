"""Command line: `muspel <command>`. Exit codes: 0 ok, 1 `forge` found errors or stale files, 2 usage or realm error."""

import argparse
import datetime
import functools
import json
import os
import shlex
import shutil
import sys
from pathlib import Path

from muspel import __version__, files, snapshot
from muspel import graph as graph_walk
from muspel.check import check_tree
from muspel.model import (
    BLOCKED,
    DRAFT,
    EPIC,
    EVIDENCE,
    LIST_STATUSES,
    PLANS,
    RANKED_TYPES,
    TYPES,
    Epic,
    parse_note,
)
from muspel.ops import (
    SORTS,
    SUBTYPE_TO_TYPE,
    Touched,
    apply_link,
    close_epic,
    close_issue,
    delete_note,
    edit_epic,
    edit_issue,
    edit_project,
    epic_from_issue,
    epics_json,
    fetch_upstream,
    issues_json,
    link_repo,
    list_json,
    merge_note,
    new_epic,
    new_issue,
    notes_json,
    plan_link,
    projects_json,
    reopen_epic,
    reopen_issue,
    resolve_epic,
    resolve_note,
    retitle,
    search_issues,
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
from muspel.repo import checkout_repo
from muspel.restore import restore as restore_note
from muspel.restore import show_at
from muspel.snapshot_log import check_since, note_diff, note_log, realm_log
from muspel.tree import (
    PROJECT_FILE,
    MuspelError,
    Tree,
    add_project,
    default_config_home,
    find_root,
    init_realm,
    locate,
    read_user_config,
    set_realm,
    tree_above,
)
from muspel.upstream import short_ref


def _date(text):
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise MuspelError(f"date '{text}' must be YYYY-MM-DD") from None


# The Claude Code session a command runs in; its snapshots carry it as a `Session:` trailer.
SESSION_ENV = "CLAUDE_CODE_SESSION_ID"

TYPE_FILTERS = [*RANKED_TYPES, *(sub for kind in RANKED_TYPES for sub in TYPES[kind].subtypes), EPIC]
TYPE_FILTER_HELP = (
    "only issues of this type or subtype (repeatable): " + ", ".join(TYPE_FILTERS) + "; epic lists the epics alone"
)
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
    "set a score input: business_value, risk_reduction, and job_size for any type but epic. Repeat for several. "
    "time_criticality comes from the due date"
)
DUE_HELP = "the date the work is due; it sets time_criticality, as does its epic's due date"
ROOT_HELP = (
    "the realm to use (default: MUSPEL_REALM, a muspel.toml above the working directory, then your realm; see "
    "`muspel realm which`)"
)
ISSUE_HELP = (
    "an id (<project>:<id>), a rank (<project>:<now|next|backlog|epics|drafts>:<n> or <now|next|epics>:<n>) or a "
    "note path"
)
NEW_TYPES = [*RANKED_TYPES, *SUBTYPE_TO_TYPE, EPIC]
PARENT_HELP = "the epic: an id (<project>:<id>), a rank (<project>:epics:<n>) or a note path"
BLOCKER_HELP = "an issue it waits for (a reference or a path) or a URL; repeatable"
LOG_ALL_HELP = "show each snapshot; a run of the same change by one session is one entry by default"
AT_HELP = "a snapshot: its id or a prefix of one, or a date YYYY-MM-DD for the last snapshot of that day"
PROJECT_HELP = "the project (default: the project of the current checkout)"


# Built once per process: a run of muspel parses one command line, and tests call `main` thousands of times.
@functools.cache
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
    p = command(trees, "init", "create a realm that keeps snapshots of every change, and make it your realm")
    p.add_argument("path")
    p.add_argument(
        "--adopt", action="store_true", help="take the first snapshot in an existing git repo that holds this realm"
    )
    p.add_argument("--no-snapshots", action="store_true", help="write a new realm that keeps no snapshots")
    p = command(trees, "set", "make an existing realm your realm")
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
    p.add_argument("-m", "--message", help="why the notes changed; it goes in the body of the snapshots forge takes")
    p.add_argument("--json", action="store_true")
    p = command(top, "log", "list the realm's snapshots, newest first, folding runs of small ones")
    p.add_argument("-p", "--project", help="only snapshots that touched this project")
    p.add_argument("--since", metavar="YYYY-MM-DD")
    p.add_argument("--all", action="store_true", help=LOG_ALL_HELP)
    p.add_argument("--json", action="store_true")
    p = command(top, "history", "closed issues, as markdown or JSON")
    p.add_argument("-p", "--project")
    p.add_argument("--since", metavar="YYYY-MM-DD")
    p.add_argument("--until", metavar="YYYY-MM-DD")
    p.add_argument("--wontfix", action="store_true", help="include issues closed as won't fix")
    p.add_argument("--json", action="store_true")

    # Projects.
    p = command(top, "list", "list epics and issues in one table")
    p.add_argument("-p", "--project", help="only this project; every project by default")
    p.add_argument("--status", choices=LIST_STATUSES, help=STATUS_FILTER_HELP)
    p.add_argument("--all", action="store_true", help=ALL_HELP)
    p.add_argument("--sort", choices=list(SORTS), default="rank", help=SORT_HELP + "; any but rank mixes kinds")
    p.add_argument(
        "--type", action="append", choices=TYPE_FILTERS, metavar="TYPE", help=TYPE_FILTER_HELP + "; only issues"
    )
    p.add_argument("--json", action="store_true")
    group = command(top, "graph", "walk the boundaries: what a change reaches, what a participant relies on")
    sub = group.add_subparsers(dest="action", required=True, metavar="<action>")
    for name, text in (
        ("consumers", "list what a change in a participant or on a boundary reaches, all the way down"),
        ("providers", "list what a participant relies on, all the way up"),
    ):
        p = command(sub, name, text)
        p.add_argument("participant", nargs="?", help="a project, repo (URL or short name) or participant")
        p.add_argument("--boundary", metavar="NAME", help="start at a boundary instead of a participant")
        p.add_argument("--depth", type=int, metavar="N", help="stop N hops from the start; no limit by default")
        p.add_argument("--json", action="store_true")
    group = command(top, "project", "add, edit, link and list projects")
    sub = group.add_subparsers(dest="action", required=True, metavar="<action>")
    p = command(sub, "add", "add a project")
    p.add_argument("project")
    p.add_argument("description")
    p.add_argument("--repo", action="append", default=[], metavar="PATH", help="link a checkout (repeatable)")
    p.add_argument("--json", action="store_true", help="print the path and every file written and removed")
    p = command(sub, "link", "link a checkout or folder to a project (a folder with no remote: on this machine only)")
    p.add_argument("project")
    p.add_argument("path", nargs="?", default=".")
    p.add_argument("--json", action="store_true", help="print what was linked and every file written")
    p = command(sub, "edit", "change a project's description; its repos stay")
    p.add_argument("project")
    p.add_argument("--description", required=True)
    p.add_argument("--json", action="store_true", help="print the path and every file written and removed")
    command(sub, "which", "print the project of the current checkout; exit 1 when it is not linked")
    p = command(sub, "list", "list projects with their open-issue counts")
    p.add_argument("--json", action="store_true")

    # Issues.
    group = command(top, "issue", "create, change and find issues")
    sub = group.add_subparsers(dest="action", required=True, metavar="<action>")
    p = command(sub, "new", "write a new issue note and print its path; without a type or score it is a draft")
    p.add_argument("title")
    p.add_argument(
        "--type",
        choices=NEW_TYPES,
        metavar="TYPE",
        help=f"one of {', '.join(NEW_TYPES)}; a subtype sets its type too. Leave out for a draft",
    )
    p.add_argument("-p", "--project", help=PROJECT_HELP)
    p.add_argument("--template", metavar="FILE")
    p.add_argument("--parent", metavar="EPIC", help=PARENT_HELP)
    p.add_argument("--blocked-by", action="append", default=[], metavar="NOTE|URL", help=BLOCKER_HELP)
    p.add_argument("--score", action="append", default=[], type=_score, metavar="NAME=VALUE", help=SCORE_HELP)
    p.add_argument("--due", metavar="YYYY-MM-DD", help=DUE_HELP)
    p.add_argument(
        "--evidence",
        action="append",
        type=_evidence,
        metavar="E[,E]",
        help=f"one or more of {EVIDENCE}; a bug needs it",
    )
    p.add_argument("--json", action="store_true", help="print the path and every file written and removed")
    p = command(sub, "show", "print issue notes")
    p.add_argument("issues", nargs="+", metavar="issue", help=ISSUE_HELP)
    p.add_argument("--path", action="store_true", help="print only the path")
    p.add_argument("--at", metavar="WHEN", help=AT_HELP + "; it also finds a note deleted since")
    p = command(sub, "list", "list issues; with --type epic, the epics with their progress")
    p.add_argument("-p", "--project")
    p.add_argument("--plan", choices=PLANS)
    p.add_argument("--status", choices=LIST_STATUSES, help=STATUS_FILTER_HELP)
    p.add_argument("--all", action="store_true", help=ALL_HELP)
    p.add_argument("--sort", choices=list(SORTS), default="rank", help=SORT_HELP)
    p.add_argument("--parent", metavar="EPIC", help=PARENT_FILTER_HELP)
    p.add_argument("--type", action="append", choices=TYPE_FILTERS, metavar="TYPE", help=TYPE_FILTER_HELP)
    p.add_argument("--children", action="store_true", help="with --type epic: list each epic's issues below it")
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
    p.add_argument(
        "--type",
        choices=NEW_TYPES,
        metavar="TYPE",
        help=f"one of {', '.join(NEW_TYPES)}; a subtype sets its type too, and epic makes the issue an epic in place",
    )
    p.add_argument("--plan", choices=PLANS, help="the roadmap section; a draft stays in the backlog")
    p.add_argument("--due", metavar="YYYY-MM-DD", help=DUE_HELP + "; '' to clear")
    p.add_argument("--subtype", help="feature: new, enhancement; task: maintenance, investigation; '' to clear")
    p.add_argument("--parent", metavar="EPIC", help=PARENT_HELP + "; '' to clear")
    lists = p.add_argument_group(
        "list options", "each is repeatable and replaces its list, or with --append or --remove edits it; '' clears it"
    )
    lists.add_argument(
        "--evidence", action="append", type=_evidence, metavar="E[,E]", help=f"one or more of {EVIDENCE}"
    )
    lists.add_argument("--upstream", action="append", metavar="URL", help="an issue or pull request tracking the work")
    lists.add_argument("--blocked-by", action="append", metavar="NOTE|URL", help="a note or URL it waits for")
    lists.add_argument(
        "--projects", action="append", type=_names, metavar="P[,P]", help="for an issue in shared: a project it affects"
    )
    mode = lists.add_mutually_exclusive_group()
    mode.add_argument("--append", dest="list_mode", action="store_const", const="append", help="add to the lists")
    mode.add_argument("--remove", dest="list_mode", action="store_const", const="remove", help="drop from the lists")
    _title_options(p)
    p = command(
        sub, "close", "close an issue: set status and since, add an Outcome section; for an epic, list open children"
    )
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("--wontfix", action="store_true", help="close as won't fix, without an Outcome section")
    p.add_argument(
        "--json",
        action="store_true",
        help="print the path, every file written, and the issues it unblocks or the epic's open children",
    )
    p = command(sub, "delete", "delete an issue nothing links to; merge it instead when its text matters")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("--json", action="store_true", help="print the file removed")
    p = command(sub, "merge", "merge an issue into another: its text is appended, links to it are repointed")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument(
        "--into", required=True, metavar="ISSUE", help="the issue that stays: of the same type, or any for a draft"
    )
    p.add_argument("--json", action="store_true", help="print the path and every file written and removed")
    p = command(sub, "log", "list the snapshots that touched a note, through retitles, transfers and merges")
    p.add_argument("issue", help=ISSUE_HELP + "; a reference for a deleted note")
    p.add_argument("--all", action="store_true", help=LOG_ALL_HELP)
    p.add_argument("--json", action="store_true")
    p = command(sub, "diff", "show a note's change: its last one, or every one since a snapshot")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("--since", metavar="WHEN", help=AT_HELP)
    p = command(
        sub,
        "restore",
        "write back a note's text from a snapshot: the body of a live note under its current frontmatter, or a "
        "deleted note whole, with its evidence",
    )
    p.add_argument("issue", help=ISSUE_HELP + "; a reference for a deleted note")
    p.add_argument(
        "--at", metavar="WHEN", help=AT_HELP + "; for a deleted note, the last snapshot that held it by default"
    )
    p.add_argument("--json", action="store_true", help="print the path and every file written and removed")
    p = command(sub, "reopen", "reopen a closed issue")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("--json", action="store_true", help="print the path and every file written and removed")
    p = command(sub, "transfer", "move an issue or epic to another project, keeping links to and from it")
    p.add_argument("issue", help=ISSUE_HELP)
    p.add_argument("project")
    p.add_argument("--json", action="store_true", help="print the new path and every file written and removed")
    p.add_argument("--projects", type=_names, metavar="P[,P]", help="when moving into shared: the projects it affects")

    p = top.add_parser("hook", parents=[common])  # no help: used by the Claude Code plugin, not listed
    p.add_argument("event", choices=["session-start", "post-edit", "stop", "session-end"])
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
    """Run edit, the field changes of an edit command, and say whether it wrote; with --title alone there are none,
    and that is fine."""
    try:
        edit()
    except MuspelError as err:
        if args.title is None or not str(err).startswith("nothing to change"):
            raise
        return False
    return True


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
    files.add_trailer(f"Merged-into: {other.ref}")
    _print_moved(tree, merge_note(tree, note, other, today, touched=touched), touched, args.json)
    return 0


def _names(text):
    return [v.strip() for v in text.split(",") if v.strip()]


def _run_list(args, tree):
    text = notes_json(
        tree, project=args.project, status=args.status, include_closed=args.all, sort=args.sort, types=args.type
    )
    _print_rows(tree, text, args.json)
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


COLUMNS = ["ID", "TYPE", "STATUS", "PLAN", "DUE", "P", "TITLE"]
EXTRA_COLUMNS = {
    "DONE": lambda row: f"{row['done']}/{row['total']}" if row["total"] is not None else "",
    "LINKS": lambda row: link_text(row["open_blocker_refs"], row["raised_by"]),
    "UPSTREAM": lambda row: short_ref(row["upstream"]),
}


PROJECT_COLUMNS = ["PROJECT", "NOW", "NEXT", "BACKLOG", "DRAFTS", "REPOS", "DESCRIPTION"]


GRAPH_COLUMNS = ["DEPTH", "PARTICIPANT", "CLASS", "PATH"]


def _run_graph(args, tree):
    if (args.participant is None) == (args.boundary is None):
        raise MuspelError("give a participant or --boundary, not both")
    doc = graph_walk.run(tree, args.participant, args.boundary, args.action, args.depth)
    for warning in doc["warnings"]:
        print(f"{warning['path']}: warning: {warning['message']}", file=sys.stderr)
    count = len(doc["reached"])
    verb = "reaches" if args.action == graph_walk.CONSUMERS else "relies on"
    print(f"{args.participant or args.boundary} {verb} {count} participant{'' if count == 1 else 's'}", file=sys.stderr)
    if args.json:
        print(json.dumps({**json_header(tree.root), **doc}, indent=2))
    elif count:
        print(text_table(GRAPH_COLUMNS, graph_walk.table_rows(doc)))
    return 0


def _print_projects(rows):
    """The table of `project list`, from its `--json` rows: open issues per section, then drafts and the number of
    repos; the description is cut to fit a terminal, as TITLE is."""
    lines = [
        [
            row["name"],
            row["now"],
            row["next"],
            row["backlog"],
            row["drafts"],
            len(row["repos"]) or "-",
            row["description"] or "-",
        ]
        for row in rows
    ]
    width = shutil.get_terminal_size().columns if sys.stdout.isatty() else None
    print(text_table(PROJECT_COLUMNS, lines, width=width))


def _print_rows(tree, text, as_json=False, paths=False):
    """The table of `list`, `issue list` and `issue search`, from their `--json` rows: the commands choose the rows,
    never the columns. DONE, LINKS and UPSTREAM come after TITLE when a row has a value for them, PATH with paths.
    An epic's children follow it, their titles indented."""
    if as_json:
        print(text)
        return
    rows = []
    for row in json.loads(text)["issues"]:
        rows += [(row, ""), *((child, "  ") for child in row.get("children", []))]
    extra = [name for name, cell in EXTRA_COLUMNS.items() if any(cell(row) for row, _ in rows)]
    today = tree.today or datetime.date.today()
    lines = []
    for row, indent in rows:
        planned = row["type"] != EPIC and row["status"] == "open" and row["plan"]
        priority = list_priority(row["priority"], row["effective_priority"] if row["raised_by"] else None)
        line = [_ref(row), row["type"] or "-", _shown_status(row), row["plan"] if planned else "-"]
        line += [_days(row["effective_due"], today), priority or "-", indent + row["title"]]
        line += [EXTRA_COLUMNS[name](row) for name in extra]
        lines.append([*line, row["path"]] if paths else line)
    headers = [*COLUMNS, *extra, *(["PATH"] if paths else [])]
    width = shutil.get_terminal_size().columns if sys.stdout.isatty() and not paths else None
    print(text_table(headers, lines, width=width, cut=COLUMNS.index("TITLE")))


def _print_generated(tree, result, check):
    prefix = "would " if check else ""
    for n in result.numbered:
        print(f"{'would number' if check else 'numbered'} {n.ref} {n.old.relative_to(tree.root)} -> {n.new.name}")
    for r in result.repaired:
        print(f"{prefix}repair link in {r.path.relative_to(tree.root)}: {r.old} -> {r.new}")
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
    if not check and not result.changed and not result.numbered and not result.repaired:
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
        for path in [*result.deleted, *result.removed]:
            touched.remove(path)
    return touched


def _print_moved(tree, new, touched, as_json):
    if as_json:
        print(json.dumps({**json_header(tree.root), "path": str(new), **touched.to_json()}, indent=2))
    else:
        print(new)


def _print_written(tree, touched, as_json, path, **extra):
    """The path a command wrote, or with --json the path, every file written and removed, and extra keys."""
    if as_json:
        print(json.dumps({**json_header(tree.root), "path": str(path), **touched.to_json(), **extra}, indent=2))
    else:
        print(path)


def _run_project(args, tree, cwd, config_home, touched):
    if args.action == "add":
        plans = [plan_link(tree, args.project, Path(cwd) / repo, config_home=config_home) for repo in args.repo]
        add_project(tree, args.project, args.description)
        for plan in plans:
            apply_link(tree, args.project, plan, config_home=config_home)
        _print_written(tree, touched, args.json, tree.project_dir(args.project))
    elif args.action == "link":
        linked = link_repo(tree, args.project, Path(cwd) / args.path, config_home=config_home)
        if args.json:
            print(json.dumps({**json_header(tree.root), "linked": str(linked), **touched.to_json()}, indent=2))
        else:
            print(linked)
    elif args.action == "edit":
        edit_project(tree, args.project, args.description)
        _print_written(tree, touched, args.json, tree.project_dir(args.project) / PROJECT_FILE)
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
            _print_projects(json.loads(text)["projects"])
    return 0


LIST_OPTIONS = ("evidence", "upstream", "blocked_by", "projects")
ISSUE_ONLY = ("subtype", "parent", *LIST_OPTIONS, "list_mode")


def _project_of(args, tree, cwd, config_home):
    project = args.project or which_project(tree, cwd, config_home=config_home)
    if project is None:
        raise MuspelError("no project given (-p), and this folder is not linked to a project")
    return project


def _new(args, tree, cwd, today, config_home):
    project = _project_of(args, tree, cwd, config_home)
    kind, title = args.type or "", args.title
    if kind == EPIC:
        if args.parent or args.blocked_by or args.template:
            raise MuspelError(
                "an epic has no parent, blockers or template; leave out --parent, --blocked-by and --template"
            )
        return new_epic(tree, project, title, today, due=args.due or "", scores=dict(args.score))
    return new_issue(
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
        evidence=[v for values in args.evidence or [] for v in values],
    )


def _given(args, names):
    """The options among names that the command line set."""
    return [n for n in names if getattr(args, n) not in (None, [])]


def _list_values(args):
    """The values of each list option given, by key: repeated options and comma lists in one list, '' left out."""
    values = {}
    for key in LIST_OPTIONS:
        given = getattr(args, key)
        if given is not None:
            flat = [v for item in given for v in (item if isinstance(item, list) else [item])]
            values[key] = [v for v in flat if v]
    return values


def _edit(args, tree, note, cwd, today):
    """`issue edit`: an epic takes its due date and score; `--type epic` makes an issue an epic in place; any other
    edit changes the issue's fields. --title goes last, so it renames the file the edits wrote."""
    touched = Touched()
    if isinstance(note, Epic):
        if args.type and args.type != EPIC:
            raise MuspelError("an epic stays an epic; write a new issue for work of its own")
        if _given(args, (*ISSUE_ONLY, "plan")):
            raise MuspelError("an epic takes only --due, --score and --title")
        if _edit_fields(args, lambda: edit_epic(note, due=args.due, scores=dict(args.score))):
            touched.write(note.path)
    elif args.type == EPIC:
        others = _given(args, (*ISSUE_ONLY, "plan"))
        if others:
            option = others[0].replace("_", "-")
            raise MuspelError(f"--type epic takes only --due, --score and --title; leave out --{option}")
        epic_from_issue(tree, note, today, touched=touched, scores=dict(args.score), due=args.due)
    else:
        updates = {
            key: getattr(args, key) for key in ["type", "subtype", "due", "plan"] if getattr(args, key) is not None
        }
        parent = args.parent
        if parent == "":
            updates["parent"], parent = "", None
        edited = _edit_fields(
            args,
            lambda: edit_issue(
                tree,
                note,
                today,
                updates=updates,
                parent=parent,
                lists=_list_values(args),
                mode=args.list_mode or "replace",
                cwd=cwd,
                scores=dict(args.score),
            ),
        )
        if edited:
            touched.write(note.path)
    note = resolve_note(tree, str(note.path), cwd)
    path = note.path
    if args.title is not None:
        path = retitle(tree, note, args.title, keep_name=args.keep_name, touched=touched)
    _print_moved(tree, path, touched, args.json)


def _list(args, tree, cwd):
    if EPIC not in (args.type or []):
        if args.children:
            raise MuspelError("--children lists the children of epics; give it with --type epic")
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
        return _print_rows(tree, text, args.json, paths=args.paths)
    if args.type != [EPIC] or args.plan or args.parent:
        raise MuspelError("--type epic lists the epics alone; leave out other types, --plan and --parent")
    text = epics_json(
        tree,
        project=args.project,
        status=args.status,
        include_closed=args.all,
        children=args.children,
        sort=args.sort,
    )
    _print_rows(tree, text, args.json, paths=args.paths)


def _run_issue(args, tree, cwd, today, config_home, touched):
    if args.action == "new":
        _print_written(tree, touched, args.json, _new(args, tree, cwd, today, config_home))
    elif args.action == "show" and args.at:
        for arg in args.issues:
            path, sha, day, text = show_at(tree, arg, args.at, cwd)
            print(path if args.path else f"{path} at {sha[:7]} {day}\n\n{text}")
    elif args.action == "show":
        for arg in args.issues:
            path = resolve_note(tree, arg, cwd).path
            print(path if args.path else f"{path}\n\n{path.read_text()}")
    elif args.action == "log":
        _print_log(tree, note_log(tree, args.issue, cwd, every=args.all), args.json)
    elif args.action == "diff":
        print(note_diff(tree, args.issue, args.since, cwd), end="")
    elif args.action == "restore":
        _print_written(tree, touched, args.json, restore_note(tree, args.issue, args.at, cwd))
    elif args.action == "list":
        _list(args, tree, cwd)
    elif args.action == "search":
        _print_rows(tree, issues_json(tree, search_issues(tree, args.text)), args.json)
    elif args.action == "edit":
        _edit(args, tree, resolve_note(tree, args.issue, cwd), cwd, today)
    elif args.action in ("delete", "merge"):
        note = resolve_note(tree, args.issue, cwd)
        other = resolve_note(tree, args.into, cwd) if args.action == "merge" else None
        return _delete_or_merge(tree, note, other, args, today)
    elif args.action == "transfer":
        touched = Touched()
        issue = resolve_note(tree, args.issue, cwd)
        old = issue.ref
        new = transfer_issue(tree, issue, args.project, projects=args.projects, touched=touched)
        files.add_trailer(f"Transferred: {old} -> {snapshot.note_ref(new.relative_to(tree.root))}")
        _print_moved(tree, new, touched, args.json)
    else:
        note = resolve_note(tree, args.issue, cwd)
        epic = isinstance(note, Epic)
        if args.action == "reopen":
            (reopen_epic if epic else reopen_issue)(note, today)
            _print_written(tree, touched, args.json, note.path)
            return 0
        (close_epic if epic else close_issue)(note, today, wontfix=args.wontfix)
        if epic:
            listed, key, line = (
                [c for c in epic_children(note.path, tree.issues()) if c.is_open],
                "open_children",
                "is still open",
            )
        else:
            listed, key, line = unblocked_by(tree, note.path), "unblocked", "unblocked"
        _print_written(tree, touched, args.json, note.path, **{key: [str(n.path) for n in listed]})
        if not args.json:
            for other in listed:
                print(f'{other.project}: "{other.title}" {line}')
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
        return
    print(f"Snapshots: started, first snapshot {done.snapshot[:7]}")


def _run_tree(args, env, cwd):
    config_home = default_config_home(env)
    path = Path(cwd) / Path(args.path).expanduser() if getattr(args, "path", None) else None
    if args.action in ("init", "set"):
        before = read_user_config(config_home).realm
        if args.action == "init":
            done = init_realm(path, adopt=args.adopt, snapshots=not args.no_snapshots, config_home=config_home)
            root = done.root
            _print_init(done)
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


def _run(args, env, cwd, today, argv):
    if args.command == "realm":
        return _run_tree(args, env, cwd)

    config_home = default_config_home(env)
    tree = Tree(find_root(cli_root=args.realm, env=env, cwd=cwd, config_home=config_home), today=today)
    with files.recording() as touched:
        try:
            return _dispatch(args, tree, cwd, today, config_home, touched, env)
        finally:
            if args.command != "forge":  # forge takes its own snapshots
                _snapshot(tree.root, touched, _command_name(args), argv, env)


def _changed_paths(touched):
    return [*touched.removed, *touched.written]


def _take(root, snapshots, take):
    """Run one of forge's snapshots and add it to the list; a failure is a warning, the rest still run."""
    try:
        sha = take()
    except MuspelError as err:
        print(f"muspel: warning: no snapshot taken: {err}", file=sys.stderr)
        return
    if sha:
        snapshots.append({"commit": sha, "subject": snapshot.subject(root, sha)})


def _print_log(tree, entries, as_json):
    if as_json:
        print(json.dumps({**json_header(tree.root), "entries": [e.to_json() for e in entries]}, indent=2))
    else:
        for entry in entries:
            print(entry.line())


def _command_name(args):
    action = getattr(args, "action", None)
    return f"{args.command} {action}" if action else args.command


def _snapshot(root, touched, command, argv, env):
    """Commit what the command wrote and removed in the realm as one snapshot. A failed snapshot is a warning: the
    command's own work is done."""
    paths = [p for p in _changed_paths(touched) if p.is_relative_to(root)]
    if not paths or not snapshot.enabled(root):
        return
    relative = [p.relative_to(root) for p in paths]
    message = snapshot.message(
        command,
        relative,
        [shlex.join(["muspel", *argv])],
        session=env.get(SESSION_ENV),
        trailers=touched.trailers,
    )
    try:
        snapshot.commit(root, relative, message)
    except MuspelError as err:
        print(f"muspel: warning: no snapshot taken: {err}", file=sys.stderr)


def _dispatch(args, tree, cwd, today, config_home, touched, env):
    if args.command == "project":
        return _run_project(args, tree, cwd, config_home, touched)
    if args.command == "issue":
        return _run_issue(args, tree, cwd, today, config_home, touched)
    if args.command == "list":
        return _run_list(args, tree)
    if args.command == "graph":
        return _run_graph(args, tree)
    if args.command == "forge":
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
        session = env.get(SESSION_ENV)
        if snapshots is not None:
            if session:
                _take(tree.root, snapshots, lambda: snapshot.commit_pending(tree.root, session, body))
            outside = snapshot.unclaimed(tree.root, snapshot.claimed(tree.root))
            if outside:
                text = snapshot.message("edit outside muspel", outside, body)
                _take(tree.root, snapshots, lambda: snapshot.commit(tree.root, outside, text))
            snapshot.drop_stale(tree.root)
        result = generate(tree, today=today, check=check, prune=args.prune)
        if snapshots is not None:
            paths = [p.relative_to(tree.root) for p in _changed_paths(_generated_touched(result))]
            if paths:
                text = snapshot.message("forge", [], [*body, "muspel forge"], session=session)
                _take(tree.root, snapshots, lambda: snapshot.commit(tree.root, paths, text))
            snapshot.maintain(tree.root)
        if not args.json:
            for taken in snapshots or []:
                print(f"snapshot {taken['commit'][:7]} {taken['subject']}")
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
                        "evidence": {
                            str(p.relative_to(tree.root)): [str(f.relative_to(tree.root)) for f in folders]
                            for p, folders in result.evidence.items()
                            if folders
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
                        "repaired": [
                            {"path": str(r.path.relative_to(tree.root)), "from": r.old, "to": r.new}
                            for r in result.repaired
                        ],
                        **_generated_touched(result, check).to_json(),
                        "snapshots": snapshots,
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
            return 1 if result.changed or result.deleted or result.numbered or result.repaired else 0
    elif args.command == "log":
        entries = realm_log(tree, project=args.project, since=check_since(args.since), every=args.all)
        _print_log(tree, entries, args.json)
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


BOUNDARY_LIMIT = 10
IMPACT_RULE = "Before you choose a fix direction for a change here, follow Change impact analysis in the muspel skill."


def _boundary_lines(tree, cwd, project):
    """The boundaries the session's project, or else its repo, provides, each with its direct consumers."""
    try:
        found = graph_walk.direct_consumers(tree, project, checkout_repo(cwd)[1])
    except MuspelError:
        return []
    if not found:
        return []
    lines = ["Boundaries: a change here reaches"]
    lines += [f"- {boundary} ({cls}): {', '.join(names)}" for boundary, cls, names in found[:BOUNDARY_LIMIT]]
    if len(found) > BOUNDARY_LIMIT:
        lines.append(f"- … {len(found) - BOUNDARY_LIMIT} more; run `muspel graph consumers --depth 1`")
    return [*lines, IMPACT_RULE]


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
    lines += _boundary_lines(tree, cwd, project)
    if CAPTURE_RULES[capture]:
        lines.append(CAPTURE_RULES[capture])
    print("\n".join(lines))
    return 0


def _record_edit(root, path, session):
    """Add a hand edit inside a realm with snapshots to the session's pending list."""
    try:
        if session and snapshot.enabled(root):
            snapshot.add_pending(root, session, path.resolve().relative_to(root.resolve()))
    except (MuspelError, OSError, ValueError):
        pass


def _commit_turn(root, session):
    """Commit the session's hand edits as one snapshot, at the end of its turn or of the session."""
    if not session:
        return
    try:
        if snapshot.enabled(root):
            snapshot.commit_pending(root, session)
    except (MuspelError, OSError) as err:
        print(f"muspel: warning: no snapshot taken: {err}", file=sys.stderr)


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
        root = tree_above(path.parent) if path.is_absolute() else None
        if root is None:
            return 0
        _record_edit(root, path, payload.get("session_id"))
        if path.suffix != ".md":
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
    try:
        tree = Tree(
            find_root(env=env, cwd=payload.get("cwd") or ".", config_home=default_config_home(env)), today=today
        )
        result = None
        if event == "stop" and not payload.get("stop_hook_active"):
            result = generate(tree, today=today, check=True)
    except MuspelError:
        return 0
    if result is None or not (result.changed or result.deleted or result.numbered):
        _commit_turn(tree.root, payload.get("session_id"))
        return 0
    paths = result.changed + result.deleted + [n.old for n in result.numbered]
    stale = ", ".join(str(p.relative_to(tree.root)) for p in paths)
    print(
        f"muspel: roadmaps in {tree.root} are out of date ({stale}). Run `muspel forge`, "
        "and tell the user the rank changes it prints.",
        file=sys.stderr,
    )
    return 2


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
        return _run(args, env, cwd, today, sys.argv[1:] if argv is None else argv)
    except MuspelError as err:
        print(f"muspel: {err}", file=sys.stderr)
        return 2
