"""Epics are issues of type epic in the issues folder, and every issue has the same frontmatter."""

import datetime
import unittest
from pathlib import Path

from muspel.check import check_tree
from muspel.model import FIELDS, parse_note
from muspel.tree import Tree
from tests.test_epics import EpicTestCase

TODAY = datetime.date(2026, 12, 23)


class EpicTypeTest(EpicTestCase):
    def keys(self, path):
        return list(parse_note(Path(path).read_text())[0])

    def errors(self, path):
        return [f.message for f in check_tree(Tree(self.root), TODAY) if f.path == path and f.level == "error"]

    def test_epic_new_writes_type_epic_in_the_issues_folder(self):
        path = self.epic("Login rework")

        self.assertEqual(path.parent, self.root / "projects" / "api" / "issues")
        self.assertEqual(self.meta(path)["type"], "epic")

    def test_epic_new_writes_every_field_in_order(self):
        path = self.epic("Login rework")

        self.assertEqual(self.keys(path), list(FIELDS))

    def test_issue_new_task_writes_every_field_in_order(self):
        path = self.issue("Rotate keys")

        self.assertEqual(self.keys(path), list(FIELDS))

    def test_issue_new_bug_writes_every_field_in_order(self):
        path = Path(
            self.cli_ok("issue", "new", "Login fails", "--type", "bug", "--evidence", "static", "-p", "api").strip()
        )

        self.assertEqual(self.keys(path), list(FIELDS))

    def test_bug_with_assumed_evidence_is_an_error_that_names_the_way_out(self):
        path = Path(
            self.cli_ok("issue", "new", "Login fails", "--type", "bug", "--evidence", "static", "-p", "api").strip()
        )
        path.write_text(path.read_text().replace("evidence: [static]\n", "evidence: [assumed]\n"))

        self.assertIn(
            "evidence `assumed` is gone: set what was checked with `muspel issue edit --evidence`, one or more of "
            "['static', 'observed', 'reproduced']",
            self.errors(path),
        )

    def test_tree_reads_epics_from_the_issues_folder_and_not_as_issues(self):
        path = self.epic("Login rework")

        tree = Tree(self.root)

        self.assertEqual([e.path for e in tree.epics()], [path])
        self.assertNotIn(path, [i.path for i in tree.issues()])

    def test_issue_list_leaves_out_epics(self):
        self.epic("Login rework")

        out = self.cli_ok("issue", "list", "-p", "api")

        self.assertNotIn("Login rework", out)

    def test_epic_list_shows_an_epic_from_the_issues_folder(self):
        self.epic("Login rework")

        out = self.cli_ok("issue", "list", "--type", "epic", "-p", "api")

        self.assertIn("Login rework", out)

    def test_issue_with_epic_parent_has_no_parent_error(self):
        epic = self.epic("Login rework")
        child = self.issue("Rotate keys", "--parent", str(epic))

        self.assertEqual(self.errors(child), [])

    def test_epic_with_a_plan_is_an_error(self):
        path = self.epic("Login rework")
        path.write_text(path.read_text().replace("plan:\n", "plan: now\n"))

        self.assertIn("an epic has no plan", self.errors(path))

    def test_epic_with_evidence_is_an_error(self):
        path = self.epic("Login rework")
        path.write_text(path.read_text().replace("evidence: []\n", "evidence: [static]\n"))

        self.assertIn("evidence is for bugs only", self.errors(path))

    def test_epic_with_a_parent_is_an_error(self):
        other = self.epic("Platform")
        path = self.epic("Login rework")
        path.write_text(path.read_text().replace("parent:\n", f"parent: {other.name}\n"))

        self.assertIn("an epic has no parent", self.errors(path))

    def test_note_left_in_the_epics_folder_is_an_error_naming_the_script(self):
        old = self.root / "projects" / "api" / "epics" / "9-old.md"
        old.parent.mkdir(parents=True)
        old.write_text("---\nid: 9\nstatus: open\nsince: 2026-12-01\ncreated: 2026-12-01\ndue:\n---\n\n# Old\n")

        messages = [f.message for f in check_tree(Tree(self.root), TODAY) if f.path == old]

        self.assertEqual(len(messages), 1)
        self.assertIn("scripts/migrate_realm.py", messages[0])

    def test_from_issue_keeps_the_path_and_clears_what_an_epic_has_not(self):
        scores = ["--score", "business_value=3", "--score", "risk_reduction=2", "--score", "job_size=2"]
        path = Path(
            self.cli_ok(
                "issue", "new", "Login fails", "--type", "bug", "--evidence", "static", "-p", "api", *scores
            ).strip()
        )

        out = self.cli_ok("issue", "edit", str(path), "--type", "epic")

        self.assertEqual(Path(out.strip()), path)
        meta = self.meta(path)
        self.assertEqual(
            (meta["type"], meta["subtype"], meta["evidence"], meta["plan"], meta["score"]), ("epic", "", [], "", "")
        )
        self.assertEqual(self.keys(path), list(FIELDS))

    def test_from_issue_leaves_children_pointing_at_the_same_file(self):
        parent = self.issue("Login rework")
        child = self.issue("Rotate keys")
        child.write_text(child.read_text().replace("parent:\n", f"parent: {parent.name}\n"))

        self.cli_ok("issue", "edit", str(parent), "--type", "epic")

        self.assertEqual(self.meta(child)["parent"], parent.name)
        self.assertEqual(self.errors(child), [])


if __name__ == "__main__":
    unittest.main()
