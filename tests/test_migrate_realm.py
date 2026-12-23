"""scripts/migrate_realm.py: moves a realm's epics into issues/ and gives every issue the same frontmatter."""

import datetime
import importlib.util
import unittest
from pathlib import Path

from muspel.check import check_tree
from muspel.model import FIELDS, parse_note
from muspel.tree import Tree
from tests.helpers import DONE_WHEN, TreeTestCase

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "migrate_realm.py"
TODAY = datetime.date(2026, 12, 23)
OLD_EPIC = "---\nid: 1\nstatus: open\nsince: 2026-12-01\ncreated: 2026-12-01\ndue: 2027-01-31\n---\n\n# Login rework\n"


def load_script():
    spec = importlib.util.spec_from_file_location("migrate_realm", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MigrateRealmTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.next_test_id("api")  # id 1 is the epic's
        self.old = self.root / "projects" / "api" / "epics" / "1-login-rework.md"
        self.old.parent.mkdir(parents=True)
        self.old.write_text(OLD_EPIC + f"\nSee [the first child](../issues/child.md).\n{DONE_WHEN}")
        self.child = self.write_issue("api", "child", parent="../epics/1-login-rework.md")
        self.linker = self.write_issue("api", "linker", body="See [the epic](../epics/1-login-rework.md).\n")
        self.new = self.root / "projects" / "api" / "issues" / "1-login-rework.md"

    def migrate(self):
        load_script().migrate(self.root)

    def meta(self, path):
        return parse_note(path.read_text())[0]

    def test_migrate_moves_the_epic_into_issues_as_type_epic(self):
        self.migrate()

        self.assertFalse(self.old.exists())
        self.assertEqual((self.meta(self.new)["type"], str(self.meta(self.new)["due"])), ("epic", "2027-01-31"))

    def test_migrate_removes_the_empty_epics_folder(self):
        self.migrate()

        self.assertFalse(self.old.parent.exists())

    def test_migrate_repoints_parents_and_links_to_the_epic(self):
        self.migrate()

        self.assertEqual(self.meta(self.child)["parent"], "1-login-rework.md")
        self.assertIn("](1-login-rework.md)", self.linker.read_text())

    def test_migrate_rewrites_the_epics_own_links_for_its_new_folder(self):
        self.migrate()

        self.assertIn("](child.md)", self.new.read_text())

    def test_migrate_gives_every_issue_and_epic_every_field_in_order(self):
        self.migrate()

        for path in (self.new, self.child, self.linker):
            self.assertEqual(list(self.meta(path)), list(FIELDS), path.name)

    def test_migrate_keeps_values_and_body(self):
        before = self.meta(self.linker)

        self.migrate()

        after = self.meta(self.linker)
        self.assertEqual({k: after[k] for k in before}, before)
        self.assertIn("## Done when", self.linker.read_text())

    def test_migrate_leaves_a_realm_without_errors(self):
        self.migrate()

        errors = [f.format(self.root) for f in check_tree(Tree(self.root), TODAY) if f.level == "error"]
        self.assertEqual(errors, [])

    def test_migrate_twice_changes_nothing_the_second_time(self):
        self.migrate()
        texts = {p: p.read_text() for p in (self.new, self.child, self.linker)}

        self.migrate()

        self.assertEqual({p: p.read_text() for p in texts}, texts)


if __name__ == "__main__":
    unittest.main()
