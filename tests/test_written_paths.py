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

    def test_epic_from_issue_json_lists_only_the_epic_written_in_place(self):
        old = self.issue("Sensor bugs")
        child = self.issue("CO2 drift")
        self.cli_ok("issue", "edit", str(child), "--parent", str(old))

        data = self.json_of("issue", "edit", str(old), "--type", "epic")

        self.assertEqual((data["path"], data["written"], data["removed"]), (str(old), [str(old)], []))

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


class EveryWritingCommandJsonTest(EpicTestCase):
    def json_of(self, *args):
        return json.loads(self.cli_ok(*args, "--json"))

    def test_issue_new_json_gives_the_note_and_the_project_file_that_counts_ids(self):
        data = self.json_of("issue", "new", "First", "-p", "api")

        path = str(self.root / "projects" / "api" / "issues" / "1-first.md")
        project = str(self.root / "projects" / "api" / "PROJECT.md")
        self.assertEqual(data["path"], path)
        self.assertEqual((sorted(data["written"]), data["removed"]), (sorted([path, project]), []))

    def test_issue_close_json_lists_the_note_and_the_issues_it_unblocks(self):
        blocker = self.issue("Blocker")
        waiter = self.issue("Waiter", "--blocked-by", str(blocker))

        data = self.json_of("issue", "close", str(blocker))

        self.assertEqual((data["path"], data["written"]), (str(blocker), [str(blocker)]))
        self.assertEqual(data["unblocked"], [str(waiter)])

    def test_issue_close_epic_json_lists_its_open_children(self):
        epic = self.epic("Goal")
        child = self.issue("Child", "--parent", str(epic))

        data = self.json_of("issue", "close", str(epic))

        self.assertEqual(data["open_children"], [str(child)])

    def test_issue_reopen_json_lists_the_note(self):
        note = self.issue("First")
        self.cli_ok("issue", "close", str(note))

        data = self.json_of("issue", "reopen", str(note))

        self.assertEqual((data["path"], data["written"]), (str(note), [str(note)]))

    def test_project_add_json_lists_the_project_file(self):
        data = self.json_of("project", "add", "web", "Web app")

        project = str(self.root / "projects" / "web" / "PROJECT.md")
        self.assertEqual((data["path"], data["written"]), (str(self.root / "projects" / "web"), [project]))

    def test_project_edit_json_lists_the_project_file(self):
        data = self.json_of("project", "edit", "api", "--description", "The API")

        project = str(self.root / "projects" / "api" / "PROJECT.md")
        self.assertEqual((data["path"], data["written"]), (project, [project]))

    def test_project_link_json_lists_the_file_it_wrote(self):
        folder = self.tmp / "api-checkout"
        folder.mkdir()

        data = self.json_of("project", "link", "api", str(folder))

        self.assertEqual(len(data["written"]), 1)
        self.assertEqual(data["removed"], [])


if __name__ == "__main__":
    unittest.main()
