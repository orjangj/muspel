"""`forge --check` checks the shape of a link on a tracker muspel reads, in `upstream` and `blocked_by`."""

import unittest

from muspel import check
from muspel.check import check_tree
from tests.helpers import TreeTestCase
from tests.test_check import TODAY

GOOD = [
    "https://github.com/acme/api/issues/12",
    "https://github.com/acme/api/pull/7",
    "https://acme.atlassian.net/browse/API-18",
    "https://bitbucket.org/acme/api/pull-requests/12",
    "https://example.org/tickets/9",
]
BAD = [
    ("https://github.com/acme/api/tree/main", "is not a GitHub issue or pull request URL"),
    ("https://acme.atlassian.net/jira/API-18", "is not a Jira issue URL, like https://<site>.atlassian.net/browse/"),
    ("https://bitbucket.org/acme/api/issues/3", "is not a Bitbucket pull request URL, like https://bitbucket.org/"),
]


class TrackerUrlTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")

    def messages(self, level):
        return [f.message for f in check_tree(self.tree, today=TODAY) if f.level == level]

    def assertError(self, fragment):
        errors = self.messages("error")
        self.assertTrue(any(fragment in m for m in errors), f"no error with {fragment!r} in {errors}")

    def test_well_formed_tracker_links_pass(self):
        self.write_issue("api", "x", upstream=GOOD, blocked_by=GOOD)

        self.assertEqual(self.messages("error"), [])

    def test_malformed_upstream_on_a_tracker_host_is_an_error(self):
        for url, message in BAD:
            with self.subTest(url=url):
                self.write_issue("api", "x", upstream=[url])

                self.assertError(f"upstream '{url}' {message}")

    def test_malformed_blocked_by_on_a_tracker_host_is_an_error(self):
        for url, message in BAD:
            with self.subTest(url=url):
                self.write_issue("api", "x", blocked_by=[url])

                self.assertError(f"blocked_by '{url}' {message}")

    def test_check_holds_no_tracker_pattern_of_its_own(self):
        self.assertFalse(hasattr(check, "GITHUB_ISSUE"))


if __name__ == "__main__":
    unittest.main()
