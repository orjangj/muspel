"""Issue notes: frontmatter parsing and the fixed vocabulary. The priority comes from the scoring model."""

import datetime
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from muspel.scoring import COST_OF_DELAY, DEFAULT_MODEL, DERIVED, Model, time_criticality

STATUSES = ["open", "done", "wontfix"]
BLOCKED = "blocked"  # shown, never stored: an open note with an open blocker
DRAFT = "draft"  # shown, never stored: an open issue without a type or a full score
LIST_STATUSES = [*STATUSES, DRAFT, BLOCKED]
EVIDENCE = ["assumed", "static", "observed", "reproduced"]
PLANS = ["now", "next", "backlog"]

# The frontmatter of every issue, epics included: each key with its empty value, in the order a note is written.
# A key that does not apply to a type stays, empty; TYPES says which values each type takes.
FIELDS = {
    "id": "",
    "type": "",
    "subtype": "",
    "projects": [],
    "status": "",
    "since": "",
    "created": "",
    "evidence": [],
    "plan": "",
    "due": "",
    "parent": "",
    "blocked_by": [],
    "upstream": "",
    "score": "",
}
KEYS = list(FIELDS)
LIST_KEYS = {k for k, v in FIELDS.items() if isinstance(v, list)}


@dataclass(frozen=True)
class TypeRules:
    """What a type of issue takes. subtypes: the subtypes it allows besides none. ranked: planned, so it has a place
    in now, next or backlog. model: the scoring model whose inputs its score holds. evidence: needs an evidence level.
    parent: may name an epic as parent. blocked_by: may wait for other notes. children: other notes may name it as
    parent."""

    subtypes: tuple = ()
    ranked: bool = True
    model: Model = DEFAULT_MODEL
    evidence: bool = False
    parent: bool = True
    blocked_by: bool = True
    children: bool = False


TYPES = {
    "bug": TypeRules(evidence=True),
    "feature": TypeRules(subtypes=("new", "enhancement")),
    "task": TypeRules(subtypes=("maintenance", "investigation")),
    "epic": TypeRules(ranked=False, model=COST_OF_DELAY, parent=False, blocked_by=False, children=True),
}
EPIC = "epic"
RANKED_TYPES = [t for t, rules in TYPES.items() if rules.ranked]  # the types `issue new` and `issue edit` take
LEGACY_KEYS = {"github": "upstream"}  # old name: new name; read as the new key, `forge` warns
TODO_KEYS = ["id", "status", "since", "created", "due", "parent", "blocked_by"]


def new_meta(**values):
    """The frontmatter of a new issue: every key of FIELDS in its order, values given by name, the rest empty."""
    unknown = set(values) - set(FIELDS)
    if unknown:
        raise ValueError(f"not frontmatter keys: {sorted(unknown)}")
    return {k: values[k] if k in values else FIELDS[k] for k in FIELDS}


SHARED = "shared"
PROJECT_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def _parse_value(raw):
    raw = re.sub(r"\s+#.*$", "", raw).strip()
    if raw.startswith("[") and raw.endswith("]"):
        return [v.strip() for v in raw[1:-1].split(",") if v.strip()]
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return raw


def split_frontmatter(text):
    """Return (frontmatter text or None, rest of the note)."""
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---\n", 3)
    if end < 0:
        return text[4:], ""
    return text[4 : end + 1], text[end + 5 :]


