import unittest
from pathlib import Path

from tests.test_cli import CliTestCase


class CloseUnblocksTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.gate = self.issue("Gate")

    def issue(self, title, *extra):
        code, out, err = self.run_cli("issue", "new", title, "--type", "task", "-p", "api", *extra)
        self.assertEqual(code, 0, err)
        return Path(out.strip())

    def test_issue_close_without_dependents_prints_only_path(self):
        _, out, _ = self.run_cli("issue", "close", str(self.gate))

        self.assertEqual(out.splitlines(), [str(self.gate)])

    def test_issue_close_prints_each_issue_it_unblocks(self):
        self.issue("Waiting issue", "--blocked-by", str(self.gate))
        self.issue("Waiting task", "--blocked-by", str(self.gate))

        _, out, _ = self.run_cli("issue", "close", str(self.gate))

        self.assertEqual(out.splitlines()[1:], ['api: "Waiting issue" unblocked', 'api: "Waiting task" unblocked'])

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


if __name__ == "__main__":
    unittest.main()
