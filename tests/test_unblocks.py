import unittest
from pathlib import Path

from tests.test_cli import CliTestCase


class CloseUnblocksTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.gate = self.issue("Gate")

    def issue(self, title, *extra):
        code, out, err = self.run_cli("issue", "new", "task", title, "-p", "api", *extra)
        self.assertEqual(code, 0, err)
        return Path(out.strip())

    def chore(self, title, *extra):
        code, out, err = self.run_cli("chore", "new", title, "-p", "api", *extra)
        self.assertEqual(code, 0, err)
        return Path(out.strip())

    def test_issue_close_without_dependents_prints_only_path(self):
        _, out, _ = self.run_cli("issue", "close", str(self.gate))

        self.assertEqual(out.splitlines(), [str(self.gate)])

    def test_issue_close_prints_issue_and_chore_it_unblocks(self):
        self.issue("Waiting issue", "--blocked-by", str(self.gate))
        self.chore("Waiting chore", "--blocked-by", str(self.gate))

        _, out, _ = self.run_cli("issue", "close", str(self.gate))

        self.assertEqual(out.splitlines()[1:], ['api: "Waiting chore" unblocked', 'api: "Waiting issue" unblocked'])

    def test_issue_close_does_not_list_note_with_other_open_blocker(self):
        other = self.issue("Other")
        self.issue("Waiting", "--blocked-by", str(self.gate), "--blocked-by", str(other))

        _, out, _ = self.run_cli("issue", "close", str(self.gate))

        self.assertEqual(out.splitlines()[1:], [])

    def test_issue_close_does_not_list_note_with_open_url_blocker(self):
        self.issue("Waiting", "--blocked-by", str(self.gate), "--blocked-by", "https://github.com/acme/api/pull/1")

        _, out, _ = self.run_cli("issue", "close", str(self.gate))

        self.assertEqual(out.splitlines()[1:], [])

    def test_issue_close_does_not_list_closed_dependent(self):
        waiting = self.issue("Waiting", "--blocked-by", str(self.gate))
        self.run_cli("issue", "close", str(waiting), "--wontfix")

        _, out, _ = self.run_cli("issue", "close", str(self.gate))

        self.assertEqual(out.splitlines()[1:], [])

    def test_chore_close_prints_chore_it_unblocks(self):
        first = self.chore("First")
        self.chore("Second", "--blocked-by", str(first))

        _, out, _ = self.run_cli("chore", "close", str(first))

        self.assertEqual(out.splitlines()[1:], ['api: "Second" unblocked'])


if __name__ == "__main__":
    unittest.main()
