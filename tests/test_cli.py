import contextlib
import datetime
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from kestrel.cli import main

TODAY = datetime.date(2026, 12, 17)


class CliTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "plans"
        self.env = {"XDG_CONFIG_HOME": str(self.tmp / "config")}

    def run_cli(self, *args, cwd=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(args), env=self.env, cwd=cwd or self.tmp, today=TODAY)
        return code, out.getvalue(), err.getvalue()

    def setup_tree(self):
        self.assertEqual(self.run_cli("init", str(self.root))[0], 0)
        self.assertEqual(self.run_cli("add", "api", "Backend API")[0], 0)


class InitAddTest(CliTestCase):
    def test_init_then_add_from_outside_tree_uses_user_config(self):
        self.setup_tree()

        self.assertTrue((self.root / "projects" / "api" / "ROADMAP.md").is_file())

    def test_add_reserved_name_fails_with_message(self):
        self.setup_tree()

        code, _, err = self.run_cli("add", "shared", "x")

        self.assertEqual(code, 2)
        self.assertIn("reserved", err)

    def test_no_tree_fails_with_hint(self):
        code, _, err = self.run_cli("check")

        self.assertEqual(code, 2)
        self.assertIn("kestrel init", err)


class NewCheckGenerateShowTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()

    def test_new_prints_path_of_note(self):
        code, out, _ = self.run_cli("new", "api", "bug", "It hangs")

        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), str(self.root / "projects" / "api" / "issues" / "it-hangs.md"))

    def test_new_without_project_outside_linked_checkout_fails(self):
        code, _, err = self.run_cli("new", "bug", "It hangs")

        self.assertEqual(code, 2)
        self.assertIn("project", err)

    def test_new_without_project_in_linked_checkout_uses_its_project(self):
        checkout = self.tmp / "api-checkout"
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        subprocess.run(
            ["git", "-C", str(checkout), "remote", "add", "origin", "git@github.com:acme/api.git"], check=True
        )
        self.assertEqual(self.run_cli("link", "api", str(checkout))[0], 0)

        code, out, _ = self.run_cli("new", "task", "Upgrade driver", cwd=checkout)

        self.assertEqual(code, 0)
        self.assertIn(os.path.join("projects", "api", "issues"), out)

    def test_check_errors_exit_one(self):
        (self.root / "projects" / "api" / "issues" / "bad.md").write_text("---\ntype: story\n---\n# Bad\n")

        code, out, _ = self.run_cli("check")

        self.assertEqual(code, 1)
        self.assertIn("projects/api/issues/bad.md: error: type 'story'", out)

    def test_check_warnings_only_exit_zero(self):
        self.run_cli("new", "api", "task", "Unscored")

        code, out, _ = self.run_cli("check")

        self.assertEqual(code, 0)
        self.assertIn("warning: not scored", out)

    def test_generate_check_exit_one_when_stale_zero_when_current(self):
        self.run_cli("new", "api", "task", "One")

        stale, _, _ = self.run_cli("generate", "--check")
        self.run_cli("generate")
        current, _, _ = self.run_cli("generate", "--check")

        self.assertEqual((stale, current), (1, 0))

    def test_generate_then_show_prints_note(self):
        self.run_cli("new", "api", "task", "Only one")
        note = self.root / "projects" / "api" / "issues" / "only-one.md"
        note.write_text(note.read_text().replace("plan: backlog", "plan: now"))
        self.run_cli("generate")

        code, out, _ = self.run_cli("show", "api:now:1")

        self.assertEqual(code, 0)
        self.assertIn("# Only one", out)

    def test_show_path_prints_only_path(self):
        self.run_cli("new", "api", "task", "Only one")
        self.run_cli("generate")

        _, out, _ = self.run_cli("show", "--path", "api:backlog:1")

        self.assertEqual(out.strip(), str(self.root / "projects" / "api" / "issues" / "only-one.md"))

    def test_list_json_prints_versioned_issues(self):
        self.run_cli("new", "api", "task", "One")

        _, out, _ = self.run_cli("list", "--json")

        self.assertEqual(json.loads(out)["issues"][0]["title"], "One")

    def test_list_text_shows_no_plan_for_closed_issue(self):
        path = Path(self.run_cli("new", "api", "task", "Done thing")[1].strip())
        path.write_text(path.read_text().replace("status: open", "status: done"))

        _, out, _ = self.run_cli("list")

        self.assertNotIn("backlog", out)

    def test_history_dates_parse_and_filter(self):
        path = Path(self.run_cli("new", "api", "task", "Done thing")[1].strip())
        path.write_text(path.read_text().replace("status: open", "status: done") + "\n## Outcome\n\nShipped.\n")

        code, out, _ = self.run_cli("history", "--since", "2026-12-01")

        self.assertEqual(code, 0)
        self.assertIn("1 done: 1 task.", out)
        self.assertIn("Shipped.", out)

    def test_history_bad_date_fails(self):
        code, _, err = self.run_cli("history", "--since", "last-quarter")

        self.assertEqual(code, 2)
        self.assertIn("YYYY-MM-DD", err)

    def test_prune_dry_run_lists_expired(self):
        path = Path(self.run_cli("new", "api", "task", "Ancient")[1].strip())
        path.write_text(
            path.read_text().replace("status: open", "status: done").replace("since: 2026-12-17", "since: 2024-01-01")
        )

        code, out, _ = self.run_cli("prune", "--dry-run")

        self.assertEqual(code, 0)
        self.assertIn("ancient.md", out)
        self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()


class HookTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.run_cli("generate")

    def hook(self, event, payload):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(
                ["hook", event], env=self.env, cwd=self.tmp, today=TODAY, stdin=io.StringIO(json.dumps(payload))
            )
        return code, err.getvalue()

    def test_hook_post_edit_invalid_issue_note_exits_two_with_errors(self):
        note = self.root / "projects" / "api" / "issues" / "bad.md"
        note.write_text("---\ntype: story\n---\n# Bad\n")

        code, err = self.hook("post-edit", {"tool_input": {"file_path": str(note)}})

        self.assertEqual(code, 2)
        self.assertIn("type 'story'", err)

    def test_hook_post_edit_valid_note_exits_zero(self):
        note = Path(self.run_cli("new", "api", "task", "Fine")[1].strip())

        self.assertEqual(self.hook("post-edit", {"tool_input": {"file_path": str(note)}}), (0, ""))

    def test_hook_post_edit_file_outside_tree_exits_zero(self):
        other = self.tmp / "elsewhere.md"
        other.write_text("---\ntype: story\n---\n")

        self.assertEqual(self.hook("post-edit", {"tool_input": {"file_path": str(other)}})[0], 0)

    def test_hook_stop_stale_roadmap_exits_two(self):
        self.run_cli("new", "api", "task", "New")

        code, err = self.hook("stop", {"cwd": str(self.tmp), "stop_hook_active": False})

        self.assertEqual(code, 2)
        self.assertIn("kestrel generate", err)

    def test_hook_stop_already_continuing_exits_zero(self):
        self.run_cli("new", "api", "task", "New")

        self.assertEqual(self.hook("stop", {"cwd": str(self.tmp), "stop_hook_active": True})[0], 0)

    def test_hook_stop_current_roadmap_exits_zero(self):
        self.assertEqual(self.hook("stop", {"cwd": str(self.tmp), "stop_hook_active": False}), (0, ""))

    def test_hook_bad_input_exits_zero(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["hook", "stop"], env=self.env, cwd=self.tmp, today=TODAY, stdin=io.StringIO("not json"))

        self.assertEqual(code, 0)