def parse_note(text):
    """Return (meta, title, body). meta is None without frontmatter; meta['__error__'] marks a broken one."""
    front, rest = split_frontmatter(text)
    title_match = re.search(r"^# (.+)$", text, re.M)
    title = title_match.group(1).strip() if title_match else ""
    if front is None:
        return None, title, text
    meta = {}
    if not text.startswith("---\n") or text.find("\n---\n", 3) < 0:
        meta["__error__"] = "frontmatter has no closing ---"
        return meta, title, ""
    blocks, key = {}, None
    for line in front.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0].isspace():
            if key is None or meta.get(key) != "":
                meta.setdefault("__error__", f"bad frontmatter line: {line!r}")
            else:
                blocks.setdefault(key, []).append(line.strip())
            continue
        name, sep, raw = line.partition(":")
        if not sep:
            meta.setdefault("__error__", f"bad frontmatter line: {line!r}")
            key = None
            continue
        key = name.strip()
        meta[key] = _parse_value(raw)
    for key, lines in blocks.items():
        meta[key], error = _parse_block(lines, mapping=key in MAPPING_KEYS)
        if error:
            meta.setdefault("__error__", error)
    body = re.sub(r"^\s*# .+\n?", "", rest, count=1)
    return meta, title, body


BLOCK_KEY = re.compile(r"^([A-Za-z_][\w-]*):(?:\s+(.*))?$")


MAPPING_KEYS = {"score"}  # keys whose block is a mapping; every other block is a list


def is_one_line(text):
    """True when text holds no control character and no line or paragraph separator: written into a note, it stays
    on its line."""
    return not any(unicodedata.category(c) in ("Cc", "Zl", "Zp") for c in str(text))


def _parse_block(lines, mapping=False):
    """(value, error) of an indented block: a mapping of `key: value` lines, or a list of `- value` items or of
    `- key: value` items with more `key: value` lines below each."""
    if mapping:
        result = {}
        for line in lines:
            pair = BLOCK_KEY.match(line)
            if pair is None:
                return result, f"bad frontmatter line: {line!r}"
            result[pair.group(1)] = _parse_value(pair.group(2) or "")
        return result, None
    items = []
    for line in lines:
        item = line[1:].strip() if line.startswith("-") else None
        pair = BLOCK_KEY.match(item if item is not None else line)
        if item is not None and pair is None:
            items.append(_parse_value(item))
        elif item is not None:
            items.append({pair.group(1): _parse_value(pair.group(2) or "")})
        elif pair is not None and items and isinstance(items[-1], dict):
            items[-1][pair.group(1)] = _parse_value(pair.group(2) or "")
        else:
            return items, f"bad frontmatter line: {line!r}"
    return items, None


def _format_value(value):
    if isinstance(value, list):
        return "[" + ", ".join(str(v) for v in value) + "]"
    return str(value)


def dump_frontmatter(meta):
    lines = ["---"]
    for key, value in meta.items():
        if isinstance(value, dict) and value:
            lines.append(f"{key}:")
            lines += [f"  {name}: {_format_value(v)}".rstrip() for name, v in value.items()]
            continue
        if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
            lines.append(f"{key}:")
            for item in value:
                for n, (name, field_value) in enumerate(item.items()):
                    lines.append(f"  {'- ' if n == 0 else '  '}{name}: {_format_value(field_value)}".rstrip())
            continue
        text = _format_value(value)
        lines.append(f"{key}: {text}" if text else f"{key}:")
    lines.append("---")
    return "\n".join(lines) + "\n"


def section(body, heading):
    """Text of a `## heading` section, up to the next heading of level 1 or 2."""
    match = re.search(rf"^## {re.escape(heading)}\s*\n(.*?)(?=^#{{1,2}} |\Z)", body, re.M | re.S)
    return match.group(1).strip() if match else ""


def note_id(meta):
    """The note's id: a whole number from 1, or None when it is missing or malformed."""
    value = meta.get("id")
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 1 else None


def parse_date(value):
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        return None


def json_value(key, value):
    """A frontmatter value as `--json` shows it: null when unset, never an empty string; [] for a list key that holds
    no list; a score's empty inputs null."""
    if key in LIST_KEYS:
        return value if isinstance(value, list) else []
    if key == "score":
        return {k: json_value(k, v) for k, v in value.items()} if isinstance(value, dict) and value else None
    return None if value == "" else value


