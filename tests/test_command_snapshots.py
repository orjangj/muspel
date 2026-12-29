"""Each writing command commits the files it wrote and removed as one snapshot."""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_epics import TASK_SCORE
from tests.test_realm_snapshots import GitTestCase, git


class CommandSnapshotTestCase(GitTestCase):
    """A realm with snapshots, built once per class and copied for each test: building it runs git many times."""

    template = None

    @classmethod
    def tearDownClass(cls):
        if cls.__dict__.get("template"):
            cls.template.cleanup()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        cls = type(self)
        if cls.__dict__.get("template") is None:
            self.build()
            cls.template = tempfile.TemporaryDirectory()
            shutil.copytree(self.root, Path(cls.template.name) / "notes")
        else:
            shutil.copytree(Path(cls.template.name) / "notes", self.root)
            self.ok("realm", "set", str(self.root))
        self.restore()

    def build(self):
        self.assertEqual(self.run_cli("realm", "init", str(self.root))[0], 0)
        self.ok("project", "add", "api", "Backend API")

    def restore(self):
        """Set the attributes build sets, for a copy of the realm."""

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        self.assertNotIn("warning", err)
        return out.strip()

    def issue(self, title):
        return self.ok("issue", "new", title, "--type", "task", "-p", "api", *TASK_SCORE)

    def status(self):
        return git(self.root, "status", "--porcelain", "--untracked-files=all")


class WritingCommandsTest(CommandSnapshotTestCase):
    def test_each_writing_command_leaves_nothing_uncommitted(self):
        (self.tmp / "web").mkdir()
        steps = [
            ("project", "add", "web", "Web app"),
            ("project", "edit", "web", "--description", "The web app"),
            ("project", "link", "web", str(self.tmp / "web")),
            ("issue", "new", "First", "--type", "task", "-p", "api", *TASK_SCORE),
            ("issue", "new", "Second", "--type", "task", "-p", "api", *TASK_SCORE),
            ("issue", "new", "Third", "--type", "task", "-p", "api", *TASK_SCORE),
            ("issue", "new", "Goal", "--type", "epic", "-p", "api", "--score", "business_value=3"),
            ("forge",),
            ("issue", "edit", "api:1", "--plan", "now"),
            ("issue", "edit", "api:1", "--title", "First renamed"),
            ("issue", "edit", "api:2", "--type", "epic"),
            ("issue", "close", "api:1"),
            ("issue", "reopen", "api:1"),
            ("issue", "merge", "api:3", "--into", "api:1"),
            ("issue", "transfer", "api:1", "web"),
            ("issue", "delete", "web:1"),
            ("forge",),
        ]
        for step in steps:
            with self.subTest(step=step):
                self.ok(*step)

                self.assertEqual(self.status(), "")

    def test_issue_close_snapshot_names_the_command_and_the_note(self):
        self.issue("First")

        self.ok("issue", "close", "api:1")

        subject, body = git(self.root, "log", "-1", "--format=%s"), git(self.root, "log", "-1", "--format=%b")
        self.assertEqual(subject, "issue close: api:1")
        self.assertIn("muspel issue close api:1", body)

    def test_snapshot_of_a_session_carries_its_session_trailer(self):
        self.env["CLAUDE_CODE_SESSION_ID"] = "s-1"

        self.issue("First")

        self.assertEqual(git(self.root, "log", "-1", "--format=%(trailers:key=Session,valueonly)"), "s-1")

    def test_reading_command_makes_no_snapshot(self):
        before = self.commits(self.root)

        self.ok("issue", "list")

        self.assertEqual(self.commits(self.root), before)

    def test_command_leaves_a_file_the_user_staged_staged_and_uncommitted(self):
        (self.root / "draft.md").write_text("mine\n")
        git(self.root, "add", "draft.md")

        self.issue("First")

        self.assertNotIn("draft.md", git(self.root, "show", "--name-only", "--format=", "HEAD"))
        self.assertEqual(self.status(), "A  draft.md")

    def test_failed_snapshot_warns_and_keeps_the_exit_code(self):
        git(self.root, "checkout", "-q", "--detach")

        code, _, err = self.run_cli("issue", "new", "First", "-p", "api")

        self.assertEqual(code, 0)
        self.assertIn("warning: no snapshot taken", err)


class HandEditTestCase(CommandSnapshotTestCase):
    def build(self):
        super().build()
        self.issue("First")
        self.issue("Second")
        self.ok("forge")

    def restore(self):
        self.note = self.root / "projects" / "api" / "issues" / "1-first.md"
        self.other = self.root / "projects" / "api" / "issues" / "2-second.md"

    def edit(self, path, session="s-1"):
        path.write_text(path.read_text() + "\nMore text.\n")
        code, err = self.hook("post-edit", {"session_id": session, "tool_input": {"file_path": str(path)}})
        self.assertEqual(code, 0, err)

    def stop(self, session="s-1", **extra):
        return self.hook("stop", {"session_id": session, "cwd": str(self.tmp), **extra})

    def last(self, fmt="%s"):
        return git(self.root, "log", "-1", f"--format={fmt}")


