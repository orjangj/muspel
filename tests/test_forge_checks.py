"""`muspel forge` checks the notes before it writes: errors stop it, warnings do not unless --strict."""

import json
import unittest

from tests.test_cli import CliTestCase

BAD_NOTE = "---\nid: 9\ntype: story\nstatus: open\nsince: 2026-12-01\ncreated: 2026-12-01\nplan: backlog\n---\n# Bad\n"
SUMMARY_ONE_WARNING = "1 issues, 0 errors, 1 warnings"  # no Done when


class ForgeChecksTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.roadmap = self.root / "projects" / "api" / "ROADMAP.md"

    def unscored(self):
        self.run_cli("issue", "new", "-p", "api", "Unscored", "--type", "task")

    def bad(self):
        (self.root / "projects" / "api" / "issues" / "9-bad.md").write_text(BAD_NOTE)

    def test_forge_with_warnings_only_writes_and_prints_the_count(self):
        self.unscored()

        code, out, _ = self.run_cli("forge")

        self.assertEqual(code, 0)
        self.assertIn("Unscored", self.roadmap.read_text())
        self.assertNotIn("warning: no `## Done when`", out)
        self.assertEqual(out.splitlines()[-1], SUMMARY_ONE_WARNING)

    def test_forge_with_an_error_writes_nothing_and_exits_one(self):
        self.run_cli("forge")
        before = self.roadmap.read_text()
        self.bad()

        code, out, _ = self.run_cli("forge")

        self.assertEqual(code, 1)
        self.assertIn("projects/api/issues/9-bad.md: error: type 'story'", out)
        self.assertIn("nothing written", out)
        self.assertEqual(self.roadmap.read_text(), before)

    def test_forge_check_lists_warnings_and_exits_zero_when_current(self):
        self.unscored()
        self.run_cli("forge")

        code, out, _ = self.run_cli("forge", "--check")

        self.assertEqual(code, 0)
        self.assertIn("warning: no `## Done when`", out)

    def test_forge_check_with_an_error_exits_one(self):
        self.run_cli("forge")
        self.bad()

        code, out, _ = self.run_cli("forge", "--check")

        self.assertEqual(code, 1)
        self.assertIn("error: type 'story'", out)

    def test_forge_strict_with_a_warning_writes_nothing_and_exits_one(self):
        self.run_cli("forge")
        before = self.roadmap.read_text()
        self.unscored()

        code, out, _ = self.run_cli("forge", "--strict")

        self.assertEqual(code, 1)
        self.assertIn("warning: no `## Done when`", out)
        self.assertEqual(self.roadmap.read_text(), before)

    def test_forge_check_strict_with_a_warning_exits_one(self):
        self.unscored()
        self.run_cli("forge")

        self.assertEqual(self.run_cli("forge", "--check", "--strict")[0], 1)

    def test_forge_json_gives_the_findings(self):
        self.unscored()

        code, out, _ = self.run_cli("forge", "--json")

        data = json.loads(out)
        self.assertEqual((code, data["errors"], data["warnings"], data["issues"]), (0, 0, 1, 1))
        self.assertEqual(data["findings"][0]["message"], "no `## Done when`: say what is true when it is done")

    def test_forge_json_with_an_error_reports_nothing_written(self):
        self.bad()

        code, out, _ = self.run_cli("forge", "--json")

        data = json.loads(out)
        self.assertEqual((code, data["check"], data["errors"]), (1, True, 1))
        self.assertFalse(self.roadmap.exists())

    def test_forge_fetch_with_an_error_does_not_fetch(self):
        self.bad()

        code, out, _ = self.run_cli("forge", "--fetch")

        self.assertEqual(code, 1)
        self.assertNotIn("links read", out)

    def test_trial_command_is_gone(self):
        self.assertEqual(self.run_cli("trial")[0], 2)


if __name__ == "__main__":
    unittest.main()
