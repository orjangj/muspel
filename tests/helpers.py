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
    "business_value": 2,
    "time_criticality": 2,
    "risk_reduction": 2,
    "job_size": 2,
}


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

    def add(self, name, description="A project"):
        add_project(self.tree, name, description)

    def write_issue(self, project, slug, title=None, body="", **meta):
        merged = {**DEFAULT_META, **meta}
        merged = {k: v for k, v in merged.items() if v is not None}
        path = self.root / "projects" / project / "issues" / f"{slug}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dump_frontmatter(merged) + f"\n# {title or slug}\n\n{body}")
        return path
