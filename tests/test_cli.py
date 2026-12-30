import contextlib
import datetime
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from muspel.cli import main
from muspel.model import parse_note

TODAY = datetime.date(2026, 12, 17)
# A full score, so a new issue is ranked: one without a type or a full score is a draft.
SCORED = ("--score", "business_value=2", "--score", "risk_reduction=3", "--score", "job_size=2")


class CliTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "notes"
        self.env = {"XDG_CONFIG_HOME": str(self.tmp / "config")}
        # `realm init` runs git; keep the user's own git config (identity, signing) out of the tests.
        patcher = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, *args, cwd=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(args), env=self.env, cwd=cwd or self.tmp, today=TODAY)
        return code, out.getvalue(), err.getvalue()

    def hook(self, event, payload):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(
                ["hook", event], env=self.env, cwd=self.tmp, today=TODAY, stdin=io.StringIO(json.dumps(payload))
            )
        return code, err.getvalue()

    def setup_tree(self):
        # No git repo: tests that need no snapshots do not pay for `git init` and a commit.
        self.assertEqual(self.run_cli("realm", "init", "--no-snapshots", str(self.root))[0], 0)
        self.assertEqual(self.run_cli("project", "add", "api", "Backend API")[0], 0)


class InitAddTest(CliTestCase):
    def test_init_then_add_from_outside_tree_uses_user_config(self):
        self.setup_tree()

        self.assertTrue((self.root / "projects" / "api" / "PROJECT.md").is_file())

    def test_add_reserved_name_fails_with_message(self):
        self.setup_tree()

        code, _, err = self.run_cli("project", "add", "shared", "x")

        self.assertEqual(code, 2)
        self.assertIn("reserved", err)

    def test_no_tree_fails_with_hint(self):
        code, _, err = self.run_cli("forge")

        self.assertEqual(code, 2)
        self.assertIn("muspel realm init", err)


class TreeCommandTest(CliTestCase):
    def test_tree_init_prints_tree_and_makes_it_the_realm(self):
        code, out, _ = self.run_cli("realm", "init", str(self.root))

        self.assertEqual(code, 0)
        self.assertIn(str(self.root), out)
        self.assertEqual(self.run_cli("realm", "which")[1], f"{self.root} (your realm)\n")

    def test_tree_init_relative_path_is_from_working_directory(self):
        code, _, _ = self.run_cli("realm", "init", "notes")

        self.assertEqual(code, 0)
        self.assertTrue((self.root / "muspel.toml").is_file())

    def test_tree_init_second_realm_says_it_replaces_the_first(self):
        self.run_cli("realm", "init", str(self.root))

        _, out, _ = self.run_cli("realm", "init", str(self.tmp / "other"))

        self.assertIn(f"replaces {self.root}", out)

    def test_tree_set_points_to_an_existing_realm(self):
        self.run_cli("realm", "init", str(self.root))
        self.run_cli("realm", "init", str(self.tmp / "other"))

        code, _, _ = self.run_cli("realm", "set", str(self.root))

        self.assertEqual((code, self.run_cli("realm", "which")[1]), (0, f"{self.root} (your realm)\n"))

    def test_tree_set_folder_without_toml_exits_two(self):
        self.assertEqual(self.run_cli("realm", "set", str(self.tmp))[0], 2)

    def test_tree_list_add_remove_and_default_are_gone(self):
        for action in ("list", "add", "remove", "default"):
            with self.subTest(action):
                self.assertEqual(self.run_cli("realm", action)[0], 2)

    def test_tree_which_no_tree_exits_one_with_report(self):
        code, _, err = self.run_cli("realm", "which")

        self.assertEqual(code, 1)
        self.assertIn("your realm: not set", err)


