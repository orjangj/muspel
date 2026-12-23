import json

from tests.test_epics import EpicTestCase


class TypeFilterTest(EpicTestCase):
    """`--type` on `muspel issue list` and `muspel list`: a type or a subtype, repeatable."""

    def setUp(self):
        super().setUp()
        self.cli_ok("issue", "new", "Crash", "--type", "bug", "-p", "api")
        self.cli_ok("issue", "close", self.cli_ok("issue", "new", "Old crash", "--type", "bug", "-p", "api").strip())
        self.cli_ok("issue", "new", "Faster search", "--type", "enhancement", "-p", "api")
        self.cli_ok("issue", "new", "Why slow", "--type", "investigation", "-p", "api")
        self.issue("Rotate keys")
        self.epic("Login rework")

    def issue_titles(self, *args):
        return [
            row["title"] for row in json.loads(self.cli_ok("issue", "list", "-p", "api", "--json", *args))["issues"]
        ]

    def test_issue_list_type_bug_lists_only_open_bugs(self):
        self.assertEqual(self.issue_titles("--type", "bug"), ["Crash"])

    def test_issue_list_type_bug_all_lists_open_and_closed_bugs(self):
        self.assertEqual(sorted(self.issue_titles("--type", "bug", "--all")), ["Crash", "Old crash"])

    def test_issue_list_type_subtype_lists_that_subtype(self):
        self.assertEqual(self.issue_titles("--type", "investigation"), ["Why slow"])

    def test_issue_list_type_repeated_lists_either(self):
        self.assertEqual(sorted(self.issue_titles("--type", "bug", "--type", "feature")), ["Crash", "Faster search"])

    def test_issue_list_unknown_type_is_usage_error(self):
        code, _, err = self.run_cli("issue", "list", "--type", "story")
        self.assertEqual(code, 2)
        self.assertIn("story", err)

    def test_list_type_keeps_only_issues_of_that_type(self):
        data = json.loads(self.cli_ok("list", "-p", "api", "--type", "bug", "--json"))
        self.assertEqual(
            {k: [r["title"] for r in data[k]] for k in ("epics", "issues", "todos")},
            {"epics": [], "issues": ["Crash"], "todos": []},
        )
