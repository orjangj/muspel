import json
import unittest
from pathlib import Path
from unittest import mock

from muspel.model import parse_note
from tests.test_cli import CliTestCase

PR = "https://github.com/acme/api/pull/7"
ISSUE = "https://github.com/acme/api/issues/12"
OTHER = "https://gitlab.example.com/acme/api/-/issues/3"


def gh(url):
    owner, repo, _, number = url.removeprefix("https://github.com/").split("/")
    return ("gh", "api", f"repos/{owner}/{repo}/issues/{number}", "--jq", ".state")


class RefreshTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.states = {}

    def run_refresh(self, *extra):
        def run(args):
            state = self.states.get(tuple(args))
            return None if state is None else (0, state + "\n")

        with mock.patch("muspel.upstream.run_command", run):
            return self.run_cli("refresh", *extra)

    def todo(self, title, *extra):
        code, out, err = self.run_cli("todo", "new", title, "-p", "api", *extra)
        self.assertEqual(code, 0, err)
        return Path(out.strip())

    def roadmap(self):
        return (self.root / "projects" / "api" / "ROADMAP.md").read_text()

    def test_refresh_without_links_reads_nothing(self):
        code, out, _ = self.run_refresh()

        self.assertEqual((code, out.splitlines()[0]), (0, "0 links read"))

    def test_refresh_closed_pr_unblocks_todo_and_regenerates(self):
        self.todo("Bump pin", "--blocked-by", PR)
        self.states[gh(PR)] = "closed"

        code, out, _ = self.run_refresh()

        self.assertEqual(code, 0)
        self.assertIn(f"{PR}: closed", out)
        self.assertIn('api: "Bump pin" unblocked', out)
        self.assertNotIn(PR, self.roadmap())

    def test_refresh_open_pr_keeps_todo_blocked(self):
        self.todo("Bump pin", "--blocked-by", PR)
        self.states[gh(PR)] = "open"

        _, out, _ = self.run_refresh()

        self.assertNotIn("unblocked", out)
        self.assertIn(PR, self.roadmap())

    def test_refresh_twice_reports_change_once(self):
        self.todo("Bump pin", "--blocked-by", PR)
        self.states[gh(PR)] = "closed"
        self.run_refresh()

        _, out, _ = self.run_refresh()

        self.assertNotIn(f"{PR}: closed", out)
        self.assertNotIn("unblocked", out)

    def test_refresh_reopened_pr_reports_change_and_blocks_again(self):
        self.todo("Bump pin", "--blocked-by", PR)
        self.states[gh(PR)] = "closed"
        self.run_refresh()
        self.states[gh(PR)] = "open"

        _, out, _ = self.run_refresh()

        self.assertIn(f"{PR}: open", out)
        self.assertIn(PR, self.roadmap())

    def test_refresh_lists_closed_blocker_still_named(self):
        path = self.todo("Bump pin", "--blocked-by", PR)
        self.states[gh(PR)] = "closed"

        _, out, _ = self.run_refresh()

        self.assertIn(f'api: "Bump pin" still lists closed {PR}', out)
        self.assertEqual(parse_note(path.read_text())[0]["blocked_by"], [PR])

    def test_refresh_remove_closed_blockers_edits_note(self):
        path = self.todo("Bump pin", "--blocked-by", PR)
        self.states[gh(PR)] = "closed"

        _, out, _ = self.run_refresh("--remove-closed-blockers")

        self.assertIn(f'api: "Bump pin" closed blocker {PR} removed', out)
        self.assertFalse(parse_note(path.read_text())[0].get("blocked_by"))

    def test_refresh_issue_closed_upstream_is_reported(self):
        code, out, err = self.run_cli("issue", "new", "task", "Filed", "-p", "api")
        self.assertEqual(code, 0, err)
        self.run_cli("issue", "edit", out.strip(), "--upstream", ISSUE)
        self.states[gh(ISSUE)] = "closed"

        _, out, _ = self.run_refresh()

        self.assertIn(f'api: "Filed" closed upstream ({ISSUE}), note still open', out)

    def test_refresh_unknown_url_is_reported_and_stays_open(self):
        self.todo("Wait for upstream", "--blocked-by", OTHER)

        code, out, _ = self.run_refresh()

        self.assertEqual(code, 0)
        self.assertIn(f"{OTHER}: unknown (no supported tracker for this URL)", out)
        self.assertIn(OTHER, self.roadmap())

    def test_refresh_missing_cli_keeps_cached_state(self):
        self.todo("Bump pin", "--blocked-by", PR)
        self.states[gh(PR)] = "closed"
        self.run_refresh()
        del self.states[gh(PR)]

        self.run_refresh()

        self.assertNotIn(PR, self.roadmap())

    def test_refresh_writes_cache_that_ignores_itself(self):
        self.todo("Bump pin", "--blocked-by", PR)
        self.states[gh(PR)] = "closed"

        self.run_refresh()

        cache = self.root / ".cache"
        self.assertEqual((cache / ".gitignore").read_text(), "*\n")
        self.assertEqual(json.loads((cache / "upstream.json").read_text())["urls"][PR]["state"], "closed")

    def test_refresh_drops_cache_entry_no_note_links(self):
        path = self.todo("Bump pin", "--blocked-by", PR)
        self.states[gh(PR)] = "closed"
        self.run_refresh()
        self.run_cli("todo", "edit", str(path), "--blocked-by", "")

        self.run_refresh()

        self.assertEqual(json.loads((self.root / ".cache" / "upstream.json").read_text())["urls"], {})

    def test_todo_list_json_after_refresh_counts_closed_url_as_done(self):
        self.todo("Bump pin", "--blocked-by", PR)
        self.states[gh(PR)] = "closed"
        self.run_refresh()

        _, out, _ = self.run_cli("todo", "list", "--json")

        self.assertEqual(json.loads(out)["todos"][0]["blocked"], False)


if __name__ == "__main__":
    unittest.main()
