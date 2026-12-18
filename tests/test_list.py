import json
import unittest

from tests.test_epics import EpicTestCase


class MuspelListTest(EpicTestCase):
    """`muspel list`: epics, issues and chores of the tree in one table."""

    def setUp(self):
        super().setUp()
        self.run_cli("project", "add", "web", "Web")
        self.epic("Login rework", "--due", "2027-01-31")
        self.gate = self.issue("Gate")
        self.cli_ok("issue", "move", str(self.issue("Urgent")), "now")
        self.issue("Waiting", "--blocked-by", str(self.gate))
        self.chore("Rotate keys", "--due", "2027-02-01")
        self.cli_ok("issue", "close", str(self.issue("Finished")))
        self.cli_ok("issue", "new", "task", "Other project", "-p", "web")

    def rows(self, *args):
        lines = self.cli_ok("list", *args).splitlines()
        return lines[0].split(), [line.split(None, 4) for line in lines[1:]]

    def test_list_project_shows_epics_then_issues_by_section_then_chores(self):
        header, rows = self.rows("-p", "api")
        self.assertEqual(header, ["PROJECT", "KIND", "STATUS", "PLAN/DUE", "TITLE"])
        self.assertEqual(
            rows,
            [
                ["api", "epic", "open", "2027-01-31", "Login rework"],
                ["api", "issue", "open", "now", "Urgent"],
                ["api", "issue", "open", "backlog", "Gate"],
                ["api", "issue", "blocked", "backlog", "Waiting"],
                ["api", "chore", "open", "2027-02-01", "Rotate keys"],
            ],
        )

    def test_list_without_project_lists_every_project(self):
        _, rows = self.rows()
        self.assertEqual(sorted({row[0] for row in rows}), ["api", "web"])

    def test_list_all_adds_closed_notes(self):
        _, rows = self.rows("-p", "api", "--all")
        self.assertIn(["api", "issue", "done", "-", "Finished"], rows)

    def test_list_status_blocked_lists_only_blocked_notes(self):
        _, rows = self.rows("-p", "api", "--status", "blocked")
        self.assertEqual([row[4] for row in rows], ["Waiting"])

    def test_list_json_holds_each_kind(self):
        data = json.loads(self.cli_ok("list", "-p", "api", "--json"))
        self.assertEqual(
            {k: [r["title"] for r in data[k]] for k in ("epics", "issues", "chores")},
            {"epics": ["Login rework"], "issues": ["Urgent", "Gate", "Waiting"], "chores": ["Rotate keys"]},
        )
        self.assertEqual(data["version"], 2)


if __name__ == "__main__":
    unittest.main()