class TurnSnapshotTest(HandEditTestCase):
    def test_stop_commits_the_turns_hand_edits_as_one_snapshot_of_the_session(self):
        self.edit(self.note)
        self.edit(self.other)

        self.assertEqual(self.stop(), (0, ""))

        self.assertEqual(self.last(), "edit: api:1, api:2")
        self.assertEqual(self.last("%(trailers:key=Session,valueonly)"), "s-1")
        self.assertEqual(self.status(), "")

    def test_stop_with_no_hand_edits_makes_no_snapshot(self):
        before = self.commits(self.root)

        self.stop()

        self.assertEqual(self.commits(self.root), before)

    def test_stop_leaves_another_sessions_edits_to_that_session(self):
        self.edit(self.note, session="s-1")
        self.edit(self.other, session="s-2")

        self.stop(session="s-1")

        self.assertEqual(self.last(), "edit: api:1")
        self.assertIn(self.other.name, self.status())

    def test_stop_that_sends_claude_back_to_forge_commits_at_the_next_stop(self):
        self.edit(self.note)
        self.ok("issue", "new", "Third", "-p", "api")
        before = self.commits(self.root)

        code, _ = self.stop()
        self.assertEqual((code, self.commits(self.root)), (2, before))
        self.stop(stop_hook_active=True)

        self.assertEqual(self.last(), "edit: api:1")

    def test_session_end_commits_what_the_session_left(self):
        self.edit(self.note)

        self.assertEqual(self.hook("session-end", {"session_id": "s-1", "cwd": str(self.tmp)}), (0, ""))

        self.assertEqual(self.last(), "edit: api:1")

    def test_post_edit_outside_a_realm_with_snapshots_records_nothing(self):
        outside = self.tmp / "elsewhere.md"
        outside.write_text("text\n")

        code, _ = self.hook("post-edit", {"session_id": "s-1", "tool_input": {"file_path": str(outside)}})

        self.assertEqual(code, 0)
        self.assertFalse((self.root / ".git" / "muspel").exists())


class ForgeSnapshotTest(HandEditTestCase):
    def test_forge_commits_the_sessions_edits_then_edits_outside_muspel_then_its_own_files(self):
        self.env["CLAUDE_CODE_SESSION_ID"] = "s-1"
        self.edit(self.note)
        self.other.write_text(self.other.read_text() + "\nFrom an editor.\n")
        self.ok("issue", "new", "Third", "-p", "api")
        before = len(self.commits(self.root))

        self.ok("forge")

        self.assertEqual(
            self.commits(self.root)[: len(self.commits(self.root)) - before],
            [
                "forge",
                "edit outside muspel: api:2",
                "edit: api:1",
            ],
        )
        self.assertEqual(self.status(), "")

    def test_forge_message_goes_in_the_body_of_its_snapshots(self):
        self.other.write_text(self.other.read_text() + "\nFrom an editor.\n")

        self.ok("forge", "-m", "Tidy the notes")

        self.assertIn("Tidy the notes", self.last("%b"))

    def test_forge_leaves_a_file_the_user_staged(self):
        (self.root / "draft.md").write_text("mine\n")
        git(self.root, "add", "draft.md")
        self.other.write_text(self.other.read_text() + "\nFrom an editor.\n")

        self.ok("forge")

        self.assertEqual(self.status(), "A  draft.md")

    def test_forge_json_lists_its_snapshots(self):
        self.other.write_text(self.other.read_text() + "\nFrom an editor.\n")

        data = json.loads(self.ok("forge", "--json"))

        self.assertEqual([s["subject"] for s in data["snapshots"]], ["edit outside muspel: api:2"])
        self.assertEqual(data["snapshots"][0]["commit"], git(self.root, "rev-parse", "HEAD"))

    def test_forge_takes_edits_of_a_session_that_ended_long_ago_as_outside_muspel(self):
        self.edit(self.note, session="gone")
        pending = self.root / ".git" / "muspel" / "pending" / "gone"
        os.utime(pending, (0, 0))

        self.ok("forge")

        self.assertIn("edit outside muspel: api:1", self.commits(self.root))
        self.assertEqual(self.status(), "")
        self.assertFalse(pending.exists())

    def test_forge_with_an_error_commits_nothing(self):
        self.other.write_text(self.other.read_text().replace("type: task", "type: nonsense"))
        before = self.commits(self.root)

        code, _, _ = self.run_cli("forge")

        self.assertEqual((code, self.commits(self.root)), (1, before))

    def test_forge_check_commits_nothing(self):
        self.other.write_text(self.other.read_text() + "\nFrom an editor.\n")
        before = self.commits(self.root)

        self.run_cli("forge", "--check")

        self.assertEqual(self.commits(self.root), before)


class RealmWithoutSnapshotsTest(GitTestCase):
    def test_forge_json_in_a_realm_without_snapshots_gives_null_snapshots(self):
        self.setup_tree()

        code, out, err = self.run_cli("forge", "--json")

        self.assertEqual(code, 0, err)
        self.assertIsNone(json.loads(out)["snapshots"])

    def test_command_in_a_realm_without_snapshots_runs_no_git(self):
        self.setup_tree()

        with mock.patch("subprocess.run", side_effect=AssertionError("git ran")):
            code, _, err = self.run_cli("issue", "new", "First", "-p", "api")

        self.assertEqual(code, 0, err)
        self.assertFalse((self.root / ".git").exists())


if __name__ == "__main__":
    unittest.main()