class ProjectAddRepoTest(CliTestCase):
    def test_project_add_bad_repo_writes_no_project(self):
        self.setup_tree()

        code, _, err = self.run_cli("project", "add", "demo", "x", "--repo", str(self.tmp / "missing"))

        self.assertEqual(code, 2)
        self.assertIn("not a folder", err)
        self.assertFalse((self.root / "projects" / "demo").exists())

    def test_project_add_repo_linked_elsewhere_writes_no_project(self):
        self.setup_tree()
        checkout = self.tmp / "api-checkout"
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        subprocess.run(
            ["git", "-C", str(checkout), "remote", "add", "origin", "git@github.com:acme/api.git"], check=True
        )
        self.run_cli("project", "link", "api", str(checkout))

        code, _, _ = self.run_cli("project", "add", "demo", "x", "--repo", str(checkout))

        self.assertEqual(code, 2)
        self.assertFalse((self.root / "projects" / "demo").exists())

    def test_project_add_good_repo_links_it(self):
        self.setup_tree()
        checkout = self.tmp / "web-checkout"
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        subprocess.run(
            ["git", "-C", str(checkout), "remote", "add", "origin", "git@github.com:acme/web.git"], check=True
        )

        code, _, _ = self.run_cli("project", "add", "web", "Web", "--repo", str(checkout))

        self.assertEqual(code, 0)
        self.assertIn("github.com/acme/web", (self.root / "projects" / "web" / "PROJECT.md").read_text())


class PathLinkCliTest(CliTestCase):
    def test_project_link_plain_folder_then_new_issue_needs_no_project(self):
        self.setup_tree()
        folder = self.tmp / "scratch"
        folder.mkdir()

        code, out, _ = self.run_cli("project", "link", "api", str(folder), "--realm", str(self.root))
        new_code, new_out, _ = self.run_cli("issue", "new", "Try it", "--type", "task", cwd=folder)

        self.assertEqual(code, 0)
        self.assertIn("this machine", out)
        self.assertEqual(new_code, 0)
        self.assertIn("/projects/api/issues/1-try-it.md", new_out)

    def test_project_list_json_shows_paths_linked_on_this_machine(self):
        self.setup_tree()
        folder = self.tmp / "scratch"
        folder.mkdir()
        self.run_cli("project", "link", "api", str(folder))

        rows = json.loads(self.run_cli("project", "list", "--json")[1])["projects"]

        self.assertEqual(next(r for r in rows if r["name"] == "api")["paths"], [str(folder)])


class NewCheckGenerateShowTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()

    def test_new_prints_path_of_note(self):
        code, out, _ = self.run_cli("issue", "new", "-p", "api", "It hangs", "--type", "bug", "--evidence", "static")

        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), str(self.root / "projects" / "api" / "issues" / "1-it-hangs.md"))

    def test_new_without_project_outside_linked_checkout_fails(self):
        code, _, err = self.run_cli("issue", "new", "It hangs", "--type", "bug", "--evidence", "static")

        self.assertEqual(code, 2)
        self.assertIn("project", err)

    def test_new_without_project_in_linked_checkout_uses_its_project(self):
        checkout = self.tmp / "api-checkout"
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        subprocess.run(
            ["git", "-C", str(checkout), "remote", "add", "origin", "git@github.com:acme/api.git"], check=True
        )
        self.assertEqual(self.run_cli("project", "link", "api", str(checkout))[0], 0)

        code, out, _ = self.run_cli("issue", "new", "Upgrade driver", "--type", "task", cwd=checkout)

        self.assertEqual(code, 0)
        self.assertIn(os.path.join("projects", "api", "issues"), out)

    def test_check_errors_exit_one(self):
        (self.root / "projects" / "api" / "issues" / "bad.md").write_text("---\ntype: story\n---\n# Bad\n")

        code, out, _ = self.run_cli("forge", "--check")

        self.assertEqual(code, 1)
        self.assertIn("projects/api/issues/bad.md: error: type 'story'", out)

    def test_check_warnings_only_exit_zero(self):
        self.run_cli("issue", "new", "-p", "api", "Unscored", "--type", "task")
        self.run_cli("forge")

        code, out, _ = self.run_cli("forge", "--check")

        self.assertEqual(code, 0)
        self.assertIn("warning: no `## Done when`", out)

    def test_generate_check_exit_one_when_stale_zero_when_current(self):
        self.run_cli("issue", "new", "-p", "api", "One", "--type", "task")

        stale, _, _ = self.run_cli("forge", "--check")
        self.run_cli("forge")
        current, _, _ = self.run_cli("forge", "--check")

        self.assertEqual((stale, current), (1, 0))

    def test_generate_then_show_prints_note(self):
        self.run_cli("issue", "new", "-p", "api", "Only one", "--type", "task", *SCORED)
        note = self.root / "projects" / "api" / "issues" / "1-only-one.md"
        note.write_text(note.read_text().replace("plan: backlog", "plan: now"))
        self.run_cli("forge")

        code, out, _ = self.run_cli("issue", "show", "api:now:1")

        self.assertEqual(code, 0)
        self.assertIn("# Only one", out)

    def test_show_path_prints_only_path(self):
        self.run_cli("issue", "new", "-p", "api", "Only one", "--type", "task", *SCORED)
        self.run_cli("forge")

        _, out, _ = self.run_cli("issue", "show", "--path", "api:backlog:1")

        self.assertEqual(out.strip(), str(self.root / "projects" / "api" / "issues" / "1-only-one.md"))

    def test_list_json_prints_versioned_issues(self):
        self.run_cli("issue", "new", "-p", "api", "One", "--type", "task")

        _, out, _ = self.run_cli("issue", "list", "--json")

        self.assertEqual(json.loads(out)["issues"][0]["title"], "One")

    def test_list_text_starts_with_header_row(self):
        self.run_cli("issue", "new", "-p", "api", "One", "--type", "task")

        _, out, _ = self.run_cli("issue", "list")

        self.assertEqual(out.splitlines()[0].split(), ["ID", "TYPE", "STATUS", "PLAN", "DUE", "P", "TITLE"])

    def test_list_text_aligns_titles_across_projects(self):
        self.run_cli("project", "add", "payments", "Payments")
        self.run_cli("issue", "new", "-p", "api", "One", "--type", "task")
        self.run_cli("issue", "new", "-p", "payments", "Two", "--type", "task")

        _, out, _ = self.run_cli("issue", "list")

        lines = out.splitlines()
        self.assertEqual(lines[1].index("One"), lines[2].index("Two"))

    def test_list_text_leaves_out_paths(self):
        self.run_cli("issue", "new", "-p", "api", "One", "--type", "task")

        _, out, _ = self.run_cli("issue", "list")

        self.assertNotIn("issues/1-one.md", out)

    def test_list_paths_adds_path_column(self):
        self.run_cli("issue", "new", "-p", "api", "One", "--type", "task")

        _, out, _ = self.run_cli("issue", "list", "--paths")

        self.assertEqual(out.splitlines()[0].split()[-1], "PATH")
        self.assertIn("projects/api/issues/1-one.md", out.splitlines()[1])

    def test_list_text_shows_no_plan_for_closed_issue(self):
        path = Path(self.run_cli("issue", "new", "-p", "api", "Done thing", "--type", "task")[1].strip())
        path.write_text(path.read_text().replace("status: open", "status: done"))

        _, out, _ = self.run_cli("issue", "list", "--all")

        self.assertIn("Done thing", out)
        self.assertNotIn("backlog", out)

    def test_list_text_hides_closed_issue_by_default(self):
        path = Path(self.run_cli("issue", "new", "-p", "api", "Done thing", "--type", "task")[1].strip())
        path.write_text(path.read_text().replace("status: open", "status: done"))

        _, out, _ = self.run_cli("issue", "list")

        self.assertNotIn("Done thing", out)

    def test_history_dates_parse_and_filter(self):
        path = Path(self.run_cli("issue", "new", "-p", "api", "Done thing", "--type", "task")[1].strip())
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
        path = Path(self.run_cli("issue", "new", "-p", "api", "Ancient", "--type", "task")[1].strip())
        path.write_text(
            path.read_text().replace("status: open", "status: done").replace("since: 2026-12-17", "since: 2024-01-01")
        )

        self.run_cli("forge")

        code, out, _ = self.run_cli("forge", "--check", "--prune")

        self.assertEqual(code, 1)
        self.assertIn("would delete expired projects/api/issues/1-ancient.md", out)
        self.assertTrue(path.exists())

    def test_forge_prune_deletes_expired_and_lists_linkers(self):
        path = Path(self.run_cli("issue", "new", "-p", "api", "Ancient", "--type", "task")[1].strip())
        path.write_text(
            path.read_text().replace("status: open", "status: done").replace("since: 2026-12-17", "since: 2024-01-01")
        )
        linker = Path(self.run_cli("issue", "new", "-p", "api", "Linker", "--type", "task")[1].strip())
        linker.write_text(linker.read_text() + "\nSee [it](1-ancient.md).\n")

        code, out, _ = self.run_cli("forge", "--prune")

        self.assertEqual(code, 0)
        self.assertFalse(path.exists())
        self.assertIn("delete expired projects/api/issues/1-ancient.md", out)
        self.assertIn("  linked from projects/api/issues/2-linker.md", out)

    def test_forge_without_prune_keeps_expired_notes(self):
        path = Path(self.run_cli("issue", "new", "-p", "api", "Ancient", "--type", "task")[1].strip())
        path.write_text(
            path.read_text().replace("status: open", "status: done").replace("since: 2026-12-17", "since: 2024-01-01")
        )

        self.run_cli("forge")

        self.assertTrue(path.exists())

    def test_burn_command_is_gone(self):
        self.assertEqual(self.run_cli("burn")[0], 2)


