"""JSON version 8: `upstream` is a list of URLs, list options take --append and --remove, the filing aids are gone."""

import json
import unittest

from muspel.render import JSON_VERSION
from tests.test_cli import SCORED, CliTestCase

ISSUE = "https://github.com/acme/api/issues/41"
PR = "https://github.com/acme/api/pull/57"
BACKPORT = "https://github.com/acme/api/pull/63"


class V8TestCase(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.task = self.new("Retry failed webhooks", "--type", "task", *SCORED)

    def new(self, *args):
        code, out, err = self.run_cli("issue", "new", "-p", "api", *args)
        self.assertEqual(code, 0, err)
        return self.root / out.strip()

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def fails(self, *args):
        code, _, err = self.run_cli(*args)
        self.assertEqual(code, 2, err)
        return err

    def row(self, ref="api:1"):
        rows = json.loads(self.ok("issue", "list", "--all", "--json"))["issues"]
        return next(r for r in rows if r["ref"] == ref)


class FilingAidsTest(V8TestCase):
    def test_json_version_is_8(self):
        self.assertEqual((JSON_VERSION, json.loads(self.ok("list", "--json"))["version"]), (8, 8))

    def test_issue_row_has_no_filing_keys(self):
        row = self.row()

        self.assertEqual([k for k in ("file_to", "ready_to_file") if k in row], [])

    def test_project_row_has_no_trackers(self):
        project = json.loads(self.ok("project", "list", "--json"))["projects"][0]

        self.assertNotIn("trackers", project)

    def test_tracker_in_a_repos_item_is_an_unknown_key(self):
        path = self.root / "projects" / "api" / "PROJECT.md"
        item = "repos:\n  - url: github.com/acme/api\n    tracker: self"
        path.write_text(path.read_text().replace("repos: []", item, 1))

        _, out, _ = self.run_cli("forge", "--check", "--json")
        findings = json.loads(out)["findings"]

        self.assertIn(("warning", "repos item: unknown key 'tracker'"), [(f["level"], f["message"]) for f in findings])


class UpstreamListTest(V8TestCase):
    def test_upstream_is_an_empty_list_when_unset(self):
        self.assertEqual(self.row()["upstream"], [])

    def test_a_single_upstream_url_reads_as_a_list(self):
        self.task.write_text(self.task.read_text().replace("upstream: []\n", f"upstream: {ISSUE}\n"))

        self.assertEqual(self.row()["upstream"], [ISSUE])

    def test_upstream_option_repeated_sets_the_list(self):
        self.ok("issue", "edit", "api:1", "--upstream", ISSUE, "--upstream", PR)

        self.assertEqual(self.row()["upstream"], [ISSUE, PR])

    def test_append_adds_to_the_list(self):
        self.ok("issue", "edit", "api:1", "--upstream", ISSUE)

        self.ok("issue", "edit", "api:1", "--append", "--upstream", PR, "--upstream", BACKPORT)

        self.assertEqual(self.row()["upstream"], [ISSUE, PR, BACKPORT])

    def test_remove_drops_from_the_list(self):
        self.ok("issue", "edit", "api:1", "--upstream", ISSUE, "--upstream", PR)

        self.ok("issue", "edit", "api:1", "--remove", "--upstream", ISSUE)

        self.assertEqual(self.row()["upstream"], [PR])

    def test_remove_a_value_not_in_the_list_names_the_values(self):
        self.ok("issue", "edit", "api:1", "--upstream", ISSUE)

        err = self.fails("issue", "edit", "api:1", "--remove", "--upstream", PR)

        self.assertIn(ISSUE, err)

    def test_append_without_a_list_option_is_an_error(self):
        err = self.fails("issue", "edit", "api:1", "--append", "--plan", "now")

        self.assertIn("--append", err)

    def test_append_applies_to_every_list_option_in_the_call(self):
        self.new("Upgrade the driver", "--type", "task", *SCORED)
        self.ok("issue", "edit", "api:1", "--upstream", ISSUE)

        self.ok("issue", "edit", "api:1", "--append", "--upstream", PR, "--blocked-by", "api:2")

        row = self.row()
        self.assertEqual((row["upstream"], len(row["blocked_by"])), ([ISSUE, PR], 1))

    def test_remove_a_blocker_by_ref(self):
        self.new("Upgrade the driver", "--type", "task", *SCORED)
        self.new("Pin the client", "--type", "task", *SCORED)
        self.ok("issue", "edit", "api:1", "--blocked-by", "api:2", "--blocked-by", "api:3")

        self.ok("issue", "edit", "api:1", "--remove", "--blocked-by", "api:2")

        self.assertEqual(self.row()["blocked_by"], ["3-pin-the-client.md"])

    def test_append_evidence(self):
        bug = self.new("Webhooks time out", "--type", "bug")

        self.ok("issue", "edit", str(bug), "--append", "--evidence", "static")

        self.assertEqual(self.row("api:2")["evidence"], ["assumed", "static"])

    def test_add_options_are_gone(self):
        for option in ("--add-evidence", "--add-blocked-by"):
            with self.subTest(option=option):
                self.assertIn("unrecognized arguments", self.fails("issue", "edit", "api:1", option, "x"))

    def test_upstream_column_shows_the_first_link_and_a_count(self):
        self.ok("issue", "edit", "api:1", "--upstream", ISSUE, "--upstream", PR, "--upstream", BACKPORT)
        self.ok("forge")

        roadmap = (self.root / "projects" / "api" / "ROADMAP.md").read_text()

        self.assertIn(f"[#41]({ISSUE}) +2", roadmap)


if __name__ == "__main__":
    unittest.main()
