import json
import re
import unittest

from tests.test_epics import EpicTestCase


def cells(text):
    """The header names and each line's cells of a table, cut at the header's column starts."""
    header, *lines = text.splitlines()
    starts = [m.start() for m in re.finditer(r"\S+", header)]
    ends = [*starts[1:], None]
    return header.split(), [[line[a:b].strip() for a, b in zip(starts, ends, strict=True)] for line in lines]


class MuspelListTest(EpicTestCase):
    """`muspel list`: epics and issues of the tree in one table."""

    def setUp(self):
        super().setUp()
        self.run_cli("project", "add", "web", "Web")
        self.epic("Login rework", "--due", "2027-01-31")
        self.gate = self.issue("Gate")
        self.cli_ok("issue", "edit", str(self.issue("Urgent")), "--plan", "now")
        self.issue("Waiting", "--blocked-by", str(self.gate))
        self.cli_ok("issue", "close", str(self.issue("Finished")))
        self.cli_ok("issue", "new", "Other project", "--type", "task", "-p", "web")

    def rows(self, *args):
        return cells(self.cli_ok("list", *args))

    def test_list_project_shows_epics_then_issues_by_section(self):
        header, rows = self.rows("-p", "api")
        self.assertEqual(header, ["ID", "TYPE", "STATUS", "PLAN", "DUE", "P", "TITLE", "DONE", "LINKS"])
        self.assertEqual(
            rows,
            [
                ["api:1", "epic", "open", "-", "+45d", "8", "Login rework", "0/0", ""],
                ["api:3", "task", "open", "now", "-", "3", "Urgent", "", ""],
                ["api:2", "task", "open", "backlog", "-", "3", "Gate", "", ""],
                ["api:4", "task", "blocked", "backlog", "-", "3", "Waiting", "", "blocked by api:2"],
            ],
        )

    def test_list_without_project_lists_every_project(self):
        _, rows = self.rows()
        self.assertEqual(sorted({row[0].split(":")[0] for row in rows}), ["api", "web"])

    def test_list_all_adds_closed_notes(self):
        _, rows = self.rows("-p", "api", "--all")
        self.assertIn(["api:5", "task", "done", "-", "-", "3", "Finished", "", ""], rows)

    def test_list_status_blocked_lists_only_blocked_notes(self):
        header, rows = self.rows("-p", "api", "--status", "blocked")
        self.assertEqual([row[header.index("TITLE")] for row in rows], ["Waiting"])

    def test_list_json_holds_epics_then_issues(self):
        data = json.loads(self.cli_ok("list", "-p", "api", "--json"))
        self.assertEqual([r["title"] for r in data["issues"]], ["Login rework", "Urgent", "Gate", "Waiting"])
        self.assertEqual(data["version"], 7)


class SortFixture(EpicTestCase):
    """Issues Low (api, priority 3) and High (web, priority 17), a task due 2027-01-15 with priority 0.5, and an epic
    due 2027-03-01."""

    def setUp(self):
        super().setUp()
        self.run_cli("project", "add", "web", "Web")
        self.epic("Epic B", "--due", "2027-03-01", scored=False)
        self.cli_ok("issue", "edit", str(self.issue("Low")), *self.scores(1))
        low_value = ("--score", "business_value=1", "--score", "risk_reduction=1", "--score", "job_size=13")
        self.issue("Task A", "--due", "2027-01-15", *low_value)
        path = self.cli_ok("issue", "new", "High", "--type", "task", "-p", "web").strip()
        self.cli_ok("issue", "edit", path, *self.scores(8))

    @staticmethod
    def scores(value):
        inputs = ("business_value", "risk_reduction")
        return [arg for name in inputs for arg in ("--score", f"{name}={value}")] + ["--score", "job_size=1"]

    def titles(self, *args):
        header, rows = cells(self.cli_ok("list", *args))
        return [row[header.index("TITLE")] for row in rows]


class MuspelListSortTest(SortFixture):
    def test_list_sort_priority_puts_highest_first_across_projects_and_unscored_kinds_last(self):
        self.assertEqual(self.titles("--sort", "priority")[:2], ["High", "Low"])

    def test_list_sort_due_puts_soonest_first_and_undated_last(self):
        self.assertEqual(self.titles("--sort", "due")[:2], ["Task A", "Epic B"])

    def test_list_sort_title_is_alphabetical(self):
        self.assertEqual(self.titles("--sort", "title"), ["Epic B", "High", "Low", "Task A"])

    def test_list_sort_rank_is_the_default_order(self):
        self.assertEqual(self.titles("--sort", "rank"), self.titles())

    def test_list_sort_unknown_key_is_an_error(self):
        code, _, err = self.run_cli("list", "--sort", "colour")
        self.assertEqual(code, 2)
        self.assertIn("invalid choice", err)

    def test_list_json_sort_orders_epics_and_issues_together(self):
        data = json.loads(self.cli_ok("list", "--sort", "title", "--json"))
        self.assertEqual([r["title"] for r in data["issues"]], ["Epic B", "High", "Low", "Task A"])


class SubListSortTest(SortFixture):
    """The issue and epic lists take the same --sort."""

    def json_titles(self, kind, *args):
        epic = ("--type", "epic") if kind == "epic" else ()
        return [r["title"] for r in json.loads(self.cli_ok("issue", "list", *epic, *args, "--json"))["issues"]]

    def test_issue_list_sort_title_is_alphabetical(self):
        self.issue("Alpha")
        self.assertEqual(self.json_titles("issue", "--sort", "title"), ["Alpha", "High", "Low", "Task A"])

    def test_issue_list_sort_priority_puts_highest_first_across_projects(self):
        self.assertEqual(self.json_titles("issue", "--sort", "priority"), ["High", "Low", "Task A"])

    def test_issue_list_sort_due_puts_soonest_first_and_undated_last(self):
        self.issue("Sooner", "--due", "2027-01-01")
        self.assertEqual(self.json_titles("issue", "--sort", "due")[:2], ["Sooner", "Task A"])

    def test_epic_list_sort_title_is_alphabetical(self):
        self.epic("Alpha epic")
        self.assertEqual(self.json_titles("epic", "--sort", "title"), ["Alpha epic", "Epic B"])


if __name__ == "__main__":
    unittest.main()
