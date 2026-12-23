"""Todos are gone: a step is a checklist line in its issue, a small job is a task, a reminder stays outside muspel.
A note left in a todos folder is an error until the realm is migrated."""

import json
import unittest

from tests.test_cli import SCORED, CliTestCase

OLD_TODO = "---\nid: 4\nstatus: open\nsince: 2026-12-01\ncreated: 2026-12-01\n---\n\n# Renew cert\n"


class NoTodosTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.project = self.root / "projects" / "api"

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def old_todo(self):
        folder = self.project / "todos"
        folder.mkdir()
        (folder / "4-renew-cert.md").write_text(OLD_TODO)

    def test_todo_command_is_gone(self):
        code, _, err = self.run_cli("todo", "list")

        self.assertEqual(code, 2)
        self.assertIn("invalid choice: 'todo'", err)

    def test_note_left_in_a_todos_folder_is_an_error_naming_the_migration(self):
        self.old_todo()

        data = json.loads(self.run_cli("forge", "--check", "--json")[1])

        messages = [f["message"] for f in data["findings"] if f["level"] == "error"]
        self.assertTrue(any("scripts/migrate_realm.py" in m for m in messages), messages)

    def test_roadmap_has_no_todos_section(self):
        self.ok("issue", "new", "-p", "api", "Renew cert", "--type", "task", *SCORED)

        self.ok("forge")

        self.assertNotIn("## Todos", (self.project / "ROADMAP.md").read_text())

    def test_list_json_keeps_an_empty_todos_list(self):
        self.ok("issue", "new", "-p", "api", "Renew cert", "--type", "task", *SCORED)

        data = json.loads(self.ok("list", "--json"))

        self.assertEqual(data["todos"], [])

    def test_a_small_job_is_a_task(self):
        args = ("issue", "new", "-p", "api", "Renew cert", "--type", "task", "--due", "2027-01-10", *SCORED)
        path = self.ok(*args).strip()

        row = json.loads(self.ok("issue", "list", "--json"))["issues"][0]

        self.assertEqual((row["type"], row["due"], row["path"]), ("task", "2027-01-10", path.split("/notes/")[-1]))


if __name__ == "__main__":
    unittest.main()
