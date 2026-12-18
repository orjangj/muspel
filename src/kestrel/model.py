"""Issue notes: frontmatter parsing, the fixed vocabulary and the priority formula."""

import datetime
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

TYPES = {"bug": [""], "feature": ["new", "enhancement"], "task": ["maintenance", "investigation"]}
STATUSES = ["open", "done", "wontfix"]
EVIDENCE = ["assumed", "static", "observed", "reproduced"]
PLANS = ["now", "next", "backlog"]
SCORES = ["confident", "uncertain"]
SCORE_KEYS = ["complexity", "risk", "impact"]
KEYS = [
    "type",
    "subtype",
    "projects",
    "status",
    "since",
    "created",
    "evidence",
    "complexity",
    "risk",
    "impact",
    "plan",
    "parent",
    "github",
    "score",
]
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
    for line in front.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, raw = line.partition(":")
        if not sep:
            meta.setdefault("__error__", f"bad frontmatter line: {line!r}")
            continue
        meta[key.strip()] = _parse_value(raw)
    body = re.sub(r"^\s*# .+\n?", "", rest, count=1)
    return meta, title, body


def _format_value(value):
    if isinstance(value, list):
        return "[" + ", ".join(str(v) for v in value) + "]"
    return str(value)


def dump_frontmatter(meta):
    lines = ["---"]
    for key, value in meta.items():
        text = _format_value(value)
        lines.append(f"{key}: {text}" if text else f"{key}:")
    lines.append("---")
    return "\n".join(lines) + "\n"


def section(body, heading):
    """Text of a `## heading` section, up to the next heading of level 1 or 2."""
    match = re.search(rf"^## {re.escape(heading)}\s*\n(.*?)(?=^#{{1,2}} |\Z)", body, re.M | re.S)
    return match.group(1).strip() if match else ""


def parse_date(value):
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        return None


@dataclass
class Issue:
    path: Path | None
    project: str
    title: str
    meta: dict
    body: str
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def status(self):
        return str(self.meta.get("status") or "")

    @property
    def is_open(self):
        return self.status == "open"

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
    def github(self):
        return str(self.meta.get("github") or "")

    @property
    def parent(self):
        return str(self.meta.get("parent") or "")

    @property
    def uncertain(self):
        return self.meta.get("score") == "uncertain"

    def score(self, key):
        value = self.meta.get(key)
        return value if isinstance(value, int) else None

    @property
    def scored(self):
        return all(self.score(k) is not None for k in SCORE_KEYS)

    @property
    def priority(self):
        c, r, i = (self.score(k) for k in SCORE_KEYS)
        if None in (c, r, i) or c == 0:
            return None
        return math.floor((i + r) / c + 0.5)  # round half up

    def sort_key(self):
        p = self.priority
        return (p is None, -(p or 0), -(self.score("risk") or 0), -(self.score("impact") or 0), self.title)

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
        return (
            self.type == "bug" and not self.github and ("reproduced" in evidence or {"static", "observed"} <= evidence)
        )

    def to_json(self, root, file_to=()):
        """file_to: the GitHub repos the issue can be filed to; ready_to_file needs one."""
        return {
            "path": str(self.path.relative_to(root)) if self.path else None,
            "project": self.project,
            "title": self.title,
            "priority": self.priority,
            "ready_to_file": self.evidence_ready and bool(file_to),
            "file_to": list(file_to),
            "outcome": self.outcome,
            **{k: self.meta.get(k) for k in KEYS if k in self.meta},
        }
