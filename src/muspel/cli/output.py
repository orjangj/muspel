"""What commands print: JSON documents with their header, the tables of the list commands, and the lines of
forge and the log."""

import datetime
import json
import shutil
import sys

from muspel import snapshot
from muspel.model import BLOCKED, DRAFT, EPIC
from muspel.render import json_header, link_text, list_priority, text_table
from muspel.repo import ignored
from muspel.upstream import short_ref

COLUMNS = ["ID", "TYPE", "STATUS", "PLAN", "DUE", "P", "TITLE"]
EXTRA_COLUMNS = {
    "DONE": lambda row: f"{row['done']}/{row['total']}" if row["total"] is not None else "",
    "LINKS": lambda row: link_text(row["open_blocker_refs"], row["raised_by"]),
    "UPSTREAM": lambda row: short_ref(row["upstream"]),
}
PROJECT_COLUMNS = ["PROJECT", "NOW", "NEXT", "BACKLOG", "DRAFTS", "REPOS", "DESCRIPTION"]


def print_json(root, **keys):
    """A `--json` document: the header of the realm at root, then keys."""
    print(json.dumps({**json_header(root), **keys}, indent=2))


def warn(text):
    print(f"muspel: warning: {text}", file=sys.stderr)


def touched_json(tree, touched):
    """The files a command wrote and removed, less those git ignores, and the frontmatter keys it dropped, as JSON
    keys."""
    skip = ignored(tree.root, [*touched.written, *touched.removed])
    return {
        **{
            key: [str(p) for p in paths if p not in skip]
            for key, paths in [("written", touched.written), ("removed", touched.removed)]
        },
        "dropped": dropped(tree.root, touched),
    }


def dropped(root, touched):
    """Each frontmatter key the command's writes dropped, as {ref, key}; ref is the note's path when it has none."""
    result = []
    for path, key in touched.dropped:
        relative = path.relative_to(root) if path.is_relative_to(root) else path
        result.append({"ref": snapshot.note_ref(relative) or str(relative), "key": key})
    return result


def print_written(ctx, as_json, path, **extra):
    """The path a command wrote, or with --json the path, every file written and removed, and extra keys."""
    if as_json:
        print_json(ctx.tree.root, path=str(path), **touched_json(ctx.tree, ctx.touched), **extra)
    else:
        print(path)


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


def _width(paths=False):
    return shutil.get_terminal_size().columns if sys.stdout.isatty() and not paths else None


def print_rows(ctx, rows, as_json=False, paths=False):
    """The rows of `list`, `issue list` and `issue search`, as JSON or as a table: the commands choose the rows,
    never the columns. DONE, LINKS and UPSTREAM come after TITLE when a row has a value for them, PATH with paths.
    An epic's children follow it, their titles indented."""
    if as_json:
        print_json(ctx.tree.root, issues=rows)
        return
    shown = []
    for row in rows:
        shown += [(row, ""), *((child, "  ") for child in row.get("children", []))]
    extra = [name for name, cell in EXTRA_COLUMNS.items() if any(cell(row) for row, _ in shown)]
    lines = []
    for row, indent in shown:
        planned = row["type"] != EPIC and row["status"] == "open" and row["plan"]
        priority = list_priority(row["priority"], row["effective_priority"] if row["raised_by"] else None)
        line = [_ref(row), row["type"] or "-", _shown_status(row), row["plan"] if planned else "-"]
        line += [_days(row["effective_due"], ctx.today), priority or "-", indent + row["title"]]
        line += [EXTRA_COLUMNS[name](row) for name in extra]
        lines.append([*line, row["path"]] if paths else line)
    headers = [*COLUMNS, *extra, *(["PATH"] if paths else [])]
    print(text_table(headers, lines, width=_width(paths), cut=COLUMNS.index("TITLE")))


def print_projects(rows):
    """The table of `project list`: open issues per section, then drafts and the number of repos; the description
    is cut to fit a terminal, as TITLE is."""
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
    print(text_table(PROJECT_COLUMNS, lines, width=_width()))


def print_log(tree, entries, as_json):
    if as_json:
        print_json(tree.root, entries=[e.to_json() for e in entries])
    else:
        for entry in entries:
            print(entry.line())
