"""The realm's snapshots as a log: `muspel log` for the realm, `issue log` for one note, `issue diff` for its change.

Snapshots stay small, one per command or turn. The log folds a run of them when reading: consecutive snapshots
with the same subject by the same session, each less than 15 minutes after the one before, show as one entry."""

import datetime
import difflib
from dataclasses import dataclass, field

from muspel import snapshot
from muspel.errors import MuspelError
from muspel.note.refs import resolve_note
from muspel.restore import _issues_glob, _lookup, _path_at, _require

FOLD = datetime.timedelta(minutes=15)
FORGE = "forge"  # the subject of the snapshot of the files `forge` writes
FIELD, RECORD = "\x1f", "\x1e"


@dataclass
class Entry:
    """One line of the log: a snapshot, or a run of them folded together, newest first."""

    commits: list
    first: datetime.datetime
    last: datetime.datetime
    subject: str
    session: str
    notes: list = field(default_factory=list)
    forged: bool = False  # a `forge` snapshot is folded in

    def to_json(self):
        return {
            "commit": self.commits[0],
            "commits": self.commits,
            "first": self.first.isoformat(),
            "last": self.last.isoformat(),
            "subject": self.subject,
            "session": self.session or None,
            "notes": self.notes,
        }

    def line(self):
        span = self.first.strftime("%Y-%m-%d %H:%M")
        if self.last.strftime("%Y-%m-%d %H:%M") != span:
            span += "-" + self.last.strftime("%H:%M" if self.last.date() == self.first.date() else "%Y-%m-%d %H:%M")
        count = f"  ({len(self.commits)} snapshots)" if len(self.commits) > 1 else ""
        forge = f" + {FORGE}" if self.forged and self.subject != FORGE else ""
        return f"{self.commits[0][:7]}  {span}  {self.subject}{forge}{count}"


def _snapshots(root, paths=(), since=None):
    """One Entry per snapshot, newest first, of those that touched paths (pathspecs), from since (a date) on."""
    args = [
        "-c",
        "core.quotePath=false",
        "log",
        f"--format={RECORD}%H{FIELD}%cI{FIELD}%s{FIELD}%(trailers:key=Session,valueonly,separator=)",
    ]
    args += [
        "--name-only",
        "--no-renames",
        *([f"--since={since} 00:00:00"] if since else []),
        *(["--", *paths] if paths else []),
    ]
    result = []
    for record in snapshot._run(root, *args).stdout.split(RECORD)[1:]:
        head, _, names = record.partition("\n")
        sha, stamp, subject, session = head.split(FIELD)
        when = datetime.datetime.fromisoformat(stamp)
        refs = [snapshot.note_ref(name) for name in names.splitlines() if name]
        notes = list(dict.fromkeys(ref for ref in refs if ref))
        result.append(Entry([sha], when, when, subject, session.strip(), notes))
    return result


def _close(newer, older):
    """Whether two snapshots may share an entry: the same session, less than 15 minutes apart."""
    return newer is not None and newer.session == older.session and newer.first - older.last < FOLD


def _merge(newer, older):
    newer.commits += older.commits
    newer.first = older.first
    newer.notes += [n for n in older.notes if n not in newer.notes]
    newer.forged = newer.forged or older.forged


def _fold(entries):
    """Fold the log, newest first. A `forge` goes into the change of the same session just before it, which then
    shows `+ forge`. Runs of the same change by one session, each less than 15 minutes after the one before, become
    one entry."""
    folded = []
    for entry in entries:
        last = folded[-1] if folded else None
        if _close(last, entry) and last.subject == FORGE and entry.subject != FORGE:
            _merge(last, entry)
            last.subject, last.forged = entry.subject, True
            above = folded[-2] if len(folded) > 1 else None
            if _close(above, last) and above.subject == last.subject:
                _merge(above, folded.pop())
        elif _close(last, entry) and last.subject == entry.subject:
            _merge(last, entry)
        else:
            folded.append(entry)
    return folded


def realm_log(tree, project=None, since=None, every=False):
    _require(tree)
    if project:
        tree.require_project(project)
    entries = _snapshots(tree.root, [f"projects/{project}/"] if project else (), since)
    return entries if every else _fold(entries)


def _merged_into(root, refs):
    """The references of notes merged into any of refs, from the `Merged-into:` trailers."""
    out = snapshot._out(root, "log", f"--format=%H{FIELD}%(trailers:key=Merged-into,valueonly,separator=)") or ""
    found = []
    for line in out.splitlines():
        sha, _, target = line.partition(FIELD)
        if target.strip() in refs:
            gone = snapshot._out(root, "show", "--format=", "--name-only", "--diff-filter=D", sha) or ""
            found += [ref for ref in map(snapshot.note_ref, gone.splitlines()) if ref]
    return found


def _family(root, ref):
    """ref, the references it had before transfers, and those of the notes merged into it."""
    older = snapshot.transfers(root)
    family, todo = [], [ref]
    while todo:
        current = todo.pop()
        if current in family:
            continue
        family.append(current)
        if current in older:
            todo.append(older[current])
        todo += _merged_into(root, [current])
    return family


def note_log(tree, arg, cwd, every=False):
    _require(tree)
    _, ref = _lookup(tree, arg, cwd)
    globs = [f":(glob){_issues_glob(r)}" for r in _family(tree.root, ref)]
    entries = _snapshots(tree.root, globs)
    return entries if every else _fold(entries)


def note_diff(tree, arg, since, cwd):
    """A unified diff of the note from the snapshot since, or by default from before its last snapshot, to its
    text now, uncommitted edits included."""
    _require(tree)
    note = resolve_note(tree, arg, cwd)
    if since:
        sha = snapshot.resolve(tree.root, since)
    else:
        globs = [f":(glob){_issues_glob(r)}" for r in _family(tree.root, note.ref)]
        last = snapshot._out(tree.root, "log", "-1", "--format=%H", "--", *globs)
        sha = snapshot._out(tree.root, "rev-parse", "--verify", "-q", f"{last}^") if last else None
    path = _path_at(tree, note.ref, sha) if sha else None
    old = snapshot.blob(tree.root, sha, path).decode() if path else ""
    label = f"{path} at {sha[:7]}" if path else "(none)"
    new = note.path.read_text(encoding="utf-8")
    current = str(note.path.relative_to(tree.root))
    lines = difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True), label, current)
    return "".join(lines)


def check_since(text):
    if text and not snapshot.DATE.match(text):
        raise MuspelError(f"date '{text}' must be YYYY-MM-DD")
    return text