class IssueNewTypeOptionTest(CliTestCase):
    """`issue new <title> [--type T]`: one positional, so options go anywhere on every supported Python."""

    def setUp(self):
        super().setUp()
        self.setup_tree()

    def test_issue_new_type_option_before_the_title_writes_that_type(self):
        code, out, err = self.run_cli("issue", "new", "--type", "task", "-p", "api", "Rotate keys")

        self.assertEqual(code, 0, err)
        self.assertIn("type: task\n", Path(out.strip()).read_text())

    def test_issue_new_title_alone_is_a_draft_even_when_it_is_a_type_name(self):
        code, out, err = self.run_cli("issue", "new", "bug", "-p", "api")

        self.assertEqual(code, 0, err)
        self.assertIn("type:\n", Path(out.strip()).read_text())

    def test_issue_new_with_two_words_is_a_usage_error(self):
        code, _, err = self.run_cli("issue", "new", "task", "Rotate keys", "-p", "api")

        self.assertEqual(code, 2)
        self.assertIn("unrecognized arguments: Rotate keys", err)


if __name__ == "__main__":
    unittest.main()


class HookTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.run_cli("forge")

    def test_hook_post_edit_invalid_issue_note_exits_two_with_errors(self):
        note = self.root / "projects" / "api" / "issues" / "bad.md"
        note.write_text("---\ntype: story\n---\n# Bad\n")

        code, err = self.hook("post-edit", {"tool_input": {"file_path": str(note)}})

        self.assertEqual(code, 2)
        self.assertIn("type 'story'", err)

    def test_hook_post_edit_valid_note_exits_zero(self):
        note = Path(self.run_cli("issue", "new", "-p", "api", "Fine", "--type", "task")[1].strip())

        self.assertEqual(self.hook("post-edit", {"tool_input": {"file_path": str(note)}}), (0, ""))

    def test_hook_post_edit_file_outside_tree_exits_zero(self):
        other = self.tmp / "elsewhere.md"
        other.write_text("---\ntype: story\n---\n")

        self.assertEqual(self.hook("post-edit", {"tool_input": {"file_path": str(other)}})[0], 0)

    def test_hook_stop_stale_roadmap_exits_two(self):
        self.run_cli("issue", "new", "-p", "api", "New", "--type", "task")

        code, err = self.hook("stop", {"cwd": str(self.tmp), "stop_hook_active": False})

        self.assertEqual(code, 2)
        self.assertIn("muspel forge", err)

    def test_hook_stop_already_continuing_exits_zero(self):
        self.run_cli("issue", "new", "-p", "api", "New", "--type", "task")

        self.assertEqual(self.hook("stop", {"cwd": str(self.tmp), "stop_hook_active": True})[0], 0)

    def test_hook_stop_current_roadmap_exits_zero(self):
        self.assertEqual(self.hook("stop", {"cwd": str(self.tmp), "stop_hook_active": False}), (0, ""))

    def test_hook_bad_input_exits_zero(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["hook", "stop"], env=self.env, cwd=self.tmp, today=TODAY, stdin=io.StringIO("not json"))

        self.assertEqual(code, 0)


