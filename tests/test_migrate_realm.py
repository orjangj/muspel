"""scripts/migrate_realm.py: moves a realm's epics and drafts into issues/, and gives every issue the same
frontmatter."""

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


OLD_DRAFT = "---\nid: 2\ncreated: 2026-12-05\n---\n\n# Session timeout is never logged\n\n" + (
    "Seen on [login](../issues/child.md).\n"
)


class MigrateDraftsTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.next_test_id("api")
        self.next_test_id("api")  # id 2 is the draft's
        self.old = self.root / "projects" / "api" / "drafts" / "2-session-timeout-is-never-logged.md"
        self.old.parent.mkdir(parents=True)
        self.old.write_text(OLD_DRAFT)
        self.child = self.write_issue("api", "child", plan="backlog")
        self.waiter = self.write_issue("api", "waiter", blocked_by=["../drafts/2-session-timeout-is-never-logged.md"])
        self.new = self.root / "projects" / "api" / "issues" / "2-session-timeout-is-never-logged.md"

    def migrate(self):
        load_script().migrate(self.root)

    def meta(self, path):
        return parse_note(path.read_text())[0]

    def test_migrate_moves_the_draft_into_issues_as_an_open_untyped_issue(self):
        self.migrate()

        self.assertFalse(self.old.exists())
        meta = self.meta(self.new)
        self.assertEqual(list(meta), list(FIELDS))
        self.assertEqual(
            (meta["id"], meta["type"], meta["status"], str(meta["since"]), str(meta["created"]), meta["plan"]),
            (2, "", "open", "2026-12-05", "2026-12-05", "backlog"),
        )

    def test_migrate_removes_the_empty_drafts_folder(self):
        self.migrate()

        self.assertFalse(self.old.parent.exists())

    def test_migrate_repoints_blockers_and_the_drafts_own_links(self):
        self.migrate()

        self.assertEqual(self.meta(self.waiter)["blocked_by"], ["2-session-timeout-is-never-logged.md"])
        self.assertIn("](child.md)", self.new.read_text())

    def test_migrate_leaves_the_draft_a_draft_without_errors(self):
        self.migrate()

        tree = Tree(self.root)
        self.assertEqual([d.path for d in tree.drafts()], [self.new])
        errors = [f.format(self.root) for f in check_tree(tree, TODAY) if f.level == "error"]
        self.assertEqual(errors, [])

    def test_migrate_twice_changes_nothing_the_second_time(self):
        self.migrate()
        texts = {p: p.read_text() for p in (self.new, self.child, self.waiter)}

        self.migrate()

        self.assertEqual({p: p.read_text() for p in texts}, texts)


OLD_TODO = (
    "---\nid: 3\nstatus: open\nsince: 2026-12-02\ncreated: 2026-12-01\ndue: 2027-01-10\n"
    "parent: ../issues/child.md\nblocked_by: [../issues/gate.md]\n---\n\n# Read the trace\n\n## Done when\n\nRead.\n"
)


class MigrateTodosTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.next_test_id("api")
        self.next_test_id("api")
        self.next_test_id("api")  # id 3 is the todo's
        self.old = self.root / "projects" / "api" / "todos" / "3-read-the-trace.md"
        self.old.parent.mkdir(parents=True)
        self.old.write_text(OLD_TODO)
        self.child = self.write_issue("api", "child", plan="backlog")
        self.gate = self.write_issue("api", "gate", plan="backlog")
        self.waiter = self.write_issue("api", "waiter", blocked_by=["../todos/3-read-the-trace.md"])
        self.new = self.root / "projects" / "api" / "issues" / "3-read-the-trace.md"

    def migrate(self):
        load_script().migrate(self.root)

    def meta(self, path):
        return parse_note(path.read_text())[0]

    def test_migrate_moves_the_todo_into_issues_as_a_task_in_the_backlog(self):
        self.migrate()

        self.assertFalse(self.old.exists())
        meta = self.meta(self.new)
        self.assertEqual(list(meta), list(FIELDS))
        self.assertEqual(
            (meta["id"], meta["type"], meta["status"], meta["plan"], str(meta["since"]), str(meta["due"])),
            (3, "task", "open", "backlog", "2026-12-02", "2027-01-10"),
        )

    def test_migrate_keeps_the_todos_parent_and_blockers(self):
        self.migrate()

        meta = self.meta(self.new)
        self.assertEqual((meta["parent"], meta["blocked_by"]), ("child.md", ["gate.md"]))

    def test_migrate_repoints_blockers_that_name_the_todo(self):
        self.migrate()

        self.assertEqual(self.meta(self.waiter)["blocked_by"], ["3-read-the-trace.md"])

    def test_migrate_repoints_a_todo_blocked_by_a_todo_that_moved_first(self):
        after = self.old.with_name("4-after.md")
        after.write_text(OLD_TODO.replace("id: 3", "id: 4").replace("../issues/gate.md", "3-read-the-trace.md"))

        self.migrate()

        self.assertEqual(self.meta(self.new.with_name("4-after.md"))["blocked_by"], ["3-read-the-trace.md"])

    def test_migrate_keeps_a_closed_todo_closed(self):
        self.old.write_text(OLD_TODO.replace("status: open\nsince: 2026-12-02", "status: done\nsince: 2026-12-09"))

        self.migrate()

        meta = self.meta(self.new)
        self.assertEqual((meta["type"], meta["status"], str(meta["since"])), ("task", "done", "2026-12-09"))

    def test_migrate_removes_the_empty_todos_folder(self):
        self.migrate()

        self.assertFalse(self.old.parent.exists())

    def test_migrate_leaves_the_open_todo_a_draft_without_errors(self):
        self.migrate()

        tree = Tree(self.root)
        self.assertIn(self.new, [d.path for d in tree.drafts()])
        errors = [f.format(self.root) for f in check_tree(tree, TODAY) if f.level == "error"]
        self.assertEqual(errors, [])

    def test_migrate_twice_changes_nothing_the_second_time(self):
        self.migrate()
        texts = {p: p.read_text() for p in (self.new, self.child, self.waiter)}

        self.migrate()

        self.assertEqual({p: p.read_text() for p in texts}, texts)


if __name__ == "__main__":
    unittest.main()
