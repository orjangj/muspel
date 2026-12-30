"""One table for `list`, `issue list` and `issue search`: the commands choose rows, not columns."""

import unittest
from datetime import timedelta

from tests.helpers import TASK_SCORE, TODAY, CliTestCase

DUE = (TODAY + timedelta(days=45)).isoformat()
EPIC_SCORE = ("--score", "business_value=2", "--score", "risk_reduction=3")
FIXED = ["ID", "TYPE", "STATUS", "PLAN", "DUE", "P", "TITLE"]


class ListTableTest(CliTestCase):
    """api:1 epic Rework due in 45 days; api:2 task Child under it, in now; api:3 task Later."""

    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.ok("issue", "new", "Rework", "--type", "epic", "-p", "api", "--due", DUE, *EPIC_SCORE)
        self.ok("issue", "new", "Child", "--type", "task", "-p", "api", "--parent", "api:1", *TASK_SCORE)
        self.ok("issue", "edit", "api:2", "--plan", "now")
        self.ok("issue", "new", "Later", "--type", "task", "-p", "api", *TASK_SCORE)

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def table(self, *args):
        header, *lines = self.ok(*args).splitlines()
        return header.split(), {line.split()[0]: line for line in lines}

    def test_list_issue_list_and_search_have_the_same_columns_for_the_same_rows(self):
        commands = (("list", "--type", "task"), ("issue", "list"), ("issue", "search", "Later"))

        self.assertEqual([self.table(*args)[0] for args in commands], [FIXED, FIXED, FIXED])

    def test_list_adds_the_done_column_for_its_epics(self):
        self.assertEqual(self.table("list")[0], [*FIXED, "DONE"])

    def test_an_issue_line_is_the_same_in_list_and_issue_list(self):
        self.assertEqual(self.table("list", "--type", "task")[1]["api:3"], self.table("issue", "list")[1]["api:3"])

    def test_an_issue_line_shows_its_plan_and_its_due_date(self):
        child = self.table("issue", "list")[1]["api:2"].split()

        self.assertEqual(child[:6], ["api:2", "task", "open", "now", "+45d", "4"])

    def test_epic_list_has_the_same_columns_and_its_progress(self):
        header, lines = self.table("issue", "list", "--type", "epic")

        self.assertEqual(header, [*FIXED, "DONE"])
        self.assertEqual(lines["api:1"].split(), ["api:1", "epic", "open", "-", "+45d", "8", "Rework", "0/1"])

    def test_epic_line_is_the_same_in_list_and_epic_list(self):
        epic_list = self.table("issue", "list", "--type", "epic")[1]["api:1"]

        self.assertEqual(self.table("list")[1]["api:1"].split(), epic_list.split())

    def test_epic_children_come_under_the_epic_with_the_same_columns(self):
        lines = self.ok("issue", "list", "--type", "epic", "--children").splitlines()

        self.assertEqual(lines[2].split(), ["api:2", "task", "open", "now", "+45d", "4", "Child"])
        self.assertIn("    Child", lines[2])

    def test_a_draft_shows_dashes_and_no_missing_column(self):
        self.ok("issue", "new", "Idea", "-p", "api")

        for args, done in ((("list",), ["DONE"]), (("issue", "list"), [])):
            with self.subTest(args=args):
                header, lines = self.table(*args)
                self.assertEqual(header, [*FIXED, *done])
                self.assertEqual(lines["api:4"].split(), ["api:4", "-", "draft", "backlog", "-", "-", "Idea"])

    def test_a_blocked_issue_adds_a_links_column_in_list(self):
        self.ok("issue", "edit", "api:3", "--blocked-by", "api:2")

        header, lines = self.table("list")

        self.assertEqual(header, [*FIXED, "DONE", "LINKS"])
        self.assertTrue(lines["api:3"].endswith("blocked by api:2"))


if __name__ == "__main__":
    unittest.main()


class UpstreamColumnTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.ok("issue", "new", "Fix cart", "--type", "task", "-p", "api", *TASK_SCORE)
        self.ok("issue", "new", "Later", "--type", "task", "-p", "api", *TASK_SCORE)

    ok = ListTableTest.ok
    table = ListTableTest.table

    def test_no_upstream_shows_no_upstream_column(self):
        self.assertEqual(self.table("issue", "list")[0], FIXED)

    def test_an_upstream_link_adds_the_upstream_column_with_its_short_ref(self):
        self.ok("issue", "edit", "api:1", "--upstream", "https://github.com/acme/shop/issues/12")

        header, lines = self.table("issue", "list")

        self.assertEqual(header, [*FIXED, "UPSTREAM"])
        self.assertEqual(lines["api:1"].split()[-1], "acme/shop#12")

    def test_several_upstream_links_show_the_first_and_a_count(self):
        self.ok("issue", "edit", "api:1", "--upstream", "https://github.com/acme/shop/issues/12")
        self.ok("issue", "edit", "api:1", "--append", "--upstream", "https://acme.atlassian.net/browse/SHOP-3")

        self.assertEqual(self.table("issue", "list")[1]["api:1"].split()[-2:], ["acme/shop#12", "+1"])