class SessionStartHookTest(CliTestCase):
    def session_start(self, cwd):
        out, err = io.StringIO(), io.StringIO()
        payload = io.StringIO(json.dumps({"cwd": str(cwd), "source": "startup"}))
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["hook", "session-start"], env=self.env, cwd=self.tmp, today=TODAY, stdin=payload)
        return code, out.getvalue()

    def linked_checkout(self):
        checkout = self.tmp / "api-checkout"
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        remote = "git@github.com:acme/api.git"
        subprocess.run(["git", "-C", str(checkout), "remote", "add", "origin", remote], check=True)
        self.run_cli("project", "link", "api", str(checkout))
        return checkout

    def test_session_start_without_tree_prints_nothing(self):
        self.assertEqual(self.session_start(self.tmp), (0, ""))

    def test_session_start_unlinked_folder_without_default_prints_nothing(self):
        self.setup_tree()
        (self.tmp / "config" / "muspel" / "config.toml").unlink()

        self.assertEqual(self.session_start(self.tmp), (0, ""))

    def test_session_start_unlinked_folder_prints_tree_and_capture_rule(self):
        self.setup_tree()

        code, out = self.session_start(self.tmp)

        self.assertEqual(code, 0)
        self.assertIn(str(self.root), out)
        self.assertIn("before the turn ends, write each finding", out)
        self.assertNotIn("Now:", out)

    def test_session_start_linked_checkout_prints_project_and_now(self):
        self.setup_tree()
        checkout = self.linked_checkout()
        path = Path(self.run_cli("issue", "new", "-p", "api", "First thing", "--type", "task", *SCORED)[1].strip())
        path.write_text(path.read_text().replace("plan: backlog", "plan: now"))
        self.run_cli("forge")

        _, out = self.session_start(checkout)

        self.assertIn("project `api`", out)
        self.assertIn("api:now:1 First thing", out)

    def test_session_start_capture_ask_offers_instead(self):
        self.setup_tree()
        (self.root / "muspel.toml").write_text('[findings]\ncapture = "ask"\n')

        _, out = self.session_start(self.tmp)

        self.assertIn("offer to write them", out)
        self.assertNotIn("before the turn ends, write each finding", out)

    def test_session_start_capture_off_has_no_rule(self):
        self.setup_tree()
        (self.root / "muspel.toml").write_text('[findings]\ncapture = "off"\n')

        _, out = self.session_start(self.tmp)

        self.assertNotIn("finding", out)

    def test_session_start_broken_config_prints_nothing(self):
        self.setup_tree()
        (self.root / "muspel.toml").write_text("[findings\n")

        self.assertEqual(self.session_start(self.tmp), (0, ""))


class CommandSurfaceTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.run_cli("project", "add", "web", "Web front end")

    def new(self, title, project="api", kind="task"):
        return Path(self.run_cli("issue", "new", title, "--type", kind, "-p", project, *SCORED)[1].strip())

    def close(self, path, *extra):
        return self.run_cli("issue", "close", str(path), *extra)

    def test_second_command_in_one_process_keeps_none_of_the_first_ones_options(self):
        self.run_cli("issue", "list", "-p", "web", "--json")

        code, out, _ = self.run_cli("issue", "list")

        self.assertEqual(code, 0)
        self.assertFalse(out.lstrip().startswith("{"))

    def test_new_project_option_after_title_writes_note(self):
        path = self.new("Option last")

        self.assertEqual(path.parent, self.root / "projects" / "api" / "issues")

    def test_list_short_project_option_filters(self):
        self.new("Mine")
        self.new("Theirs", project="web")

        _, out, _ = self.run_cli("issue", "list", "-p", "api", "--json")

        self.assertEqual([i["title"] for i in json.loads(out)["issues"]], ["Mine"])

    def test_history_project_option_filters(self):
        self.close(self.new("Mine"))
        self.close(self.new("Theirs", project="web"))

        _, out, _ = self.run_cli("history", "-p", "api")

        self.assertIn("Mine", out)
        self.assertNotIn("Theirs", out)

    def test_history_wontfix_option_includes_wontfix(self):
        self.close(self.new("Dropped"), "--wontfix")

        without = self.run_cli("history")[1]
        with_wontfix = self.run_cli("history", "--wontfix")[1]

        self.assertNotIn("Dropped", without)
        self.assertIn("Dropped", with_wontfix)

    def test_check_json_lists_findings(self):
        self.new("Unscored")
        self.run_cli("forge")

        code, out, _ = self.run_cli("forge", "--check", "--json")

        data = json.loads(out)
        self.assertEqual((code, data["version"], data["errors"]), (0, 9, 0))
        self.assertEqual(data["findings"][0]["level"], "warning")

    def test_show_accepts_note_path(self):
        path = self.new("By path")

        _, out, _ = self.run_cli("issue", "show", "--path", str(path))

        self.assertEqual(out.strip(), str(path))

    def test_show_path_outside_tree_fails(self):
        other = self.tmp / "stray.md"
        other.write_text("# Stray\n")

        self.assertEqual(self.run_cli("issue", "show", str(other))[0], 2)

    def test_which_unlinked_exits_one(self):
        code, _, err = self.run_cli("project", "which")

        self.assertEqual(code, 1)
        self.assertIn("not linked", err)

    def test_root_option_after_command_is_accepted(self):
        other = self.tmp / "other"
        self.run_cli("realm", "init", str(other))
        self.run_cli("project", "add", "solo", "x", "--realm", str(other))

        self.assertTrue((other / "projects" / "solo").is_dir())

    def test_help_hides_hook_command(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main(["--help"], env=self.env, cwd=self.tmp, today=TODAY)

        self.assertNotIn("hook", out.getvalue())

    def test_close_sets_status_since_and_outcome(self):
        path = self.new("Finish me")

        code, _, _ = self.close(path)

        text = path.read_text()
        self.assertEqual(code, 0)
        self.assertIn("status: done\n", text)
        self.assertIn(f"since: {TODAY}\n", text)
        self.assertIn("## Outcome", text)

    def test_close_by_reference_works(self):
        self.new("Ref close")
        self.run_cli("forge")

        self.assertEqual(self.run_cli("issue", "close", "api:backlog:1")[0], 0)

    def test_close_wontfix_adds_no_outcome(self):
        path = self.new("Not doing")

        self.close(path, "--wontfix")

        self.assertIn("status: wontfix\n", path.read_text())
        self.assertNotIn("## Outcome", path.read_text())

    def test_close_closed_issue_fails(self):
        path = self.new("Twice")
        self.close(path)

        self.assertEqual(self.close(path)[0], 2)

    def test_reopen_sets_open_and_since(self):
        path = self.new("Again")
        path.write_text(
            path.read_text().replace("status: open", "status: done").replace(f"since: {TODAY}", "since: 2026-01-01")
        )

        code, _, _ = self.run_cli("issue", "reopen", str(path))

        self.assertEqual(code, 0)
        self.assertIn("status: open\n", path.read_text())
        self.assertIn(f"since: {TODAY}\n", path.read_text())

    def test_move_sets_plan_and_keeps_since(self):
        path = self.new("Promote")
        path.write_text(path.read_text().replace(f"since: {TODAY}", "since: 2026-01-01"))

        code, _, _ = self.run_cli("issue", "edit", str(path), "--plan", "now")

        self.assertEqual(code, 0)
        self.assertIn("plan: now\n", path.read_text())
        self.assertIn("since: 2026-01-01\n", path.read_text())

    def test_move_closed_issue_fails(self):
        path = self.new("Closed")
        self.close(path)

        self.assertEqual(self.run_cli("issue", "edit", str(path), "--plan", "now")[0], 2)


class IssueEditTransferSearchTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.run_cli("project", "add", "web", "Web front end")
        self.path = Path(
            self.run_cli("issue", "new", "Slow login", "--type", "bug", "--evidence", "static", "-p", "api")[1].strip()
        )

    def test_issue_edit_options_set_fields(self):
        code, _, _ = self.run_cli(
            "issue",
            "edit",
            str(self.path),
            "--score",
            "business_value=3",
            "--score",
            "risk_reduction=5",
            "--score",
            "job_size=2",
            "--append",
            "--evidence",
            "observed",
        )

        meta = parse_note(self.path.read_text())[0]
        self.assertEqual(code, 0)
        self.assertEqual((meta["score"]["risk_reduction"], meta["evidence"]), (5, ["static", "observed"]))

    def test_issue_edit_rejects_out_of_range_score(self):
        code, _, err = self.run_cli("issue", "edit", str(self.path), "--score", "risk_reduction=7")

        self.assertNotEqual(code, 0)
        self.assertIn("risk_reduction '7' must be one of", err)

    def test_issue_edit_has_no_status_option(self):
        code, _, _ = self.run_cli("issue", "edit", str(self.path), "--status", "done")

        self.assertEqual(code, 2)

    def test_issue_transfer_moves_note(self):
        code, out, _ = self.run_cli("issue", "transfer", str(self.path), "web")

        self.assertEqual(code, 0)
        self.assertTrue(Path(out.strip()).is_file())
        self.assertIn(os.path.join("projects", "web"), out)

    def test_issue_search_json_finds_note(self):
        _, out, _ = self.run_cli("issue", "search", "login", "--json")

        self.assertEqual([i["title"] for i in json.loads(out)["issues"]], ["Slow login"])

    def test_issue_list_status_draft_filters(self):
        _, out, _ = self.run_cli("issue", "list", "--status", "draft", "--json")

        self.assertEqual(len(json.loads(out)["issues"]), 1)

    def test_project_list_json_has_counts(self):
        _, out, _ = self.run_cli("project", "list", "--json")

        names = {p["name"]: p for p in json.loads(out)["projects"]}
        self.assertEqual(names["api"]["open"], 1)
        self.assertIn("shared", names)


class ForgeNumbersCliTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.hand_note("x.md")

    def hand_note(self, name):
        note = self.root / "projects" / "api" / "issues" / name
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(
            "---\ntype: task\nstatus: open\nsince: 2026-12-01\ncreated: 2026-12-01\nplan: now\n"
            "score:\n  business_value: 2\n  risk_reduction: 3\n  job_size: 2\n---\n\n# X\n"
        )

    def test_forge_prints_the_notes_it_numbered(self):
        code, out, err = self.run_cli("forge")

        self.assertEqual(code, 0, err)
        self.assertIn("numbered api:1 projects/api/issues/x.md -> 1-x.md", out)

    def test_forge_check_with_a_note_to_number_exits_one(self):
        self.run_cli("forge")
        self.hand_note("y.md")

        self.assertEqual(self.run_cli("forge", "--check")[0], 1)

    def test_forge_json_lists_numbered_notes(self):
        _, out, _ = self.run_cli("forge", "--json")

        self.assertEqual(json.loads(out)["numbered"][0]["ref"], "api:1")

    def test_number_command_is_gone(self):
        self.assertEqual(self.run_cli("number")[0], 2)


class GeneratedGuardTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.run_cli("forge")

    def post_edit(self, path):
        out, err = io.StringIO(), io.StringIO()
        payload = io.StringIO(json.dumps({"tool_input": {"file_path": str(path)}}))
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["hook", "post-edit"], env=self.env, cwd=self.tmp, today=TODAY, stdin=payload)
        return code, err.getvalue()

    def test_guard_edit_inside_generated_block_exits_two(self):
        roadmap = self.root / "projects" / "api" / "ROADMAP.md"
        roadmap.write_text(roadmap.read_text().replace("_None._", "| 1 | hand row |", 1))

        code, err = self.post_edit(roadmap)

        self.assertEqual(code, 2)
        self.assertIn("generated", err)

    def test_guard_edit_outside_generated_block_exits_two(self):
        roadmap = self.root / "projects" / "api" / "ROADMAP.md"
        roadmap.write_text(roadmap.read_text().replace("# api roadmap\n", "# api roadmap\n\nHand intro.\n", 1))

        self.assertEqual(self.post_edit(roadmap)[0], 2)

    def test_guard_edit_of_project_file_passes(self):
        project = self.root / "projects" / "api" / "PROJECT.md"
        project.write_text(project.read_text() + "\nHand-written intro.\n")

        self.assertEqual(self.post_edit(project), (0, ""))

    def test_guard_edit_of_history_exits_two(self):
        history_file = self.root / "projects" / "api" / "HISTORY.md"
        history_file.write_text(history_file.read_text() + "\nhand line\n")

        self.assertEqual(self.post_edit(history_file)[0], 2)


class ProjectEditTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.project_file = self.root / "projects" / "api" / "PROJECT.md"
        self.project_file.write_text(
            "---\ndescription: Backend API\nrepos:\n  - url: github.com/acme/api\n---\n\n"
            "# api\n\nHand-written header.\n"
        )

    def test_project_edit_description_replaces_it(self):
        code, _, err = self.run_cli("project", "edit", "api", "--description", "Public REST API")

        self.assertEqual(code, 0, err)
        self.assertEqual(parse_note(self.project_file.read_text())[0]["description"], "Public REST API")

    def test_project_edit_description_keeps_repos_and_header(self):
        self.run_cli("project", "edit", "api", "--description", "Public REST API")

        text = self.project_file.read_text()
        self.assertIn("repos: [github.com/acme/api]\n", text)
        self.assertIn("Hand-written header.", text)

    def test_project_edit_unknown_project_fails(self):
        code, _, err = self.run_cli("project", "edit", "ghost", "--description", "x")

        self.assertEqual(code, 2)
        self.assertIn("no project 'ghost'", err)

    def test_project_edit_empty_description_fails(self):
        code, _, err = self.run_cli("project", "edit", "api", "--description", " ")

        self.assertEqual(code, 2)
        self.assertIn("description", err)
