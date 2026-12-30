"""`muspel log` and `issue log` list snapshots, folding runs of small ones; `issue diff` shows a note's change."""

import json
import os
import unittest
from unittest import mock

from tests.test_note_restore import NO_SNAPSHOTS, RefusalTestCase, RestoreTestCase
from tests.test_realm_snapshots import git


def at(stamp):
    """Commit the snapshots of the block at a fixed time, such as `2026-12-28T10:02:00`."""
    return mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": stamp, "GIT_AUTHOR_DATE": stamp})


class LogTestCase(RestoreTestCase):
    def entries(self, *args):
        return json.loads(self.ok(*args, "--json"))["entries"]

    def plan(self, ref, plan, session=None):
        if session:
            self.env["CLAUDE_CODE_SESSION_ID"] = session
        self.ok("issue", "edit", ref, "--plan", plan)
        self.env.pop("CLAUDE_CODE_SESSION_ID", None)

    def forge(self, session=None):
        if session:
            self.env["CLAUDE_CODE_SESSION_ID"] = session
        self.ok("forge")
        self.env.pop("CLAUDE_CODE_SESSION_ID", None)


class ForgeFoldTest(LogTestCase):
    def test_log_folds_forge_into_the_change_before_it_by_the_same_session(self):
        self.plan("api:1", "now", session="s-1")
        self.forge(session="s-1")

        entry = self.entries("log")[0]

        self.assertEqual((entry["subject"], len(entry["commits"])), ("issue edit: api:1", 2))
        self.assertEqual(entry["commit"], self.head())

    def test_log_line_marks_a_folded_forge(self):
        self.plan("api:1", "now", session="s-1")
        self.forge(session="s-1")

        self.assertTrue(self.ok("log").splitlines()[0].endswith("issue edit: api:1 + forge  (2 snapshots)"))

    def test_log_all_shows_forge_on_its_own(self):
        self.plan("api:1", "now", session="s-1")
        self.forge(session="s-1")

        subjects = [e["subject"] for e in self.entries("log", "--all")[:2]]

        self.assertEqual(subjects, ["forge", "issue edit: api:1"])

    def test_log_keeps_forge_of_another_session_on_its_own(self):
        self.plan("api:1", "now", session="s-1")
        self.forge(session="s-2")

        self.assertEqual(self.entries("log")[0]["subject"], "forge")

    def test_log_folds_forge_into_the_change_it_followed_not_the_next_one(self):
        self.plan("api:1", "now", session="s-1")
        self.forge(session="s-1")
        self.plan("api:2", "now", session="s-1")

        subjects = [e["subject"] for e in self.entries("log")[:2]]

        self.assertEqual(subjects, ["issue edit: api:2", "issue edit: api:1"])
        self.assertEqual(len(self.entries("log")[1]["commits"]), 2)

    def test_log_line_shows_one_time_for_snapshots_in_the_same_minute(self):
        with at("2026-12-28T10:02:00"):
            self.plan("api:1", "now", session="s-1")
        with at("2026-12-28T10:02:30"):
            self.forge(session="s-1")

        self.assertIn("  2026-12-28 10:02  issue edit", self.ok("log").splitlines()[0])

    def test_log_folds_a_run_of_the_same_change_each_followed_by_forge(self):
        self.plan("api:1", "now", session="s-1")
        self.forge(session="s-1")
        self.plan("api:1", "next", session="s-1")
        self.forge(session="s-1")

        entry = self.entries("log")[0]

        self.assertEqual((entry["subject"], len(entry["commits"])), ("issue edit: api:1", 4))