def json_fields(meta, keys):
    """Every one of keys from the frontmatter, as `--json` shows it, so each row of a kind has the same keys."""
    return {k: json_value(k, meta.get(k)) for k in keys}


class Scored:
    """The score of an issue or epic: the inputs of its model, and the priority they give with the time criticality
    of its effective due date. Needs meta, model, today and effective_due."""

    @property
    def score(self):
        """The inputs of the scoring model, by name; empty when unscored."""
        value = self.meta.get("score")
        return value if isinstance(value, dict) else {}

    @property
    def scored(self):
        return self.model.values(self.score) is not None

    @property
    def time_criticality(self):
        return time_criticality(self.effective_due, self.today or datetime.date.today())

    @property
    def priority(self):
        return self.model.priority(self.score, time_criticality=self.time_criticality)

    @property
    def missing(self):
        """What it lacks to be ranked: `type` when it has none, then `score` when no input is set, or the inputs
        not set yet."""
        result = [] if self.meta.get("type") else ["type"]
        unset = [k for k in self.model.inputs if self.score.get(k) in (None, "")]
        return result + (["score"] if len(unset) == len(self.model.inputs) else unset)

    @property
    def is_draft(self):
        """An open issue is a draft until it has a type and every score input its type takes; never stored."""
        return self.is_open and bool(self.missing)


@dataclass
class Issue(Scored):
    path: Path | None
    project: str
    title: str
    meta: dict
    body: str
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    model: Model = DEFAULT_MODEL
    today: datetime.date | None = None  # for the days left to the due date; the real date when None
    inherited_due: datetime.date | None = None  # the due date of the epic it belongs to

    @property
    def status(self):
        return str(self.meta.get("status") or "")

    @property
    def is_open(self):
        return self.status == "open"

    @property
    def id(self):
        return note_id(self.meta)

    @property
    def ref(self):
        """`<project>:<id>`, the note's stable reference; empty while it has no id."""
        return f"{self.project}:{self.id}" if self.id else ""

    @property
    def plan(self):
        return str(self.meta.get("plan") or "")

    @property
    def type(self):
        return str(self.meta.get("type") or "")

    @property
    def since(self):
        return parse_date(self.meta.get("since"))

    @property
    def created(self):
        return parse_date(self.meta.get("created"))

    @property
    def projects(self):
        value = self.meta.get("projects")
        return value if isinstance(value, list) else []

    @property
    def evidence(self):
        value = self.meta.get("evidence")
        return value if isinstance(value, list) else []

    @property
    def upstream(self):
        """The issue or pull request this note is filed as, on any tracker; the old key `github` still reads."""
        return str(self.meta.get("upstream") or self.meta.get("github") or "")

    @property
    def parent(self):
        return str(self.meta.get("parent") or "")

    @property
    def blocked_by(self):
        value = self.meta.get("blocked_by")
        return value if isinstance(value, list) else []

    @property
    def due(self):
        return parse_date(self.meta.get("due")) if self.meta.get("due") else None

    @property
    def effective_due(self):
        """The due date it is worked to: its own, its epic's, or the earlier of both."""
        dates = [d for d in (self.due, self.inherited_due) if d is not None]
        return min(dates) if dates else None

    def sort_key(self, priority=None):
        """Higher priority first; then the model's tiebreak input, higher first; then the older note. priority: the
        priority to rank by in place of the note's own, such as the one it inherits as a blocker."""
        p = self.priority if priority is None else priority
        tiebreak = self.time_criticality if self.model.tiebreak == DERIVED else self.score.get(self.model.tiebreak)
        created = self.created or datetime.date.max
        return (p is None, -(p or 0), -(tiebreak if isinstance(tiebreak, int) else 0), created, self.title)

    def expired(self, today, retention_days):
        """A closed issue whose close date is more than retention_days before today."""
        return not self.is_open and self.since is not None and (today - self.since).days > retention_days

    @property
    def outcome(self):
        return section(self.body, "Outcome")

    @property
    def evidence_ready(self):
        """A bug not filed yet whose evidence is enough to file it: reproduced, or static and observed."""
        evidence = set(self.evidence)
        enough = "reproduced" in evidence or {"static", "observed"} <= evidence
        return self.type == "bug" and not self.upstream and enough

    def to_json(self, root, file_to=(), open_blockers=()):
        """file_to: the GitHub repos the issue can be filed to; ready_to_file needs one. open_blockers: the
        blocked_by entries that are still open."""
        data = {
            "path": str(self.path.relative_to(root)) if self.path else None,
            "project": self.project,
            "ref": self.ref,
            "title": self.title,
            "priority": self.priority,
            "time_criticality": self.time_criticality,
            "effective_due": self.effective_due.isoformat() if self.effective_due else None,
            "ready_to_file": self.evidence_ready and bool(file_to),
            "file_to": list(file_to),
            "draft": self.is_draft,
            "missing": self.missing if self.is_open else [],
            "blocked": bool(open_blockers),
            "open_blockers": list(open_blockers),
            "outcome": self.outcome or None,
            **json_fields(self.meta, KEYS),
        }
        data["upstream"] = self.upstream or None
        return data


