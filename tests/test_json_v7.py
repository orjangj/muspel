"""JSON version 7: one `issues` list, epics included, with the same keys in every row."""

import json
import unittest
from datetime import timedelta

from muspel.render import JSON_VERSION
from tests.test_cli import SCORED, TODAY, CliTestCase

DUE = (TODAY + timedelta(days=45)).isoformat()
EPIC_SCORE = ("--score", "business_value=2", "--score", "risk_reduction=3")


class OneListTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.ok("project", "add", "web", "Web shop")
        self.ok("issue", "new", "Web task", "--type", "task", "-p", "web", *SCORED)
        self.ok("issue", "new", "Rework", "--type", "epic", "-p", "api", "--due", DUE, *EPIC_SCORE)
        self.ok("issue", "new", "Child", "--type", "task", "-p", "api", "--parent", "api:1", *SCORED)
        self.ok("issue", "edit", "api:2", "--plan", "now")
        self.ok("issue", "new", "Later", "--type", "task", "-p", "api", *SCORED)
        self.ok("issue", "new", "Idea", "-p", "api")

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def data(self, *args):
        return json.loads(self.ok(*args, "--json"))

    def test_json_version_is_7(self):
        self.assertEqual((JSON_VERSION, self.data("list")["version"]), (7, 7))

    def test_list_json_has_one_issues_list(self):
        self.assertEqual(sorted(self.data("list")), ["issues", "realm", "version"])

    def test_list_json_rows_come_in_the_table_order(self):
        refs = [r["ref"] for r in self.data("list")["issues"]]

        self.assertEqual(refs, ["api:1", "api:2", "api:3", "api:4", "web:1"])

    def test_list_json_rows_have_the_same_keys_for_every_type(self):
        rows = self.data("list", "--all")["issues"]

        self.assertEqual(len({tuple(r) for r in rows}), 1)

    def test_epic_row_has_its_progress_and_no_blockers(self):
        epic = self.data("list")["issues"][0]

        self.assertEqual(
            (epic["type"], epic["done"], epic["total"], epic["blocked"], epic["raised_by"], epic["plan"]),
            ("epic", 0, 1, False, None, None),
        )
        self.assertEqual(epic["effective_priority"], epic["priority"])

    def test_issue_row_has_null_progress(self):
        child = self.data("list")["issues"][1]

        self.assertEqual((child["done"], child["total"]), (None, None))

    def test_list_type_epic_keeps_only_epics(self):
        self.assertEqual([r["ref"] for r in self.data("list", "--type", "epic")["issues"]], ["api:1"])

    def test_issue_list_type_epic_json_gives_issues_rows(self):
        data = self.data("issue", "list", "--type", "epic", "--children")

        self.assertNotIn("epics", data)
        self.assertEqual([c["title"] for c in data["issues"][0]["children"]], ["Child"])

    def test_issue_list_rows_have_the_epic_row_keys(self):
        issue = self.data("issue", "list")["issues"][0]
        epic = self.data("issue", "list", "--type", "epic")["issues"][0]

        self.assertEqual(list(issue), list(epic))

    def test_forge_json_has_no_todos_count(self):
        _, out, _ = self.run_cli("forge", "--check", "--json")

        self.assertNotIn("todos", json.loads(out))

    def test_list_table_shows_type_and_priority(self):
        header, *lines = self.ok("list", "-p", "api").splitlines()

        self.assertEqual(header.split(), ["ID", "TYPE", "STATUS", "PLAN/DUE", "P", "TITLE"])
        self.assertEqual(lines[0].split()[:5], ["api:1", "epic", "open", "+45d", "8"])
        self.assertEqual(lines[3].split()[:4], ["api:4", "-", "draft", "backlog"])


if __name__ == "__main__":
    unittest.main()
