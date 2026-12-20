import json

from tests.test_epics import EpicTestCase


class RetitleTest(EpicTestCase):
    """`edit --title` on issues, todos and epics: the heading changes, and the file follows unless --keep-name."""

    def setUp(self):
        super().setUp()
        self.gate = self.issue("Old gate")
        self.waiter = self.issue("Waiter", "--blocked-by", str(self.gate))
        self.waiter.write_text(self.waiter.read_text() + f"\nSee [the gate]({self.gate.name}).\n")

    def notes(self, folder="issues"):
        return sorted(p.name for p in (self.root / "projects" / "api" / folder).glob("*.md"))

    def test_issue_edit_title_sets_heading_and_renames_file(self):
        out = self.cli_ok("issue", "edit", "api:1", "--title", "New gate").strip()

        self.assertTrue(out.endswith("1-new-gate.md"))
        self.assertIn("\n# New gate\n", (self.root / "projects/api/issues/1-new-gate.md").read_text())
        self.assertNotIn("1-old-gate.md", self.notes())

    def test_issue_edit_title_rewrites_links_and_blockers_to_it(self):
        self.cli_ok("issue", "edit", "api:1", "--title", "New gate")

        text = self.waiter.read_text()
        self.assertIn("blocked_by: [1-new-gate.md]", text)
        self.assertIn("[the gate](1-new-gate.md)", text)

    def test_issue_edit_title_keep_name_keeps_file(self):
        self.cli_ok("issue", "edit", "api:1", "--title", "New gate", "--keep-name")

        self.assertIn("1-old-gate.md", self.notes())
        self.assertIn("\n# New gate\n", self.gate.read_text())

    def test_issue_edit_same_title_changes_nothing(self):
        before = self.gate.read_text()

        self.cli_ok("issue", "edit", "api:1", "--title", "Old gate")

        self.assertEqual(self.gate.read_text(), before)

    def test_issue_edit_empty_title_is_refused(self):
        code, _, err = self.run_cli("issue", "edit", "api:1", "--title", " ")

        self.assertEqual(code, 2)
        self.assertIn("title", err)

    def test_issue_edit_title_on_two_lines_is_refused(self):
        code, _, _ = self.run_cli("issue", "edit", "api:1", "--title", "One\nTwo")

        self.assertEqual(code, 2)

    def test_issue_edit_title_json_lists_written_and_removed(self):
        data = json.loads(self.cli_ok("issue", "edit", "api:1", "--title", "New gate", "--json"))

        self.assertTrue(data["path"].endswith("1-new-gate.md"))
        self.assertTrue(any(p.endswith("1-old-gate.md") for p in data["removed"]))
        self.assertTrue(any(p.endswith("2-waiter.md") for p in data["written"]))

    def test_todo_edit_title_renames_file(self):
        self.todo("Old todo")

        self.cli_ok("todo", "edit", "api:3", "--title", "New todo")

        self.assertEqual(self.notes("todos"), ["3-new-todo.md"])

    def test_epic_edit_title_renames_file_and_repoints_children(self):
        self.epic("Old epic")
        child = self.issue("Child", "--parent", "api:3")

        self.cli_ok("epic", "edit", "api:3", "--title", "New epic")

        self.assertEqual(self.notes("epics"), ["3-new-epic.md"])
        self.assertIn("parent: ../epics/3-new-epic.md", child.read_text())