@dataclass
class DatedNote:
    """A note outside the ranking, with a status and an optional due date: the base of todos and epics."""

    path: Path | None
    project: str
    title: str
    meta: dict
    body: str

    @property
    def status(self):
        return str(self.meta.get("status") or "")

    @property
    def is_open(self):
        return self.status == "open"

    @property
    def since(self):
        return parse_date(self.meta.get("since"))

    @property
    def created(self):
        return parse_date(self.meta.get("created"))

    @property
    def id(self):
        return note_id(self.meta)

    @property
    def ref(self):
        """`<project>:<id>`, the note's stable reference; empty while it has no id."""
        return f"{self.project}:{self.id}" if self.id else ""

    @property
    def due(self):
        return parse_date(self.meta.get("due")) if self.meta.get("due") else None


@dataclass
class Epic(DatedNote, Scored):
    """An issue of type epic: a group of issues and todos that serve one goal. It is never planned; its score is its
    cost of delay, which ranks it among epics only, and its progress is its children's."""

    today: datetime.date | None = None  # for the days left to the due date; the real date when None

    @property
    def model(self):
        return TYPES[EPIC].model

    @property
    def type(self):
        return EPIC

    @property
    def effective_due(self):
        return self.due

    def to_json(self, root, done=0, total=0):
        return {
            "path": str(self.path.relative_to(root)) if self.path else None,
            "project": self.project,
            "ref": self.ref,
            "title": self.title,
            "done": done,
            "total": total,
            "priority": self.priority,
            "draft": self.is_draft,
            "missing": self.missing if self.is_open else [],
            **json_fields(self.meta, KEYS),
        }


@dataclass
class Todo(DatedNote):
    """A task with an optional due date, outside the ranking: never scored, planned or filed upstream."""

    inherited_due: datetime.date | None = None  # the due date of the epic it belongs to

    @property
    def effective_due(self):
        """The due date it is worked to: its own, its epic's, or the earlier of both."""
        dates = [d for d in (self.due, self.inherited_due) if d is not None]
        return min(dates) if dates else None

    @property
    def parent(self):
        return str(self.meta.get("parent") or "")

    @property
    def blocked_by(self):
        value = self.meta.get("blocked_by")
        return value if isinstance(value, list) else []

    def to_json(self, root, open_blockers=()):
        return {
            "path": str(self.path.relative_to(root)) if self.path else None,
            "project": self.project,
            "ref": self.ref,
            "title": self.title,
            "blocked": bool(open_blockers),
            "open_blockers": list(open_blockers),
            "effective_due": self.effective_due.isoformat() if self.effective_due else None,
            **json_fields(self.meta, TODO_KEYS),
        }
