"""A frontmatter key muspel does not know is a warning, never an error: muspel ignores it and leaves it in the file."""

import json
import unittest

from tests.helpers import TASK_SCORE, CliTestCase

EPIC_SCORE = ("--score", "business_value=2", "--score", "risk_reduction=3")


class UnknownKeyTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.issue = self.new("Retry failed webhooks", "--type", "task", *TASK_SCORE)
        self.project_file = self.root / "projects" / "api" / "PROJECT.md"

    def new(self, *args):
        code, out, err = self.run_cli("issue", "new", "-p", "api", *args)
        self.assertEqual(code, 0, err)
        return self.root / out.strip()

    def add_key(self, path, line, after="status: open"):
        path.write_text(path.read_text().replace(after, f"{after}\n{line}", 1))

    def check(self, *extra):
        code, out, _ = self.run_cli("forge", "--check", "--json", *extra)
        return code, json.loads(out)["findings"]

    def messages(self, level, *extra):
        return [f["message"] for f in self.check(*extra)[1] if f["level"] == level]

    def test_unknown_key_in_a_note_is_a_warning(self):
        self.add_key(self.issue, "aliases: [webhooks]")

        self.assertIn("unknown key 'aliases'", self.messages("warning"))
        self.assertEqual(self.messages("error"), [])

    def test_forge_writes_with_an_unknown_key(self):
        self.add_key(self.issue, "aliases: [webhooks]")

        code, _, err = self.run_cli("forge")

        self.assertEqual(code, 0, err)
        self.assertIn("Retry failed webhooks", (self.root / "projects" / "api" / "ROADMAP.md").read_text())

    def test_unknown_key_close_to_a_muspel_key_names_it(self):
        self.add_key(self.issue, "blocked-by: []")

        self.assertIn("unknown key 'blocked-by'; did you mean blocked_by?", self.messages("warning"))

    def test_unknown_key_in_an_epic_is_a_warning(self):
        epic = self.new("Rework", "--type", "epic", *EPIC_SCORE)
        self.add_key(epic, "colour: red")

        self.assertIn("unknown key 'colour'", self.messages("warning"))
        self.assertEqual(self.messages("error"), [])

    def test_unknown_key_in_a_project_is_a_warning(self):
        self.add_key(self.project_file, "colour: red", after="description: Backend API")

        warnings = self.messages("warning")

        self.assertTrue(any(m.startswith("unknown key 'colour'") for m in warnings), warnings)
        self.assertEqual(self.messages("error"), [])

    def test_unknown_key_in_a_repos_item_is_a_warning(self):
        item = "repos:\n  - url: github.com/acme/api\n    branch: main"
        self.project_file.write_text(self.project_file.read_text().replace("repos: []", item, 1))

        warnings = self.messages("warning")

        self.assertTrue(any("unknown key 'branch'" in m for m in warnings), warnings)
        self.assertEqual(self.messages("error"), [])

    def test_forge_strict_stops_on_an_unknown_key(self):
        self.add_key(self.issue, "aliases: [webhooks]")

        code, _ = self.check("--strict")

        self.assertEqual(code, 1)

    def test_unknown_key_stays_in_the_file_when_a_field_is_edited(self):
        self.add_key(self.issue, "aliases: [webhooks]")

        code, _, err = self.run_cli("issue", "edit", "api:1", "--plan", "now")

        self.assertEqual(code, 0, err)
        self.assertIn("aliases: [webhooks]\n", self.issue.read_text())

    def test_unknown_project_key_stays_when_the_project_is_edited(self):
        self.add_key(self.project_file, "colour: red", after="description: Backend API")

        code, _, err = self.run_cli("project", "edit", "api", "--description", "Shop API")

        self.assertEqual(code, 0, err)
        self.assertIn("colour: red\n", self.project_file.read_text())

    def test_unknown_key_is_not_in_the_json(self):
        self.add_key(self.issue, "aliases: [webhooks]")

        _, out, _ = self.run_cli("issue", "list", "--json")

        self.assertNotIn("aliases", json.loads(out)["issues"][0])

    def test_tracker_in_a_repos_item_is_an_unknown_key(self):
        item = "repos:\n  - url: github.com/acme/api\n    tracker: self"
        self.project_file.write_text(self.project_file.read_text().replace("repos: []", item, 1))

        self.assertIn("repos item: unknown key 'tracker'", self.messages("warning"))


if __name__ == "__main__":
    unittest.main()
