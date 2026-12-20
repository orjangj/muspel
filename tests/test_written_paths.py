import json
import unittest

from tests.test_epics import EpicTestCase


class WrittenPathsTest(EpicTestCase):
    def json_of(self, *args):
        return json.loads(self.cli_ok(*args, "--json"))

    def test_generate_json_lists_written_files_as_absolute_paths(self):
        self.issue("A")
        self.run_cli("forge")
        self.issue("B")

        data = self.json_of("forge")

        roadmap = str(self.root / "projects" / "api" / "ROADMAP.md")
        self.assertIn(roadmap, data["written"])
        self.assertEqual(data["removed"], [])
        self.assertIn("projects/api/ROADMAP.md", data["changed"])

    def test_issue_transfer_json_lists_moved_and_rewritten_notes(self):
        self.cli_ok("project", "add", "web", "Web")
        note = self.issue("Move me")
        linker = self.issue("Links to it")
        linker.write_text(linker.read_text() + f"\nSee [it]({note.name}).\n")
        untouched = self.issue("Unrelated")

        data = self.json_of("issue", "transfer", str(note), "web")

        new = str(self.root / "projects" / "web" / "issues" / note.name)
        self.assertEqual(data["path"], new)
        self.assertIn(new, data["written"])
        self.assertIn(str(linker), data["written"])
        self.assertNotIn(str(untouched), data["written"])
        self.assertEqual(data["removed"], [str(note)])

    def test_epic_from_issue_json_lists_epic_children_and_removed_issue(self):
        old = self.issue("Sensor bugs")
        child = self.issue("CO2 drift")
        self.cli_ok("issue", "edit", str(child), "--parent", str(old))

        data = self.json_of("epic", "from-issue", str(old))

        epic = str(self.root / "projects" / "api" / "epics" / old.name)
        self.assertEqual(data["path"], epic)
        self.assertIn(epic, data["written"])
        self.assertIn(str(child), data["written"])
        self.assertEqual(data["removed"], [str(old)])

    def test_prune_json_lists_deleted_note_and_regenerated_files(self):
        expired = self.issue("Old")
        self.cli_ok("issue", "close", str(expired))
        text = expired.read_text().replace("since: 2026-12-17", "since: 2020-01-01")
        expired.write_text(text)

        data = self.json_of("forge", "--prune")

        self.assertEqual(data["removed"], [str(expired)])
        self.assertIn(str(self.root / "projects" / "api" / "ROADMAP.md"), data["written"])

    def test_prune_dry_run_json_writes_nothing(self):
        self.json_of("forge")
        data = self.json_of("forge", "--check", "--prune")

        self.assertEqual((data["written"], data["removed"]), ([], []))


if __name__ == "__main__":
    unittest.main()
