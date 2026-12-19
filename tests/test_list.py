import json
import unittest

from tests.test_epics import EpicTestCase


class MuspelListTest(EpicTestCase):
    """`muspel list`: epics, issues and todos of the tree in one table."""

    def setUp(self):
        super().setUp()
        self.run_cli("project", "add", "web", "Web")
        self.epic("Login rework", "--due", "2027-01-31")
        self.gate = self.issue("Gate")
        self.cli_ok("issue", "move", str(self.issue("Urgent")), "now")
        self.issue("Waiting", "--blocked-by", str(self.gate))
        self.todo("Rotate keys", "--due", "2027-02-01")
        self.cli_ok("issue", "close", str(self.issue("Finished")))
        self.cli_ok("issue", "new", "task", "Other project", "-p", "web")

    def rows(self, *args):
        lines = self.cli_ok("list", *args).splitlines()
        return lines[0].split(), [line.split(None, 4) for line in lines[1:]]

    def test_list_project_shows_epics_then_issues_by_section_then_todos(self):
        header, rows = self.rows("-p", "api")
        self.assertEqual(header, ["ID", "KIND", "STATUS", "PLAN/DUE", "TITLE"])
        self.assertEqual(
            rows,
            [
                ["api:1", "epic", "open", "2027-01-31", "Login rework"],
                ["api:3", "issue", "open", "now", "Urgent"],
                ["api:2", "issue", "open", "backlog", "Gate"],
                ["api:4", "issue", "blocked", "backlog", "Waiting"],
                ["api:5", "todo", "open", "2027-02-01", "Rotate keys"],
            ],
        )

    def test_list_without_project_lists_every_project(self):
        _, rows = self.rows()
        self.assertEqual(sorted({row[0].split(":")[0] for row in rows}), ["api", "web"])

    def test_list_all_adds_closed_notes(self):
        _, rows = self.rows("-p", "api", "--all")
        self.assertIn(["api:6", "issue", "done", "-", "Finished"], rows)

    def test_list_status_blocked_lists_only_blocked_notes(self):
        _, rows = self.rows("-p", "api", "--status", "blocked")
        self.assertEqual([row[4] for row in rows], ["Waiting"])

    def test_list_json_holds_each_kind(self):
        data = json.loads(self.cli_ok("list", "-p", "api", "--json"))
        self.assertEqual(
            {k: [r["title"] for r in data[k]] for k in ("epics", "issues", "todos")},
            {"epics": ["Login rework"], "issues": ["Urgent", "Gate", "Waiting"], "todos": ["Rotate keys"]},
        )
        self.assertEqual(data["version"], 4)


class SortFixture(EpicTestCase):
    """Issues Low (api, priority 3) and High (web, priority 24), a todo due 2027-01-15 and an epic due 2027-03-01."""

    def setUp(self):
        super().setUp()
        self.run_cli("project", "add", "web", "Web")
        self.epic("Epic B", "--due", "2027-03-01")
        self.cli_ok("issue", "edit", str(self.issue("Low")), *self.scores(1))
        self.todo("Todo A", "--due", "2027-01-15")
        path = self.cli_ok("issue", "new", "task", "High", "-p", "web").strip()
        self.cli_ok("issue", "edit", path, *self.scores(8))

    @staticmethod
    def scores(value):
        inputs = ("business_value", "time_criticality", "risk_reduction")
        return [arg for name in inputs for arg in ("--score", f"{name}={value}")] + ["--score", "job_size=1"]

    def titles(self, *args):
        return [line.split(None, 4)[4] for line in self.cli_ok("list", *args).splitlines()[1:]]


class MuspelListSortTest(SortFixture):
    def test_list_sort_priority_puts_highest_first_across_projects_and_unscored_kinds_last(self):
        self.assertEqual(self.titles("--sort", "priority")[:2], ["High", "Low"])

    def test_list_sort_due_puts_soonest_first_and_undated_last(self):
        self.assertEqual(self.titles("--sort", "due")[:2], ["Todo A", "Epic B"])

    def test_list_sort_title_is_alphabetical(self):
        self.assertEqual(self.titles("--sort", "title"), ["Epic B", "High", "Low", "Todo A"])

    def test_list_sort_rank_is_the_default_order(self):
        self.assertEqual(self.titles("--sort", "rank"), self.titles())

    def test_list_sort_unknown_key_is_an_error(self):
        code, _, err = self.run_cli("list", "--sort", "colour")
        self.assertEqual(code, 2)
        self.assertIn("invalid choice", err)

    def test_list_json_sort_orders_each_list(self):
        data = json.loads(self.cli_ok("list", "--sort", "title", "--json"))
        self.assertEqual([r["title"] for r in data["issues"]], ["High", "Low"])


class SubListSortTest(SortFixture):
    """The issue, todo and epic lists take the same --sort."""

    def json_titles(self, kind, *args):
        return [r["title"] for r in json.loads(self.cli_ok(kind, "list", *args, "--json"))[f"{kind}s"]]

    def test_issue_list_sort_title_is_alphabetical(self):
        self.issue("Alpha")
        self.assertEqual(self.json_titles("issue", "--sort", "title"), ["Alpha", "High", "Low"])

    def test_issue_list_sort_priority_puts_highest_first_across_projects(self):
        self.assertEqual(self.json_titles("issue", "--sort", "priority"), ["High", "Low"])

    def test_todo_list_sort_due_puts_undated_last(self):
        self.todo("No date")
        self.todo("Sooner", "--due", "2027-01-01")
        self.assertEqual(self.json_titles("todo", "--sort", "due"), ["Sooner", "Todo A", "No date"])

    def test_epic_list_sort_title_is_alphabetical(self):
        self.epic("Alpha epic")
        self.assertEqual(self.json_titles("epic", "--sort", "title"), ["Alpha epic", "Epic B"])


if __name__ == "__main__":
    unittest.main()
