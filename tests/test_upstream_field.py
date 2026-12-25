import unittest

from tests.test_epics import EpicTestCase

PR = "https://github.com/acme/api/pull/7"
JIRA = "https://acme.atlassian.net/browse/API-18"


class UpstreamFieldTest(EpicTestCase):
    def test_new_issue_has_upstream_key_and_no_github_key(self):
        meta = self.meta(self.issue("A"))

        self.assertIn("upstream", meta)
        self.assertNotIn("github", meta)

    def test_issue_edit_upstream_sets_link_shown_in_upstream_column(self):
        path = self.issue("A")

        self.cli_ok("issue", "edit", str(path), "--upstream", PR)
        self.cli_ok("forge")

        self.assertEqual(self.meta(path)["upstream"], [PR])
        self.assertIn("| Upstream |", self.roadmap())
        self.assertIn(f"[#7]({PR})", self.roadmap())

    def test_github_key_is_an_unknown_key(self):
        path = self.issue("A")
        path.write_text(path.read_text().replace("upstream: []\n", f"github: {PR}\n", 1))

        code, result = self.check()

        self.assertEqual(code, 0)
        messages = [f["message"] for f in result["findings"] if f["level"] == "warning"]
        self.assertIn("unknown key 'github'", messages)

    def test_forge_writes_a_single_url_as_a_list(self):
        path = self.issue("A")
        path.write_text(path.read_text().replace("upstream: []\n", f"upstream: {PR}\n", 1))

        self.cli_ok("forge")

        self.assertIn(f"upstream: [{PR}]\n", path.read_text())

    def test_forge_writes_an_empty_upstream_as_an_empty_list(self):
        path = self.issue("A")
        path.write_text(path.read_text().replace("upstream: []\n", "upstream:\n", 1))

        self.cli_ok("forge")

        self.assertIn("upstream: []\n", path.read_text())

    def test_forge_check_leaves_a_single_url_as_written(self):
        path = self.issue("A")
        path.write_text(path.read_text().replace("upstream: []\n", f"upstream: {PR}\n", 1))

        self.run_cli("forge", "--check")

        self.assertIn(f"upstream: {PR}\n", path.read_text())

    def test_jira_upstream_is_valid_and_labelled_by_key(self):
        path = self.issue("A")

        self.cli_ok("issue", "edit", str(path), "--upstream", JIRA)
        code, _ = self.check()
        self.cli_ok("forge")

        self.assertEqual(code, 0)
        self.assertIn(f"[API-18]({JIRA})", self.roadmap())

    def test_upstream_not_a_url_is_error(self):
        path = self.issue("A")
        path.write_text(path.read_text().replace("upstream: []\n", "upstream: [issue 7]\n", 1))

        code, result = self.check()

        self.assertEqual(code, 1)
        self.assertTrue(any("upstream 'issue 7'" in f["message"] for f in result["findings"]))


if __name__ == "__main__":
    unittest.main()