class RealmLogTest(LogTestCase):
    def test_log_lists_the_snapshots_newest_first(self):
        self.ok("issue", "close", "api:1")

        subjects = [e["subject"] for e in self.entries("log")]

        self.assertEqual(subjects[:2], ["issue close: api:1", "issue new: api:2"])
        self.assertEqual(subjects[-1], "realm init")

    def test_log_entry_lists_every_note_the_snapshot_touched(self):
        entry = self.entries("log")[0]

        self.assertEqual(entry["notes"], ["api:2"])
        self.assertEqual(entry["commit"], git(self.root, "rev-parse", "HEAD"))

    def test_log_folds_a_run_of_the_same_change_by_the_same_session(self):
        with at("2026-12-28T10:02:00"):
            self.plan("api:1", "now", session="s-1")
        with at("2026-12-28T10:05:00"):
            self.plan("api:1", "next", session="s-1")
        with at("2026-12-28T10:11:00"):
            self.plan("api:1", "now", session="s-1")

        entry = self.entries("log")[0]

        self.assertEqual((entry["subject"], len(entry["commits"])), ("issue edit: api:1", 3))
        self.assertEqual((entry["first"][11:16], entry["last"][11:16]), ("10:02", "10:11"))
        self.assertEqual(entry["commit"], entry["commits"][0])

    def test_log_line_shows_the_span_and_the_count_of_a_folded_entry(self):
        with at("2026-12-28T10:02:00"):
            self.plan("api:1", "now")
        with at("2026-12-28T10:11:00"):
            self.plan("api:1", "next")

        first_line = self.ok("log").splitlines()[0]

        self.assertIn("2026-12-28 10:02-10:11", first_line)
        self.assertTrue(first_line.endswith("issue edit: api:1  (2 snapshots)"))

    def test_log_all_shows_each_snapshot(self):
        self.plan("api:1", "now")
        self.plan("api:1", "next")

        subjects = [e["subject"] for e in self.entries("log", "--all")]

        self.assertEqual(subjects[:2], ["issue edit: api:1", "issue edit: api:1"])

    def test_log_keeps_snapshots_15_minutes_apart_separate(self):
        with at("2026-12-28T10:00:00"):
            self.plan("api:1", "now")
        with at("2026-12-28T10:15:00"):
            self.plan("api:1", "next")

        self.assertEqual([len(e["commits"]) for e in self.entries("log")[:2]], [1, 1])

    def test_log_keeps_snapshots_of_other_sessions_separate(self):
        self.plan("api:1", "now", session="s-1")
        self.plan("api:1", "next", session="s-2")

        self.assertEqual([e["session"] for e in self.entries("log")[:2]], ["s-2", "s-1"])

    def test_log_for_a_project_lists_only_snapshots_that_touched_it(self):
        self.ok("issue", "new", "Page", "-p", "web")

        subjects = [e["subject"] for e in self.entries("log", "-p", "api")]

        self.assertNotIn("issue new: web:1", subjects)
        self.assertIn("issue new: api:2", subjects)

    def test_log_since_leaves_out_older_snapshots(self):
        with at("2026-01-01T10:00:00"):
            self.plan("api:1", "now")
        with at("2026-06-01T10:00:00"):
            self.plan("api:1", "next")

        dates = [e["last"][:10] for e in self.entries("log", "--since", "2026-03-01")]

        self.assertNotIn("2026-01-01", dates)
        self.assertIn("2026-06-01", dates)


class NoteLogTest(LogTestCase):
    def test_issue_log_lists_only_the_snapshots_that_touched_the_note(self):
        self.plan("api:2", "now")

        subjects = [e["subject"] for e in self.entries("issue", "log", "api:1")]

        self.assertEqual(subjects, ["issue new: api:1"])

    def test_issue_log_follows_a_retitle(self):
        self.ok("issue", "edit", "api:1", "--title", "Renamed")
        self.plan("api:1", "now")

        subjects = [e["subject"] for e in self.entries("issue", "log", "api:1", "--all")]

        self.assertEqual(subjects, ["issue edit: api:1", "issue edit: api:1", "issue new: api:1"])

    def test_issue_log_follows_a_transfer_to_the_old_reference(self):
        self.ok("issue", "transfer", "api:2", "web")

        subjects = [e["subject"] for e in self.entries("issue", "log", "web:1")]

        self.assertEqual(subjects[-1], "issue new: api:2")

    def test_issue_log_includes_the_history_of_notes_merged_into_it(self):
        self.plan("api:2", "now")
        self.ok("issue", "merge", "api:2", "--into", "api:1")

        subjects = [e["subject"] for e in self.entries("issue", "log", "api:1")]

        self.assertIn("issue edit: api:2", subjects)


class NoteDiffTest(LogTestCase):
    def test_issue_diff_shows_the_notes_last_change(self):
        self.add_text(self.first, "\nOld text.\n")
        self.add_text(self.first, "New text.\n")

        out = self.ok("issue", "diff", "api:1")

        self.assertIn("+New text.", out)
        self.assertNotIn("+Old text.", out)

    def test_issue_diff_since_a_snapshot_shows_every_change_after_it(self):
        before = self.head()
        self.add_text(self.first, "\nOld text.\n")
        self.add_text(self.first, "New text.\n")

        out = self.ok("issue", "diff", "api:1", "--since", before)

        self.assertIn("+Old text.", out)
        self.assertIn("+New text.", out)

    def test_issue_diff_includes_uncommitted_edits(self):
        self.first.write_text(self.first.read_text() + "\nNot yet snapshotted.\n")

        out = self.ok("issue", "diff", "api:1", "--since", self.head())

        self.assertIn("+Not yet snapshotted.", out)

    def test_issue_diff_with_no_change_prints_nothing(self):
        self.assertEqual(self.ok("issue", "diff", "api:1", "--since", self.head()), "")


class WithoutSnapshotsTest(RefusalTestCase):
    def build(self):
        self.setup_tree()

    def test_log_commands_need_snapshots(self):
        self.ok("issue", "new", "First", "-p", "api")

        for args in (("log",), ("issue", "log", "api:1"), ("issue", "diff", "api:1")):
            with self.subTest(args=args):
                self.assertIn(NO_SNAPSHOTS, self.refused(*args))


if __name__ == "__main__":
    unittest.main()
