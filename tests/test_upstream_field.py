import json
import unittest

from tests.test_epics import EpicTestCase

PR = "https://github.com/acme/api/pull/7"
JIRA = "https://acme.atlassian.net/browse/API-18"


class UpstreamFieldTest(EpicTestCase):
    def set_key(self, path, key, value):
        text = path.read_text().replace("upstream:\n", f"{key}: {value}\n", 1)
        path.write_text(text)

    def test_new_issue_has_upstream_key_and_no_github_key(self):
        meta = self.meta(self.issue("A"))

        self.assertIn("upstream", meta)
        self.assertNotIn("github", meta)

    def test_issue_edit_upstream_sets_link_shown_in_upstream_column(self):
        path = self.issue("A")

        self.cli_ok("issue", "edit", str(path), "--upstream", PR)
        self.cli_ok("generate")

        self.assertEqual(self.meta(path)["upstream"], PR)
        self.assertIn("| Upstream |", self.roadmap())
        self.assertIn(f"[#7]({PR})", self.roadmap())

    def test_issue_edit_github_alias_sets_upstream(self):
        path = self.issue("A")

        self.cli_ok("issue", "edit", str(path), "--github", PR)

        self.assertEqual(self.meta(path)["upstream"], PR)

    def test_legacy_github_key_reads_as_upstream_with_warning(self):
        path = self.issue("A")
        text = path.read_text().replace("upstream:\n", f"github: {PR}\n", 1)
        path.write_text(text)

        code, result = self.check()
        self.cli_ok("generate")

        self.assertEqual(code, 0)
        messages = [f["message"] for f in result["findings"] if f["level"] == "warning"]
        self.assertIn("`github` is now `upstream`; rename the key", messages)
        self.assertIn(f"[#7]({PR})", self.roadmap())

    def test_legacy_github_key_reads_as_upstream_in_json(self):
        path = self.issue("A")
        path.write_text(path.read_text().replace("upstream:\n", f"github: {PR}\n", 1))

        data = json.loads(self.cli_ok("issue", "list", "--json"))

        self.assertEqual(data["issues"][0]["upstream"], PR)

    def test_both_github_and_upstream_keys_is_error(self):
        path = self.issue("A")
        path.write_text(path.read_text().replace("upstream:\n", f"upstream: {PR}\ngithub: {PR}\n", 1))

        code, result = self.check()

        self.assertEqual(code, 1)
        self.assertTrue(any("both `github` and `upstream`" in f["message"] for f in result["findings"]))

    def test_issue_edit_upstream_on_legacy_note_drops_github_key(self):
        path = self.issue("A")
        path.write_text(path.read_text().replace("upstream:\n", f"github: {PR}\n", 1))

        self.cli_ok("issue", "edit", str(path), "--upstream", JIRA)

        meta = self.meta(path)
        self.assertEqual((meta.get("upstream"), "github" in meta), (JIRA, False))

    def test_jira_upstream_is_valid_and_labelled_by_key(self):
        path = self.issue("A")

        self.cli_ok("issue", "edit", str(path), "--upstream", JIRA)
        code, _ = self.check()
        self.cli_ok("generate")

        self.assertEqual(code, 0)
        self.assertIn(f"[API-18]({JIRA})", self.roadmap())

    def test_upstream_not_a_url_is_error(self):
        path = self.issue("A")
        path.write_text(path.read_text().replace("upstream:\n", "upstream: issue 7\n", 1))

        code, result = self.check()

        self.assertEqual(code, 1)
        self.assertTrue(any("upstream 'issue 7'" in f["message"] for f in result["findings"]))


if __name__ == "__main__":
    unittest.main()
