import tempfile
import unittest
from pathlib import Path

from muspel.model import dump_frontmatter
from muspel.tree import Tree, add_project, init_tree

DEFAULT_META = {
    "type": "task",
    "subtype": "maintenance",
    "status": "open",
    "since": "2026-12-01",
    "created": "2026-12-01",
    "plan": "now",
    "score": {"business_value": 2, "risk_reduction": 3, "job_size": 2},  # priority 3: time_criticality 1, no due date
}
EPIC_META = {
    "type": "epic",
    "status": "open",
    "since": "2026-12-01",
    "created": "2026-12-01",
    "score": {"business_value": 2, "risk_reduction": 3},  # a scored epic: an unscored one is a draft
}
SCORE_INPUTS = ("business_value", "time_criticality", "risk_reduction", "job_size")
# What an open note says is true when it is done, so check does not warn; a test of that warning writes its own.
DONE_WHEN = "\n## Done when\n\nIt works.\n"
BUG_OUTCOME = "\n## Symptom\n\n- Observed: it fails.\n- Expected: it works.\n\n## Trigger\n\n1. Run it.\n"


class TreeTestCase(unittest.TestCase):
    """A fresh tree in a temporary folder, with the user config in another one."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.config_home = self.tmp / "config"
        self.root = self.tmp / "notes"
        init_tree(self.root, config_home=self.config_home)
        self.tree = Tree(self.root)

    def next_test_id(self, project):
        """A fresh id for a note written by hand in project, so check finds no missing or duplicate id."""
        self._ids = getattr(self, "_ids", {})
        self._ids[project] = self._ids.get(project, 0) + 1
        return self._ids[project]

    def add(self, name, description="A project"):
        add_project(self.tree, name, description)

    def write_issue(self, project, slug, title=None, body="", outcome=True, **meta):
        """Score inputs given as keywords go into the score block; None leaves a field or an input out. With
        type="epic", the note starts from an open epic instead: no subtype, plan or score.

        With outcome, a body that has no Done when (or, for a bug, no Symptom) gets one at its end.
        """
        merged = {"id": meta.pop("id") if "id" in meta else self.next_test_id(project)}
        if meta.get("type") == "epic":
            merged |= {**EPIC_META, **meta}
        else:
            score = dict(DEFAULT_META["score"])
            score.update({k: meta.pop(k) for k in SCORE_INPUTS if k in meta})
            merged |= {**DEFAULT_META, "score": {k: v for k, v in score.items() if v is not None} or "", **meta}
        merged = {k: v for k, v in merged.items() if v is not None}
        path = self.root / "projects" / project / "issues" / f"{slug}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        if outcome:
            bug = merged.get("type") == "bug"
            if (bug and "## Symptom" not in body) or (not bug and "## Done when" not in body):
                body += BUG_OUTCOME if bug else DONE_WHEN
        path.write_text(dump_frontmatter(merged) + f"\n# {title or slug}\n\n{body}")
        return path
