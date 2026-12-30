"""`muspel project list` prints the same kind of table as the issue lists."""

import unittest

from tests.helpers import TASK_SCORE, CliTestCase

HEADER = ["PROJECT", "NOW", "NEXT", "BACKLOG", "DRAFTS", "REPOS", "DESCRIPTION"]


class ProjectTableTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.ok("project", "add", "storefront-admin", "Admin pages of the shop")

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def table(self):
        header, *lines = self.ok("project", "list").splitlines()
        return header, {line.split()[0]: line for line in lines}

    def test_project_list_has_a_header(self):
        header, _ = self.table()

        self.assertEqual(header.split(), HEADER)

    def test_project_list_counts_issues_per_section_and_drafts_last(self):
        self.ok("issue", "new", "Retry webhooks", "--type", "task", "-p", "api", *TASK_SCORE)
        self.ok("issue", "new", "Idea", "-p", "api")

        _, rows = self.table()

        self.assertEqual(rows["api"].split()[:6], ["api", "0", "0", "1", "1", "-"])

    def test_project_list_counts_repos(self):
        path = self.root / "projects" / "api" / "PROJECT.md"
        path.write_text(path.read_text().replace("repos: []", "repos: [github.com/acme/api, github.com/acme/api-docs]"))

        _, rows = self.table()

        self.assertEqual(rows["api"].split()[5], "2")

    def test_project_list_columns_line_up_with_a_long_name(self):
        header, rows = self.table()

        self.assertEqual(rows["api"].index("0"), header.index("NOW"))


if __name__ == "__main__":
    unittest.main()
