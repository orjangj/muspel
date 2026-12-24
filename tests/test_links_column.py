"""`issue list` names each open blocker of a row, and the issue a raised blocker blocks, in a LINKS
column after the title."""

import json
import unittest

from tests.test_cli import CliTestCase


class LinksColumnTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def new(self, title, *extra):
        self.ok("issue", "new", "-p", "api", title, "--type", "task", *extra)

    def line_of(self, out, ref):
        return next(line for line in out.splitlines() if line.startswith(ref + " "))

    def test_issue_list_shows_the_ref_of_an_open_blocker_after_the_title(self):
        self.new("Blocker")
        self.new("Waiter", "--blocked-by", "api:1")

        out = self.ok("issue", "list")

        self.assertTrue(out.splitlines()[0].endswith("MISSING  LINKS"), out)
        self.assertTrue(self.line_of(out, "api:2").endswith("score    blocked by api:1"), out)

    def test_issue_list_orders_columns_type_before_status_and_links_last(self):
        self.new("Blocker")
        self.new("Waiter", "--blocked-by", "api:1")

        header = self.ok("issue", "list").splitlines()[0].split()

        self.assertEqual(header, ["ID", "TYPE", "STATUS", "PLAN", "DUE", "P", "TITLE", "MISSING", "LINKS"])

    def test_issue_list_without_links_has_no_column(self):
        self.new("Alone")

        self.assertNotIn("LINKS", self.ok("issue", "list"))

    def test_issue_list_has_no_blocked_by_column(self):
        self.new("Blocker")
        self.new("Waiter", "--blocked-by", "api:1")

        self.assertNotIn("BLOCKED BY", self.ok("issue", "list"))

    def test_issue_list_names_a_note_blocker_and_a_url(self):
        self.new("Review")
        self.new("Waiter", "--blocked-by", "api:1", "--blocked-by", "https://github.com/acme/api/pull/12")

        line = self.line_of(self.ok("issue", "list"), "api:2")

        self.assertTrue(line.endswith("blocked by api:1, #12"), line)

    def test_closed_blocker_is_not_shown(self):
        self.new("Blocker")
        self.new("Waiter", "--blocked-by", "api:1")
        self.ok("issue", "close", "api:1")

        self.assertNotIn("LINKS", self.ok("issue", "list"))

    def test_issue_json_gives_open_blocker_refs(self):
        self.new("Blocker")
        self.new("Waiter", "--blocked-by", "api:1")

        rows = json.loads(self.ok("issue", "list", "--json"))["issues"]

        self.assertEqual({r["ref"]: r["open_blocker_refs"] for r in rows}, {"api:1": [], "api:2": ["api:1"]})


if __name__ == "__main__":
    unittest.main()
