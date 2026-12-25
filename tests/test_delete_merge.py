import json

from tests.test_epics import EpicTestCase


class DeleteTest(EpicTestCase):
    """`delete`: removes a note nothing names; refuses and lists the notes that do."""

    def notes(self, folder="issues"):
        return sorted(p.name for p in (self.root / "projects/api" / folder).glob("*.md"))

    def test_issue_delete_removes_the_note(self):
        self.issue("Noise")

        self.cli_ok("issue", "delete", "api:1")

        self.assertEqual(self.notes(), [])

    def test_issue_delete_json_lists_the_removed_file(self):
        self.issue("Noise")

        data = json.loads(self.cli_ok("issue", "delete", "api:1", "--json"))

        self.assertTrue(data["removed"][0].endswith("1-noise.md"))

    def test_issue_delete_named_in_blocked_by_is_refused_and_lists_the_note(self):
        gate = self.issue("Gate")
        self.issue("Waiter", "--blocked-by", str(gate))

        code, _, err = self.run_cli("issue", "delete", "api:1")

        self.assertEqual(code, 2)
        self.assertIn("2-waiter.md", err)
        self.assertEqual(self.notes(), ["1-gate.md", "2-waiter.md"])

    def test_issue_delete_linked_from_prose_is_refused(self):
        self.issue("Target")
        other = self.issue("Other")
        other.write_text(other.read_text() + "\nSee [it](1-target.md).\n")

        code, _, err = self.run_cli("issue", "delete", "api:1")

        self.assertEqual(code, 2)
        self.assertIn("2-other.md", err)

    def test_issue_delete_linked_only_from_generated_files_is_allowed(self):
        self.issue("Noise")
        self.cli_ok("forge")

        self.cli_ok("issue", "delete", "api:1")

        self.assertEqual(self.notes(), [])

    def test_epic_delete_with_children_is_refused(self):
        self.epic("Group")
        self.issue("Child", "--parent", "api:1")

        code, _, err = self.run_cli("issue", "delete", "api:1")

        self.assertEqual(code, 2)
        self.assertIn("2-child.md", err)


class MergeTest(EpicTestCase):
    """`merge NOTE --into OTHER`: OTHER keeps its fields and gains NOTE's text; links to NOTE point to OTHER."""

    def setUp(self):
        super().setUp()
        self.keep = self.issue("Keep")
        self.gone = self.issue("Gone")
        self.gone.write_text(self.gone.read_text() + "\nDetail only in gone.\n")

    def test_issue_merge_appends_the_text_under_a_merged_heading(self):
        self.cli_ok("issue", "merge", "api:2", "--into", "api:1")

        text = self.keep.read_text()
        self.assertIn("## Merged from Gone (2026-12-17)", text)
        self.assertIn("Detail only in gone.", text)
        self.assertFalse(self.gone.exists())

    def test_issue_merge_points_the_kept_notes_link_to_the_merged_section(self):
        self.keep.write_text(self.keep.read_text() + "\nRelated: [gone](2-gone.md#detail).\n")

        self.cli_ok("issue", "merge", "api:2", "--into", "api:1")

        self.assertIn("[gone](#merged-from-gone-2026-12-17)", self.keep.read_text())

    def test_issue_merge_repoints_links_and_blockers(self):
        waiter = self.issue("Waiter", "--blocked-by", str(self.gone))
        waiter.write_text(waiter.read_text() + "\nSee [gone](2-gone.md).\n")

        self.cli_ok("issue", "merge", "api:2", "--into", "api:1")

        text = waiter.read_text()
        self.assertIn("blocked_by: [api:1]", text)
        self.assertIn("[gone](1-keep.md)", text)

    def test_issue_merge_drops_a_blocker_that_would_block_itself(self):
        self.cli_ok("issue", "edit", "api:1", "--append", "--blocked-by", "api:2")

        self.cli_ok("issue", "merge", "api:2", "--into", "api:1")

        self.assertIn(self.meta(self.keep).get("blocked_by"), (None, "", []))

    def test_issue_merge_carries_the_merged_notes_blockers(self):
        gate = self.issue("Gate")
        self.cli_ok("issue", "edit", "api:2", "--append", "--blocked-by", str(gate))

        self.cli_ok("issue", "merge", "api:2", "--into", "api:1")

        self.assertEqual(self.meta(self.keep)["blocked_by"], ["api:3"])

    def test_issue_merge_lists_the_upstream_link_in_the_text(self):
        self.cli_ok("issue", "edit", "api:2", "--upstream", "https://github.com/acme/api/issues/7")

        self.cli_ok("issue", "merge", "api:2", "--into", "api:1")

        self.assertIn("Upstream: https://github.com/acme/api/issues/7", self.keep.read_text())

    def test_issue_merge_into_itself_is_refused(self):
        code, _, _ = self.run_cli("issue", "merge", "api:1", "--into", "api:1")

        self.assertEqual(code, 2)

    def test_issue_merge_into_an_epic_is_refused(self):
        self.epic("Chore")

        code, _, _ = self.run_cli("issue", "merge", "api:2", "--into", "api:3")

        self.assertEqual(code, 2)
        self.assertTrue(self.gone.exists())

    def test_issue_merge_json_lists_written_and_removed(self):
        data = json.loads(self.cli_ok("issue", "merge", "api:2", "--into", "api:1", "--json"))

        self.assertTrue(data["path"].endswith("1-keep.md"))
        self.assertTrue(data["removed"][0].endswith("2-gone.md"))

    def test_epic_merge_repoints_children(self):
        self.epic("Epic A")
        self.epic("Epic B")
        child = self.issue("Child", "--parent", "api:4")

        self.cli_ok("issue", "merge", "api:4", "--into", "api:3")

        self.assertIn("parent: api:3", child.read_text())
