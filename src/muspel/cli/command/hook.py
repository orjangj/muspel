"""`muspel hook <event>`: the Claude Code plugin's hooks. Exit 2 with a message on stderr sends Claude back to work;
0 otherwise, also on any doubt."""

import json
import sys
from pathlib import Path

from muspel import graph, snapshot
from muspel.check import check_tree
from muspel.cli.option import COMMON
from muspel.errors import MuspelError
from muspel.forge import generate
from muspel.model import parse_note
from muspel.note.refs import roadmap_rows
from muspel.projects import which_project
from muspel.repo import checkout_repo
from muspel.tree import Tree, find_root, tree_above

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


def register(top):
    p = top.add_parser("hook", parents=[COMMON])  # no help: used by the Claude Code plugin, not listed
    p.add_argument("event", choices=["session-start", "post-edit", "stop", "session-end"])
    p.set_defaults(run=run, needs_realm=False)


def run(args, ctx):
    try:
        payload = json.load(ctx.stdin)
    except (json.JSONDecodeError, OSError):
        return 0
    if args.event == "session-start":
        return _session_start(payload, ctx)
    if args.event == "post-edit":
        return _post_edit(payload, ctx)
    try:
        root = find_root(env=ctx.env, cwd=payload.get("cwd") or ".", config_home=ctx.config_home)
        tree = Tree(root, today=ctx.today)
        result = None
        if args.event == "stop" and not payload.get("stop_hook_active"):
            result = generate(tree, today=ctx.today, check=True)
    except MuspelError:
        return 0
    if result is None or not result.stale:
        _commit_turn(tree.root, payload.get("session_id"))
        return 0
    stale = ", ".join(str(p.relative_to(tree.root)) for p in result.stale)
    print(
        f"muspel: roadmaps in {tree.root} are out of date ({stale}). Run `muspel forge`, "
        "and tell the user the rank changes it prints.",
        file=sys.stderr,
    )
    return 2


def _session_start(payload, ctx):
    cwd = payload.get("cwd") or "."
    try:
        tree = Tree(find_root(env=ctx.env, cwd=cwd, config_home=ctx.config_home))
        capture = tree.config.capture
    except MuspelError:
        return 0
    lines = [f"muspel: the realm is {tree.root}. Use the muspel skill to plan, record or report work."]
    project = which_project(tree, cwd, config_home=ctx.config_home)
    if project:
        lines.append(f"This repo is project `{project}`.")
        lines += _now_lines(tree, project)
    lines += _boundary_lines(tree, cwd, project)
    if CAPTURE_RULES[capture]:
        lines.append(CAPTURE_RULES[capture])
    print("\n".join(lines))
    return 0


def _now_lines(tree, project):
    """The project's Now list, cut at NOW_LIMIT, and its number of drafts."""
    try:
        rows = roadmap_rows(tree, project, "now")
    except MuspelError:
        return []
    lines = ["Now:" if rows else "Now: nothing planned."]
    for rank, path in enumerate(rows[:NOW_LIMIT], 1):
        title = parse_note(path.read_text(encoding="utf-8"))[1] if path.is_file() else path.stem
        lines.append(f"- {project}:now:{rank} {title}")
    if len(rows) > NOW_LIMIT:
        lines.append(f"- … {len(rows) - NOW_LIMIT} more in {project}'s ROADMAP.md")
    drafts = sum(1 for e in tree.drafts() if e.project == project)
    if drafts:
        lines.append(f"Drafts: {drafts} to triage.")
    return lines


def _boundary_lines(tree, cwd, project):
    """The boundaries the session's project, or else its repo, provides, each with its direct consumers."""
    try:
        found = graph.direct_consumers(tree, project, checkout_repo(cwd)[1])
    except MuspelError:
        return []
    if not found:
        return []
    lines = ["Boundaries: a change here reaches"]
    lines += [f"- {boundary} ({cls}): {', '.join(names)}" for boundary, cls, names in found[:BOUNDARY_LIMIT]]
    if len(found) > BOUNDARY_LIMIT:
        lines.append(f"- … {len(found) - BOUNDARY_LIMIT} more; run `muspel graph consumers --depth 1`")
    return [*lines, IMPACT_RULE]


def _post_edit(payload, ctx):
    """Record a hand edit in a realm for the turn's snapshot; send Claude back over an error in the note it edited,
    or an edit of a generated file."""
    path = Path((payload.get("tool_input") or {}).get("file_path") or "")
    root = tree_above(path.parent) if path.is_absolute() else None
    if root is None:
        return 0
    _record_edit(root, path, payload.get("session_id"))
    if path.suffix != ".md":
        return 0
    tree = Tree(root, today=ctx.today)
    if path.name in ("ROADMAP.md", "HISTORY.md"):
        try:
            stale = path.resolve() in [p.resolve() for p in generate(tree, today=ctx.today, check=True).changed]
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
    findings = check_tree(tree, today=ctx.today)
    errors = [f for f in findings if f.level == "error" and f.path.resolve() == path.resolve()]
    for finding in errors:
        print(f"muspel: {finding.format(tree.root)}", file=sys.stderr)
    return 2 if errors else 0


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
